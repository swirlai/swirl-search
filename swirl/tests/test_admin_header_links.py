"""
The links in the admin's header go where they say.

"Search UI" used to point at /swirl/, which sends a signed-in administrator
straight back to the admin, so the link appeared to do nothing.
"""
import re

import pytest
from django.contrib.auth.models import User
from django.test import Client


@pytest.fixture
def admin_page(db):
    admin = User.objects.create_superuser('header-links-admin', 'a@example.com', 'x')
    client = Client()
    client.force_login(admin)
    return client, client.get('/admin/').content.decode()


def link_for(page, text):
    match = re.search(r'<a href="([^"]+)"[^>]*>\s*' + re.escape(text), page)
    assert match, '{} link is missing from the admin header'.format(text)
    return match.group(1)


def test_search_ui_opens_the_search_page(admin_page):
    _client, page = admin_page

    assert link_for(page, 'Search UI') == '/galaxy/'


def test_search_ui_does_not_lead_back_to_the_admin(admin_page):
    client, page = admin_page
    response = client.get(link_for(page, 'Search UI'))

    assert not (response.status_code in (301, 302) and '/admin' in response.get('Location', ''))


def test_documentation_points_at_the_current_site(admin_page):
    _client, page = admin_page

    assert link_for(page, 'Documentation') == 'https://docs.swirlaiconnect.com/'
