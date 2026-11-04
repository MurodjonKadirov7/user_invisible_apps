from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def get_user_roots(self):
        # PWA shortcuts (web/controllers/webmanifest.py) and, through
        # load_menus_root, the apps menu of the website.
        return super().get_user_roots() - self.env.user.sudo()._get_hidden_app_menus()

    def _load_menus_blacklist(self):
        res = super()._load_menus_blacklist()
        return res + self.env.user.sudo()._get_hidden_app_menus().ids
