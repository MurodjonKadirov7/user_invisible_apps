from odoo import _, api, fields, models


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

    def write(self, vals):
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
