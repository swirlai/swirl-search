"""
An installation gets its own SECRET_KEY, and is told when it has not.

The key in the .env template files is the same in every copy of SWIRL.
install.sh writes a fresh one into the .env it creates, and SWIRL logs a
warning at start-up while the template key is in use.
"""
import logging
import re
import subprocess
import sys
from pathlib import Path

import pytest

from swirl import secret_key

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = ['.env.dist', '.env.docker', '.env.backstage.dist']
OWN_KEY = 'k' * 60


def key_in(text):
    return re.search(r'(?m)^SECRET_KEY=(.*)$', text).group(1).strip().strip('"\'')


@pytest.fixture(autouse=True)
def fresh_process():
    secret_key.reset_warning()
    yield
    secret_key.reset_warning()


def warnings_in(caplog):
    return [r.getMessage() for r in caplog.records if 'SECRET_KEY that ships' in r.getMessage()]


class TestWarning:

    @pytest.mark.parametrize('template', TEMPLATES)
    def test_the_key_in_each_template_is_recognised(self, settings, template):
        settings.SECRET_KEY = key_in((REPO / template).read_text())

        assert secret_key.uses_shipped_secret_key()

    def test_it_is_logged_once_per_process(self, settings, caplog):
        settings.SECRET_KEY = secret_key.SHIPPED_PREFIX + 'x' * 50
        with caplog.at_level(logging.WARNING, logger='swirl.secret_key'):
            assert secret_key.warn_if_shipped_secret_key()
            assert secret_key.warn_if_shipped_secret_key()

        assert len(warnings_in(caplog)) == 1

    def test_it_says_what_to_do_and_holds_no_key(self, settings, caplog):
        settings.SECRET_KEY = secret_key.SHIPPED_PREFIX + 'x' * 50
        with caplog.at_level(logging.WARNING, logger='swirl.secret_key'):
            secret_key.warn_if_shipped_secret_key()

        (message,) = warnings_in(caplog)
        assert 'secrets.token_urlsafe' in message
        assert 'signs everyone out once' in message
        assert settings.SECRET_KEY not in message

    def test_an_installation_with_its_own_key_is_not_warned(self, settings, caplog):
        settings.SECRET_KEY = OWN_KEY
        with caplog.at_level(logging.WARNING, logger='swirl.secret_key'):
            assert not secret_key.warn_if_shipped_secret_key()

        assert warnings_in(caplog) == []

    def test_start_up_runs_the_check(self, monkeypatch):
        from django.apps import apps
        calls = []
        monkeypatch.setattr(secret_key, 'warn_if_shipped_secret_key', lambda: calls.append(1))

        apps.get_app_config('swirl').ready()

        assert calls == [1]


class TestInstallScript:
    """The step install.sh runs right after it copies .env.dist to .env."""

    @staticmethod
    def step():
        script = (REPO / 'install.sh').read_text()
        match = re.search(r"cp \.env\.dist \.env\n.*?python - <<'PY'\n(.*?)\nPY\n", script, re.S)
        assert match, 'install.sh no longer generates a SECRET_KEY after copying .env.dist'
        return match.group(1)

    def run(self, folder):
        return subprocess.run([sys.executable, '-c', self.step()], cwd=folder, capture_output=True, text=True, timeout=60)

    def test_the_new_env_file_gets_a_key_of_its_own(self, tmp_path):
        template = (REPO / '.env.dist').read_text()
        (tmp_path / '.env').write_text(template)

        assert self.run(tmp_path).returncode == 0

        written = (tmp_path / '.env').read_text()
        new_key = key_in(written)
        assert new_key != key_in(template)
        assert not new_key.startswith(secret_key.SHIPPED_PREFIX)
        assert len(new_key) >= 50 and re.fullmatch(r'[A-Za-z0-9_-]+', new_key)
        def others(text):
            return [line for line in text.split('\n') if not line.startswith('SECRET_KEY=')]
        assert others(written) == others(template)

    def test_two_installations_get_different_keys(self, tmp_path):
        keys = []
        for name in ('one', 'two'):
            folder = tmp_path / name
            folder.mkdir()
            (folder / '.env').write_text((REPO / '.env.dist').read_text())
            self.run(folder)
            keys.append(key_in((folder / '.env').read_text()))

        assert keys[0] != keys[1]

    def test_a_file_with_no_key_line_is_reported_and_left_alone(self, tmp_path):
        (tmp_path / '.env').write_text('ALLOWED_HOSTS=localhost\n')

        assert self.run(tmp_path).returncode != 0
        assert (tmp_path / '.env').read_text() == 'ALLOWED_HOSTS=localhost\n'

    def test_only_a_newly_copied_file_is_touched(self):
        script = (REPO / 'install.sh').read_text()
        found = script.index('if [ -f ".env" ]; then')
        copied = script.index('cp .env.dist .env')

        assert found < copied < script.index("python - <<'PY'", copied)
        assert 'SECRET_KEY' not in script[found:script.index('else', found)]
