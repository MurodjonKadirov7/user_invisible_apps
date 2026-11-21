from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestInvisibleAppsInput(TransactionCase):
    """Nonsense reaching res.users through RPC: refused, and nothing changes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Menu = cls.env['ir.ui.menu']
        cls.user = cls.env['res.users'].create({
            'name': 'Input Guard Operator',
            'login': 'input_guard_operator',
            'groups_id': [(6, 0, cls.env.ref('base.group_user').ids)],
        })
        cls.manager = cls.env['res.users'].create({
            'name': 'Input Guard Manager',
            'login': 'input_guard_manager',
            'groups_id': [(6, 0, cls.env.ref('base.group_erp_manager').ids)],
        })
        action = cls.env['ir.actions.act_window'].create({
            'name': 'Input Guard Partners',
            'res_model': 'res.partner',
        })
        cls.action_ref = 'ir.actions.act_window,%d' % action.id
        cls.app = cls.Menu.create({'name': 'Input Guard App', 'action': cls.action_ref})
        cls.child = cls.Menu.create({
            'name': 'Input Guard Child',
            'parent_id': cls.app.id,
            'action': cls.action_ref,
        })
        cls.archived = cls.Menu.create({
            'name': 'Input Guard Archived',
            'action': cls.action_ref,
            'active': False,
        })

    def _state(self):
        self.env.invalidate_all()
        # the relation tables themselves: the fields filter what they read back
        self.env.cr.execute("""
            SELECT 'hide', menu_id FROM res_users_invisible_app_menu_rel WHERE user_id = %(u)s
             UNION ALL
            SELECT 'show', menu_id FROM res_users_visible_app_menu_rel WHERE user_id = %(u)s
             ORDER BY 1, 2
        """, {'u': self.user.id})
        rows = self.env.cr.fetchall()
        return self.user.app_visibility_mode, rows

    def _assert_refused(self, vals):
        before = self._state()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.user.write(vals)
        self.assertEqual(self._state(), before, vals)

    def test_mode_must_be_a_known_value(self):
        for mode in (False, None, '', 0, 1, True, 'xyz', 'SHOW', 'hide ', ['show'], {}):
            self._assert_refused({'app_visibility_mode': mode})
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self.env['res.users'].create({
                    'name': 'Bad Mode', 'login': 'input_guard_bad_mode',
                    'app_visibility_mode': mode,
                })

    def test_ids_must_be_existing_menus(self):
        for bad in (999999999, 0, -1, 10 ** 15, 2 ** 70, 2.7, 'abc', None, True, [1]):
            for fname in ('visible_app_menu_ids', 'invisible_app_menu_ids'):
                self._assert_refused({fname: [(6, 0, [bad])]})
                self._assert_refused({fname: [(6, 0, [self.app.id, bad])]})
                self._assert_refused({fname: [(4, bad)]})
                self._assert_refused({fname: [bad]})

    def test_malformed_values_are_refused(self):
        for value in (5, 'abc', [()], [(4,)], [(6, 0)], [(6, 0, 5)], [(99, 0, 0)], [{}]):
            self._assert_refused({'visible_app_menu_ids': value})

    def test_archived_menu_is_refused(self):
        # read back it would look like an empty list, which hides nothing
        self._assert_refused({
            'app_visibility_mode': 'show',
            'visible_app_menu_ids': [(6, 0, self.archived.ids)],
        })

    def test_sub_menu_cannot_be_the_only_shown_app(self):
        for value in ([(6, 0, self.child.ids)], [(6, 0, (self.app + self.child).ids)],
                      [(4, self.child.id)], self.child.ids):
            self._assert_refused({
                'app_visibility_mode': 'show',
                'visible_app_menu_ids': value,
            })
        with self.assertRaises(ValidationError) as caught, self.env.cr.savepoint():
            self.user.write({'visible_app_menu_ids': [(6, 0, self.child.ids)]})
        self.assertIn(self.child.name, str(caught.exception))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.env['res.users'].create({
                'name': 'Sub Menu', 'login': 'input_guard_sub_menu',
                'visible_app_menu_ids': [(6, 0, self.child.ids)],
            })

    def test_refused_write_leaves_the_menus_as_they_were(self):
        self.user.write({'app_visibility_mode': 'show',
                         'visible_app_menu_ids': [(6, 0, self.app.ids)]})
        Menu = self.Menu.with_user(self.user)
        before = Menu.load_menus(False)['root']['children']
        self._assert_refused({'app_visibility_mode': False,
                              'visible_app_menu_ids': [(5,)]})
        self._assert_refused({'visible_app_menu_ids': [(6, 0, self.child.ids)]})
        self.assertEqual(Menu.load_menus(False)['root']['children'], before)
        self.assertEqual(Menu.get_user_roots(), self.app)

    def test_every_valid_form_still_works(self):
        for value, expected in (
            ([(6, 0, self.app.ids)], self.app),
            ([(5,)], self.Menu),
            ([(4, self.app.id)], self.app),
            ([(3, self.app.id)], self.Menu),
            (self.app.ids, self.app),
            (False, self.Menu),
            ([(6, 0, [self.app.id, self.app.id])], self.app),
        ):
            self.user.write({'visible_app_menu_ids': value})
            self.env.invalidate_all()
            self.assertEqual(self.user.visible_app_menu_ids, expected, value)
        self.user.visible_app_menu_ids = self.app
        self.env.invalidate_all()
        self.assertEqual(self.user.visible_app_menu_ids, self.app)
        copy = self.user.copy({'login': 'input_guard_copy'})
        self.assertEqual(copy.visible_app_menu_ids, self.app)

    def test_huge_lists(self):
        before = self._state()
        huge = list(range(10 ** 8, 10 ** 8 + 100000))
        with self.assertRaises(ValidationError) as caught, self.env.cr.savepoint():
            self.user.write({'visible_app_menu_ids': [(6, 0, huge)]})
        self.assertLess(len(str(caught.exception)), 500, 'the message stays readable')
        self.assertEqual(self._state(), before)
        # the same real app many times is one app
        self.user.write({'visible_app_menu_ids': [(6, 0, self.app.ids * 50000)]})
        self.assertEqual(self._state()[1], [('show', self.app.id)])

    def test_rights_are_checked_whatever_the_payload(self):
        before = self._state()
        vals = {'visible_app_menu_ids': [(6, 0, self.app.ids)]}
        for values in (vals, {'app_visibility_mode': 'show'}, dict(vals, name='Me')):
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                self.user.with_user(self.user).write(values)
        portal = self.env['res.users'].create({
            'name': 'Input Guard Portal', 'login': 'input_guard_portal',
            'groups_id': [(6, 0, self.env.ref('base.group_portal').ids)],
        })
        # a portal user learns nothing about the menus from the error
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            portal.with_user(portal).write(
                {'visible_app_menu_ids': [(6, 0, self.child.ids)]})
        self.assertEqual(self._state(), before)

    def test_commands_cannot_create_edit_or_delete_a_menu(self):
        # an Access Rights manager has no write access on ir.ui.menu
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self.Menu.with_user(self.manager).create({'name': 'Injected'})
        name = self.app.name
        count = self.Menu.search_count([])
        for fname in ('visible_app_menu_ids', 'invisible_app_menu_ids'):
            for command in ((0, 0, {'name': 'Injected'}),
                            (1, self.app.id, {'name': 'Renamed'}),
                            (2, self.app.id)):
                with self.assertRaises(ValidationError), self.env.cr.savepoint():
                    self.user.with_user(self.manager).write({fname: [command]})
                with self.assertRaises(ValidationError), self.env.cr.savepoint():
                    self.user.write({fname: [command]})
                with self.assertRaises(ValidationError), self.env.cr.savepoint():
                    self.env['res.users'].create({
                        'name': 'Command', 'login': 'input_guard_command',
                        fname: [command],
                    })
        self.env.invalidate_all()
        self.assertEqual(self.app.name, name)
        self.assertEqual(self.Menu.search_count([]), count)

    def test_manager_gets_the_clear_error(self):
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.user.with_user(self.manager).write(
                {'visible_app_menu_ids': [(6, 0, self.child.ids)]})
        self.user.with_user(self.manager).write(
            {'visible_app_menu_ids': [(6, 0, self.app.ids)]})
        self.assertEqual(self.user.visible_app_menu_ids, self.app)
