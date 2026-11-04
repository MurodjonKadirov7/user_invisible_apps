from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


class ResUsers(models.Model):
    _inherit = 'res.users'

    app_visibility_mode = fields.Selection(
        [('hide', 'Hide selected apps'),
         ('show', 'Show only selected apps')],
        string='App Visibility', default='hide', required=True,
        help="Hide selected apps: the chosen apps disappear from the home "
             "screen.\nShow only selected apps: every other app disappears; "
             "with nothing chosen nothing is hidden.")
    invisible_app_menu_ids = fields.Many2many(
        'ir.ui.menu', 'res_users_invisible_app_menu_rel',
        'user_id', 'menu_id', string='Invisible Apps',
        domain=[('parent_id', '=', False)],
        help="Apps hidden from this user's home screen. Purely visual: "
             "access rights are untouched, so records of these apps opened "
             "from other apps keep working without access errors.")
    visible_app_menu_ids = fields.Many2many(
        'ir.ui.menu', 'res_users_visible_app_menu_rel',
        'user_id', 'menu_id', string='Visible Apps',
        domain=[('parent_id', '=', False)],
        help="The only apps shown on this user's home screen. Purely "
             "visual: access rights are untouched.")

    def _get_hidden_app_menus(self):
        """The root menus this user does not see, according to the mode."""
        self.ensure_one()
        if self.app_visibility_mode != 'show':
            return self.invisible_app_menu_ids
        if not self.visible_app_menu_ids:
            return self.env['ir.ui.menu']
        roots = self.env['ir.ui.menu'].search([('parent_id', '=', False)])
        return roots - self.visible_app_menu_ids

    @api.onchange('invisible_app_menu_ids')
    def _onchange_invisible_app_menu_ids(self):
        # Warn only about the apps just added (not the already saved ones)
        # and only where the user actually has access; apps the user cannot
        # see anyway would just make the warning longer.
        # _origin maps the onchange NewId records to their real ids, so the
        # set operations below compare like with like.
        added = (self.invisible_app_menu_ids._origin
                 - self._origin.invisible_app_menu_ids)
        lines = []
        for menu in added:
            if not menu.group_ids:
                lines.append(_(
                    "%(app)s: available to every user", app=menu.name))
                continue
            common = menu.group_ids & self.all_group_ids._origin
            if common:
                lines.append("%s: %s" % (
                    menu.name, ", ".join(common.mapped('full_name'))))
        if not lines:
            return
        return {'warning': {
            'title': _("Access rights stay unchanged"),
            'message': _(
                "%(apps)s\n\n"
                "Hiding only removes the icon — the access above stays.",
                apps="\n".join(lines)),
        }}

    def _uia_linked_menu_ids(self, value):
        """The ids a many2many value links, read the way the ORM reads it
        (_RelationalMulti.write_batch). These fields only pick apps: the
        commands that create, edit or delete a menu are refused."""
        if not value:
            return []
        if isinstance(value, models.BaseModel):
            return value.ids
        ids = []
        try:
            if not isinstance(value, (list, tuple)):
                raise TypeError
            for item in value:
                if not isinstance(item, (list, tuple)):
                    ids.append(item)
                elif item[0] == Command.LINK:
                    ids.append(item[1])
                elif item[0] == Command.SET:
                    ids.extend(item[2])
                elif item[0] == Command.UNLINK:
                    if type(item[1]) is not int:
                        raise TypeError
                elif item[0] != Command.CLEAR:
                    raise TypeError
        except (IndexError, TypeError) as exc:
            raise ValidationError(_("The list of apps is not valid.")) from exc
        return ids

    def _uia_check_app_vals(self, vals):
        """Refuse what the ORM would otherwise round (2.7 becomes menu 3),
        report with a raw database error, or store without any effect: the
        domain of the fields hides a sub-menu when the list is read back."""
        if 'app_visibility_mode' in vals:
            mode = vals['app_visibility_mode']
            modes = self._fields['app_visibility_mode'].get_values(self.env)
            if not isinstance(mode, str) or mode not in modes:
                raise ValidationError(_(
                    "App Visibility must be one of: %(modes)s",
                    modes=", ".join(modes)))
        Menu = self.env['ir.ui.menu'].with_context(active_test=True)
        for fname in ('invisible_app_menu_ids', 'visible_app_menu_ids'):
            ids = self._uia_linked_menu_ids(vals.get(fname))
            # int only: bool is excluded, 2**31 and above do not fit the column
            usable = {i for i in ids if type(i) is int and 0 < i < 2 ** 31}
            menus = Menu.search([('id', 'in', list(usable))]) if usable else Menu
            missing = [i for i in ids if type(i) is not int or i not in menus._ids]
            if missing:
                raise ValidationError(_(
                    "These apps do not exist or are archived: %(ids)s",
                    ids=", ".join(str(i) for i in missing[:10])))
            sub_menus = menus.filtered('parent_id')
            if fname == 'visible_app_menu_ids' and sub_menus:
                raise ValidationError(_(
                    "Only whole apps can be chosen, these are sub-menus: %(menus)s",
                    menus=", ".join(sub_menus[:10].mapped('display_name'))))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._uia_check_app_vals(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._uia_check_app_vals(vals)
        res = super().write(vals)
        if vals.keys() & {'app_visibility_mode', 'invisible_app_menu_ids',
                          'visible_app_menu_ids'}:
            # load_menus is ormcached per user; drop the stale menu tree
            self.env.registry.clear_cache()
            self._uia_notify_menus_changed()
        return res

    def _uia_notify_menus_changed(self):
        """Make open sessions reload their menus: otherwise a hidden app stays
        on the home screen and in the keyboard search until the page is reloaded
        (menus_watch_service.js listens to this message)."""
        bus = self.env['bus.bus']
        for partner in self.partner_id:
            bus._sendone(partner, 'user_invisible_apps.menus_changed', {})
