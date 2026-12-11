"""Browser locale shared by the HTML views and live presentation API."""

import json
from pathlib import Path
from urllib.parse import urlencode

from flask import g, has_request_context, request

DEFAULT_LANGUAGE = 'ro'
LANGUAGES = {'ro': 'Română', 'en': 'English'}
LANGUAGE_COOKIE = 'hearth_language'
CATALOG = json.loads(Path(__file__).with_name('ro.json').read_text(encoding='utf-8'))


def translate_to(language, message, **values):
    """Translate outside a request, e.g. for notifications sent by a worker."""
    if not isinstance(message, str):
        return message
    result = CATALOG.get(message, message) if language == 'ro' else message
    if not values:
        return result
    try:
        return result.format(**values)
    except (KeyError, IndexError, ValueError):
        # A catalog mistake must not hide the event; fall back to the source text.
        return message.format(**values)


def translate(message, **values):
    language = getattr(g, 'language', 'en') if has_request_context() else 'en'
    return translate_to(language, message, **values)


ACTION_PREFIXES = ('No physical mapping or confirmed safe state is configured.',
                   'Logical state only; no physical output is configured.',
                   'Command queued for configured outputs; the Arduino confirms each one.')


def action_reason(message, values=None):
    values = values or {}
    for prefix in ACTION_PREFIXES:
        if message.startswith(prefix + ' '):
            return translate(prefix) + ' ' + translate(message[len(prefix) + 1:], **values)
    return translate(message, **values)


def browser_locale(app):
    @app.before_request
    def select_language():
        selected = request.args.get('lang')
        preferred = request.cookies.get(LANGUAGE_COOKIE)
        g.language = (selected if selected in LANGUAGES else
                      preferred if preferred in LANGUAGES else DEFAULT_LANGUAGE)

    @app.after_request
    def remember_language(response):
        if request.endpoint != 'static':
            response.headers['Content-Language'] = g.language
            response.vary.add('Cookie')
            if request.method == 'GET' and request.args.get('lang') in LANGUAGES:
                response.set_cookie(LANGUAGE_COOKIE, g.language, max_age=31536000,
                                    httponly=True, samesite='Lax', secure=request.is_secure)
        return response

    @app.context_processor
    def language_controls():
        def language_url(language):
            args = request.args.to_dict(flat=True)
            args['lang'] = language
            return request.path + '?' + urlencode(args)

        return {'language': g.language, 'languages': LANGUAGES,
                'language_url': language_url, '_': translate, 'action_reason': action_reason}
