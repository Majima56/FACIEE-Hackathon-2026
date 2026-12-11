"""Colour theme for the modern browser view, chosen per browser.

The choice travels like the language: a `?theme=` link sets a long-lived cookie,
and every later page reads it. The Dillo kiosk (basic view) ignores themes.

`auto` is the default: the warm light theme, switching to the dark theme when the
device prefers dark colours (the dark stylesheet is linked with a media query, so
no script is needed). Each theme is one small stylesheet of colour overrides on
top of dashboard.css; see Interfata/README.md.
"""

from urllib.parse import urlencode

from flask import g, request

THEME_COOKIE = 'hearth_theme'
DEFAULT_THEME = 'auto'
# id: (name, character, overriding stylesheet or None, color-scheme hint)
THEMES = {
    'auto': ('Automatic', 'Light or dark, as your device prefers', None, 'light dark'),
    'berry': ('Raspberry Hearth', 'Warm and cosy: berry tones and small home motifs', None, 'only light'),
    'linen': ('Linen Desk', 'Calm and businesslike: beige and pastel tones', 'theme-linen.css', 'only light'),
    'ember': ('Evening Embers', 'Dark and restful, with the glow of embers', 'theme-ember.css', 'dark'),
}


def browser_theme(app):
    @app.before_request
    def select_theme():
        selected = request.args.get('theme')
        preferred = request.cookies.get(THEME_COOKIE)
        g.theme = (selected if selected in THEMES else
                   preferred if preferred in THEMES else DEFAULT_THEME)

    @app.after_request
    def remember_theme(response):
        if (request.endpoint != 'static' and request.method == 'GET'
                and request.args.get('theme') in THEMES):
            response.set_cookie(THEME_COOKIE, g.theme, max_age=31536000,
                                httponly=True, samesite='Lax', secure=request.is_secure)
        return response

    @app.context_processor
    def theme_controls():
        def theme_url(theme):
            args = request.args.to_dict(flat=True)
            args['theme'] = theme
            return request.path + '?' + urlencode(args)

        theme = getattr(g, 'theme', DEFAULT_THEME)
        return {'theme': theme, 'themes': THEMES, 'theme_url': theme_url}
