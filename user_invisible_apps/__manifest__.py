# Copyright todoo.uz. License OPL-1 (Odoo Proprietary License v1.0).
{
    'name': 'User Invisible Apps | Hide Apps per User from the Home Screen',
    'version': '19.0.1.5.0',
    'category': 'Extra Tools',
    'summary': 'Declutter Odoo per user: hide chosen apps, or show only the chosen ones, on the '
               'home screen and menu search, live, without touching access rights',
    'description': """
User Invisible Apps
===================
Adds an "App Visibility" tab to the user form with two modes: hide the chosen
apps from that user's home screen (and menu navigation), or show only the chosen
ones, so unused apps do not distract the operator.

This is purely visual — access rights are untouched. Even with the icon
hidden, records of the hidden app opened from another app (links, actions,
related documents) keep working without access errors.
""",
    'author': 'todoo.uz',
    'website': 'https://todoo.uz',
    'support': 'info@todoo.uz',
    'license': 'OPL-1',
    'price': 4.90,
    'currency': 'USD',
    'images': ['static/description/banner.png'],
    'depends': ['web', 'bus'],
    'data': [
        'views/res_users_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'user_invisible_apps/static/src/menus_watch_service.js',
        ],
    },
    'installable': True,
    'application': False,
}
