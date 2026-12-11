"""Theme choice for the modern view: cookie, stylesheets and opt-outs."""
import unittest

from core.state import StateStore
from Interfata.app import create_app
from Interfata.appearance import THEME_COOKIE, THEMES
from tests.test_web import Tags


def stylesheets(html):
    return {a['href'].split('/')[-1]: a.get('media') for t, a in Tags(html).tags
            if t == 'link' and a.get('rel') == 'stylesheet'}


def meta(html, name):
    return next((a for t, a in Tags(html).tags if t == 'meta' and a.get('name') == name), None)


class ThemeTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app(StateStore(demo=True), protect=False).test_client()

    def test_default_follows_device_preference(self):
        html = self.client.get('/?view=modern').text
        self.assertIn('data-theme="auto"', html)
        self.assertEqual(stylesheets(html), {'dashboard.css': None,
                                             'theme-ember.css': '(prefers-color-scheme: dark)'})
        self.assertEqual(meta(html, 'color-scheme')['content'], 'light dark')
        self.assertIsNotNone(meta(html, 'darkreader-lock'))

    def test_choice_is_remembered_and_applied(self):
        for theme, sheet, scheme in (('linen', 'theme-linen.css', 'only light'),
                                     ('ember', 'theme-ember.css', 'dark'),
                                     ('berry', None, 'only light')):
            with self.subTest(theme=theme):
                response = self.client.get(f'/?view=modern&theme={theme}')
                self.assertIn(f'{THEME_COOKIE}={theme}', response.headers['Set-Cookie'])
                self.assertIn('HttpOnly', response.headers['Set-Cookie'])
                # The cookie carries the choice to later pages without the parameter.
                html = self.client.get('/system?view=modern').text
                self.assertIn(f'data-theme="{theme}"', html)
                expected = {'dashboard.css': None, **({sheet: None} if sheet else {})}
                self.assertEqual(stylesheets(html), expected)
                self.assertEqual(meta(html, 'color-scheme')['content'], scheme)

    def test_unknown_theme_is_ignored(self):
        response = self.client.get('/?view=modern&theme=../../etc')
        self.assertNotIn(THEME_COOKIE, response.headers.get('Set-Cookie', ''))
        self.assertIn('data-theme="auto"', response.text)

    def test_picker_lists_every_theme_in_romanian(self):
        html = self.client.get('/?view=modern&lang=ro').text
        for name in ('Automat', 'Vatra cu zmeură', 'Birou de in', 'Jar de seară'):
            self.assertIn(name, html)
        links = [a['href'] for t, a in Tags(html).tags if t == 'a' and 'theme=' in a.get('href', '')]
        self.assertEqual(len(links), len(THEMES))

    def test_basic_view_is_untouched(self):
        html = self.client.get('/?view=basic&theme=ember').text
        self.assertEqual(stylesheets(html), {'basic.css': None})
        self.assertNotIn('data-theme', html)
        self.assertIsNone(meta(html, 'darkreader-lock'))


if __name__ == '__main__':
    unittest.main()
