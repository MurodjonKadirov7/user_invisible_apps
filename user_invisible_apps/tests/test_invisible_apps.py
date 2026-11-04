from odoo.exceptions import AccessError
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestUserInvisibleApps(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.group_user = cls.env.ref('base.group_user')
        cls.user = cls.env['res.users'].create({
            'name': 'Invisible Apps Operator',
            'login': 'invisible_apps_operator',
            'group_ids': [(6, 0, [cls.group_user.id])],
        })
        action = cls.env['ir.actions.act_window'].create({
            'name': 'Invisible Apps Test Partners',
            'res_model': 'res.partner',
        })
        cls.app_menu = cls.env['ir.ui.menu'].create({
            'name': 'Invisible Apps Test App',
            'action': 'ir.actions.act_window,%d' % action.id,
        })
        cls.child_menu = cls.env['ir.ui.menu'].create({
            'name': 'Invisible Apps Test Child',
            'parent_id': cls.app_menu.id,
            'action': 'ir.actions.act_window,%d' % action.id,
        })
        cls.Menu = cls.env['ir.ui.menu']

    def test_blacklist_follows_user_field(self):
        Menu = self.Menu.with_user(self.user)
        self.assertNotIn(self.app_menu.id, Menu._load_menus_blacklist())
        self.user.invisible_app_menu_ids = self.app_menu
        self.assertIn(self.app_menu.id, Menu._load_menus_blacklist())
        # only the flagged user is affected
        self.assertNotIn(self.app_menu.id, self.Menu._load_menus_blacklist())

    def test_load_menus_hides_app_and_children_after_write(self):
        Menu = self.Menu.with_user(self.user)
        menus = Menu.load_menus(False)
        self.assertIn(self.app_menu.id, menus)
        self.assertIn(self.child_menu.id, menus)
        # write must drop the per-user ormcache of load_menus
        self.user.invisible_app_menu_ids = self.app_menu
        menus = Menu.load_menus(False)
        self.assertNotIn(self.app_menu.id, menus)
        self.assertNotIn(self.child_menu.id, menus,
                         "children of a hidden app must disappear too")
        self.assertNotIn(self.app_menu.id, menus['root']['children'])
        self.user.invisible_app_menu_ids = [(5, 0, 0)]
        menus = Menu.load_menus(False)
        self.assertIn(self.app_menu.id, menus)
        self.assertIn(self.child_menu.id, menus)

    def test_create_user_with_hidden_apps(self):
        user = self.env['res.users'].create({
            'name': 'Invisible Apps Operator 2',
            'login': 'invisible_apps_operator2',
            'group_ids': [(6, 0, [self.group_user.id])],
            'invisible_app_menu_ids': [(6, 0, [self.app_menu.id])],
        })
        menus = self.Menu.with_user(user).load_menus(False)
        self.assertNotIn(self.app_menu.id, menus)
        self.assertNotIn(self.child_menu.id, menus)

    def _onchange_result(self, menus):
        # the assertions read the English wording, whatever languages are loaded
        virtual = self.env['res.users'].with_context(lang='en_US').new(
            {'invisible_app_menu_ids': [(6, 0, menus.ids)]},
            origin=self.user)
        return virtual._onchange_invisible_app_menu_ids()

    def test_onchange_warning_lists_access_per_app(self):
        locked_group = self.env['res.groups'].create(
            {'name': 'Invisible Apps Locked Group'})
        menu_common = self.env['ir.ui.menu'].create({
            'name': 'Invisible Apps Common App',
            'group_ids': [(6, 0, [self.group_user.id])],
        })
        menu_locked = self.env['ir.ui.menu'].create({
            'name': 'Invisible Apps Locked App',
            'group_ids': [(6, 0, [locked_group.id])],
        })
        res = self._onchange_result(
            self.app_menu + menu_common + menu_locked)
        message = res['warning']['message']
        self.assertTrue(res['warning']['title'])
        # app without groups
        self.assertIn('available to every user', message)
        # app whose group the user has, reported by full_name
        self.assertIn(self.group_user.full_name, message)
        # apps the user cannot access are left out entirely
        self.assertNotIn(menu_locked.name, message)

    def test_onchange_warns_only_about_new_apps(self):
        menu_common = self.env['ir.ui.menu'].create({
            'name': 'Invisible Apps Common App 2',
            'group_ids': [(6, 0, [self.group_user.id])],
        })
        self.user.invisible_app_menu_ids = self.app_menu
        res = self._onchange_result(self.app_menu + menu_common)
        message = res['warning']['message']
        # only the newly added app is mentioned, not the saved one
        self.assertIn(menu_common.name, message)
        self.assertNotIn(self.app_menu.name, message)

    def test_onchange_no_new_accessible_apps_no_warning(self):
        self.user.invisible_app_menu_ids = self.app_menu
        self.assertFalse(self._onchange_result(self.app_menu))
        # removing an app must not warn either
        self.assertFalse(self._onchange_result(self.Menu))
        self.assertFalse(self.user._onchange_invisible_app_menu_ids())

    def test_access_untouched(self):
        self.user.invisible_app_menu_ids = self.app_menu
        # menu visibility outside the home screen stays intact
        visible = (self.app_menu + self.child_menu).with_user(
            self.user)._filter_visible_menus()
        self.assertEqual(len(visible), 2)
        # records behind the hidden app stay readable
        partner = self.env['res.partner'].create({'name': 'Hidden App Partner'})
        self.assertEqual(
            partner.with_user(self.user).read(['name'])[0]['name'],
            'Hidden App Partner')

    def test_open_sessions_are_notified(self):
        bus = self.env['bus.bus']
        before = bus.search_count([])
        self.user.write({'name': 'Renamed Operator'})
        self.assertEqual(bus.search_count([]), before, 'unrelated write: no message')
        self.user.invisible_app_menu_ids = self.app_menu
        self.env.cr.precommit.run()
        messages = bus.search([], order='id desc', limit=1)
        self.assertIn('user_invisible_apps.menus_changed', messages.message)

    def test_every_user_of_a_batch_is_affected(self):
        other = self.user.copy({'login': 'invisible_apps_operator_copy'})
        (self.user | other).write({'invisible_app_menu_ids': [(6, 0, self.app_menu.ids)]})
        for user in self.user | other:
            self.assertNotIn(self.app_menu.id, self.Menu.with_user(user).load_menus(False))

    def test_other_app_lists_hide_the_app(self):
        # get_user_roots: PWA shortcuts; load_menus_root: apps menu of the website
        Menu = self.Menu.with_user(self.user)
        self.assertIn(self.app_menu, Menu.get_user_roots())
        self.assertIn(self.app_menu.id, Menu.load_menus_root()['all_menu_ids'])
        self.user.invisible_app_menu_ids = self.app_menu
        self.assertNotIn(self.app_menu, Menu.get_user_roots())
        self.assertNotIn(self.app_menu.id, Menu.load_menus_root()['all_menu_ids'])

    def test_hiding_every_app(self):
        Menu = self.Menu.with_user(self.user)
        self.user.invisible_app_menu_ids = Menu.get_user_roots()
        menus = Menu.load_menus(False)
        self.assertEqual(list(menus), ['root'])
        self.assertEqual(menus['root']['children'], [])
        self.assertFalse(Menu.get_user_roots())

    def test_a_sub_menu_id_hides_its_branch_only(self):
        # Not offered by the form (domain on the field), reachable through RPC
        sibling = self.child_menu.copy({'name': 'Invisible Apps Test Sibling'})
        self.user.invisible_app_menu_ids = self.child_menu
        menus = self.Menu.with_user(self.user).load_menus(False)
        self.assertIn(self.app_menu.id, menus)
        self.assertIn(sibling.id, menus)
        self.assertNotIn(self.child_menu.id, menus)

    def test_only_access_rights_managers_write_the_list(self):
        other = self.user.copy({'login': 'invisible_apps_operator_other'})
        vals = {'invisible_app_menu_ids': [(6, 0, self.app_menu.ids)]}
        for record, values in ((self.user, vals), (other, vals), (self.user, dict(vals, name='Me'))):
            with self.assertRaises(AccessError):
                record.with_user(self.user).write(values)
        self.assertFalse(self.user.invisible_app_menu_ids)
        manager = self.user.copy({
            'login': 'invisible_apps_manager',
            'group_ids': [(6, 0, (self.group_user + self.env.ref('base.group_erp_manager')).ids)],
        })
        other.with_user(manager).write(vals)
        self.assertEqual(other.invisible_app_menu_ids, self.app_menu)
        self.assertIn(self.app_menu.id, self.Menu.with_user(other)._load_menus_blacklist())

    def test_show_only_mode(self):
        Menu = self.Menu.with_user(self.user)
        other = self.env['ir.ui.menu'].create({
            'name': 'Invisible Apps Other App',
            'action': self.app_menu.action,
        })
        # an app on the hide list does not matter in this mode
        self.user.write({
            'app_visibility_mode': 'show',
            'invisible_app_menu_ids': [(6, 0, [self.app_menu.id])],
        })
        menus = Menu.load_menus(False)
        # empty list hides nothing
        self.assertIn(self.app_menu.id, menus)
        self.assertIn(other.id, menus)
        self.user.visible_app_menu_ids = self.app_menu
        menus = Menu.load_menus(False)
        self.assertIn(self.app_menu.id, menus)
        self.assertIn(self.child_menu.id, menus)
        self.assertNotIn(other.id, menus)
        self.assertEqual(menus['root']['children'], [self.app_menu.id])
        # back to hide mode: the hide list applies again
        self.user.app_visibility_mode = 'hide'
        menus = Menu.load_menus(False)
        self.assertNotIn(self.app_menu.id, menus)
        self.assertIn(other.id, menus)

    def test_show_only_mode_covers_a_new_app_and_the_other_lists(self):
        self.user.write({'app_visibility_mode': 'show',
                         'visible_app_menu_ids': [(6, 0, self.app_menu.ids)]})
        Menu = self.Menu.with_user(self.user)
        self.assertEqual(Menu.get_user_roots(), self.app_menu)
        # an app installed later stays hidden, without touching the user
        later = self.env['ir.ui.menu'].create({
            'name': 'Invisible Apps Later App', 'action': self.app_menu.action,
        })
        self.assertIn(later.id, Menu._load_menus_blacklist())
        self.assertNotIn(later, Menu.get_user_roots())

    def test_changing_the_mode_reaches_open_sessions(self):
        bus = self.env['bus.bus']
        for vals in ({'app_visibility_mode': 'show'},
                     {'visible_app_menu_ids': [(6, 0, self.app_menu.ids)]}):
            self.user.write(vals)
            self.env.cr.precommit.run()
            self.assertIn('user_invisible_apps.menus_changed',
                          bus.search([], order='id desc', limit=1).message, vals)

    def test_mode_does_not_change_access(self):
        self.user.write({'app_visibility_mode': 'show',
                         'visible_app_menu_ids': [(6, 0, self.app_menu.ids)]})
        partner = self.env['res.partner'].create({'name': 'Still Readable'})
        self.assertEqual(partner.with_user(self.user).read(['name'])[0]['name'], 'Still Readable')

    def test_a_user_cannot_change_their_own_mode(self):
        with self.assertRaises(AccessError):
            self.user.with_user(self.user).write({'app_visibility_mode': 'show'})

