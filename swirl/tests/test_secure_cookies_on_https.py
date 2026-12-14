"""
On an https deployment the session and CSRF cookies are marked Secure.

Without the flag a browser also sends them over plain http. The flags follow
PROTOCOL and can be set directly for a deployment that must also answer over
http.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings

REPO = Path(__file__).resolve().parents[2]
PASSWORD = 'not-a-real-password'


def flags(**env):
    """SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE as a fresh process works them out."""
    code = "from django.conf import settings as s; print(s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE)"
    environment = {k: v for k, v in os.environ.items() if k not in ('SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE')}
    environment.update(env, DJANGO_SETTINGS_MODULE='swirl_server.settings')
    done = subprocess.run([sys.executable, '-c', code], cwd=REPO, env=environment, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-500:]
    return done.stdout.split()[-2:]


def test_https_turns_both_flags_on():
    assert flags(PROTOCOL='https') == ['True', 'True']


def test_http_leaves_both_flags_off():
    assert flags(PROTOCOL='http') == ['False', 'False']


def test_an_https_deployment_can_turn_them_off():
    assert flags(PROTOCOL='https', SESSION_COOKIE_SECURE='false', CSRF_COOKIE_SECURE='false') == ['False', 'False']


@pytest.fixture
def user(db):
    return User.objects.create_superuser('cookie_user', password=PASSWORD)


def admin_sign_in(user):
    client = Client()
    page = client.get('/admin/login/')
    return page, client.post('/admin/login/', {'username': user.username, 'password': PASSWORD, 'next': '/admin/'})


def test_sign_in_sets_secure_cookies_when_the_flags_are_on(user):
    with override_settings(SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True):
        page, response = admin_sign_in(user)

    assert response.status_code == 302
    assert response.cookies['sessionid']['secure']
    assert page.cookies['csrftoken']['secure']


def test_sign_in_sets_plain_cookies_when_the_flags_are_off(user):
    with override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False):
        page, response = admin_sign_in(user)

    assert response.status_code == 302
    assert not response.cookies['sessionid']['secure']
    assert not page.cookies['csrftoken']['secure']
