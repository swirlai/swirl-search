"""
The admin's Light / Dark control also sets the theme of SWIRL's
search pages (Galaxy).

The two keep separate choices in the browser: the Django admin under ``theme``
("light", "dark" or "auto"), Galaxy under ``isDark`` ("Light" or "Dark"). Both
are served from the same host, so they share one browser storage. When someone
uses the admin's control, a small script writes Galaxy's value too; Galaxy does
the same in the other direction. Both controls stay.

These tests hold three things in place:

- the script is on every admin page, signed in or not;
- Django's own theme script still uses the names the link relies on, so a
  Django upgrade that renames them fails here and does not quietly unlink the
  two;
- what the script does on a click, run for real under Node when it is
  installed (it is on the CI runners).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest
from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.template.loader import get_template
from django.test import Client

SCRIPT_NAME = 'admin/js/swirl-theme-link.js'
SCRIPT_TAG = '<script src="/admin/js/swirl-theme-link.js"></script>'
DJANGO_THEME_TAG = 'admin/js/theme.js'

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.join(os.path.dirname(HERE), 'static', 'admin', 'js', 'swirl-theme-link.js')


# ---------------------------------------------------------------------------
# the script is on the admin's pages
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestTheScriptIsOnAdminPages:

    def test_the_sign_in_page_has_it(self):
        page = Client().get('/admin/login/').content.decode()

        # No control on this page in Community; the script is still there so
        # the page behaves the same wherever a control appears.
        assert page.count(SCRIPT_TAG) == 1
        assert DJANGO_THEME_TAG in page

    def test_a_signed_in_page_has_it(self):
        admin = User.objects.create_superuser('theme-link-admin', 'a@example.com', 'x')
        client = Client()
        client.force_login(admin)

        page = client.get('/admin/auth/group/').content.decode()

        assert page.count(SCRIPT_TAG) == 1
        assert 'class="theme-toggle"' in page

    def test_the_file_is_shipped_where_the_page_asks_for_it(self):
        found = finders.find(SCRIPT_NAME)

        assert found, f'{SCRIPT_NAME} is not among the static files'
        assert os.path.samefile(found, SCRIPT_PATH)


# ---------------------------------------------------------------------------
# what the link relies on in Django
# ---------------------------------------------------------------------------

class TestDjangoStillUsesTheNamesTheLinkReliesOn:

    def django_theme_script(self):
        path = finders.find(DJANGO_THEME_TAG)
        assert path, "Django's admin/js/theme.js is not among the static files"
        with open(path) as handle:
            return handle.read()

    def test_django_stores_its_choice_under_theme(self):
        script = self.django_theme_script()

        assert 'localStorage.setItem("theme", mode)' in script
        assert 'localStorage.getItem("theme")' in script

    def test_django_knows_the_three_settings(self):
        script = self.django_theme_script()

        for setting in ('"light"', '"dark"', '"auto"'):
            assert setting in script

    def test_django_finds_its_control_by_the_theme_toggle_class(self):
        assert 'getElementsByClassName("theme-toggle")' in self.django_theme_script()

        toggle = get_template('admin/color_theme_toggle.html').render({})
        assert '<button class="theme-toggle">' in toggle


# ---------------------------------------------------------------------------
# what the script does
# ---------------------------------------------------------------------------

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const scenario = JSON.parse(fs.readFileSync(0, 'utf8'));
const code = fs.readFileSync(process.argv[1], 'utf8');

const store = new Map(Object.entries(scenario.storage || {}));
const writes = [];
const listeners = [];
const localStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => {
    if ((scenario.refuse || []).includes(key)) { throw new Error('storage refused the write'); }
    writes.push(key);
    store.set(key, String(value));
  },
};
const sandbox = {
  localStorage,
  window: { localStorage, matchMedia: (query) => ({ matches: !!scenario.osDark && /dark/.test(query) }) },
  document: { addEventListener: (type, handler) => listeners.push([type, handler]) },
};
vm.runInNewContext(code, sandbox);
const writesAtLoad = writes.slice();

let error = null;
for (const click of scenario.clicks || []) {
  // Django's own handler runs on the button first and stores the new setting.
  if (click.on === 'toggle' || click.on === 'icon-in-toggle') {
    if (click.djangoStores !== undefined) { store.set('theme', click.djangoStores); }
  }
  const inToggle = click.on === 'toggle' || click.on === 'icon-in-toggle';
  const target = click.on === 'nothing'
    ? null
    : { closest: (selector) => (inToggle && selector === '.theme-toggle' ? {} : null) };
  try {
    listeners.filter(([type]) => type === 'click').forEach(([, handler]) => handler({ target }));
  } catch (e) {
    error = String(e);
  }
}
process.stdout.write(JSON.stringify({
  storage: Object.fromEntries(store), writesAtLoad, error,
  listens: listeners.map(([type]) => type),
}));
"""

needs_node = pytest.mark.skipif(shutil.which('node') is None, reason='Node is not installed')


def run(**scenario):
    done = subprocess.run(
        ['node', '-e', HARNESS, SCRIPT_PATH], input=json.dumps(scenario),
        capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def click_toggle(django_stores, on='toggle'):
    return {'on': on, 'djangoStores': django_stores}


@needs_node
class TestUsingTheAdminControlSetsGalaxyToo:

    def test_dark_in_the_admin_is_dark_in_galaxy(self):
        result = run(storage={'isDark': 'Light'}, clicks=[click_toggle('dark')])

        assert result['storage'] == {'isDark': 'Dark', 'theme': 'dark'}

    def test_light_in_the_admin_is_light_in_galaxy(self):
        result = run(storage={'isDark': 'Dark'}, clicks=[click_toggle('light')])

        assert result['storage'] == {'isDark': 'Light', 'theme': 'light'}

    def test_auto_follows_a_dark_operating_system(self):
        result = run(storage={'isDark': 'Light'}, osDark=True, clicks=[click_toggle('auto')])

        assert result['storage']['isDark'] == 'Dark'

    def test_auto_follows_a_light_operating_system(self):
        result = run(storage={'isDark': 'Dark'}, osDark=False, clicks=[click_toggle('auto')])

        assert result['storage']['isDark'] == 'Light'

    def test_galaxy_gets_a_value_even_if_it_never_had_one(self):
        result = run(storage={}, clicks=[click_toggle('dark')])

        assert result['storage']['isDark'] == 'Dark'

    def test_a_click_on_the_icon_inside_the_control_counts(self):
        result = run(storage={'isDark': 'Light'}, clicks=[click_toggle('dark', on='icon-in-toggle')])

        assert result['storage']['isDark'] == 'Dark'

    def test_going_round_the_three_settings_keeps_galaxy_in_step(self):
        result = run(storage={}, osDark=False, clicks=[
            click_toggle('dark'), click_toggle('light'), click_toggle('auto'), click_toggle('dark')])

        assert result['storage'] == {'isDark': 'Dark', 'theme': 'dark'}

    def test_it_only_ever_writes_a_value_galaxy_knows(self):
        for stored in ('dark', 'light', 'auto', 'purple', ''):
            for os_dark in (True, False):
                result = run(storage={}, osDark=os_dark, clicks=[click_toggle(stored)])

                assert result['storage']['isDark'] in ('Dark', 'Light'), (stored, os_dark)


@needs_node
class TestTheLinkStaysOutOfTheWay:

    def test_opening_an_admin_page_changes_nothing(self):
        """Only using a control moves the other one. Someone whose two
        choices differ today keeps both until they touch one."""
        result = run(storage={'isDark': 'Light', 'theme': 'dark'})

        assert result['writesAtLoad'] == []
        assert result['storage'] == {'isDark': 'Light', 'theme': 'dark'}
        assert result['listens'] == ['click']

    def test_a_click_elsewhere_on_the_page_changes_nothing(self):
        result = run(storage={'isDark': 'Light', 'theme': 'dark'},
                     clicks=[{'on': 'elsewhere'}, {'on': 'nothing'}])

        assert result['storage'] == {'isDark': 'Light', 'theme': 'dark'}
        assert result['error'] is None

    def test_the_admin_setting_itself_is_left_to_django(self):
        result = run(storage={'isDark': 'Light'}, osDark=True, clicks=[click_toggle('auto')])

        assert result['storage']['theme'] == 'auto'

    def test_a_refused_write_does_not_break_the_page(self):
        result = run(storage={'isDark': 'Light'}, refuse=['isDark'], clicks=[click_toggle('dark')])

        assert result['error'] is None
        assert result['storage'] == {'isDark': 'Light', 'theme': 'dark'}
