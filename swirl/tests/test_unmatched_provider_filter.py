"""
A search whose providers filter matches no active SearchProvider is the
caller's mistake. The ?qs= endpoint answers 400 with a message naming the
filter, so an API client can correct it, and keeps 500 for a failed search
that was not caused by the filter.

No network: the no-match path stops before federation, and the other paths
mock run_search.
"""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from swirl.models import SearchProvider


@pytest.fixture
def admin(db):
    return User.objects.create_superuser(username='unmatched_filter_user', password='pw')


@pytest.fixture
def providers(db, admin):
    docs = SearchProvider.objects.create(
        owner=admin, name='Documentation - SWIRL (docs.swirlaiconnect.com)',
        shared=True, active=True, tags=['docs'],
    )
    retired = SearchProvider.objects.create(
        owner=admin, name='Old - Retired', shared=True, active=False,
    )
    return {'docs': docs, 'retired': retired}


def _get(user, params):
    client = APIClient()
    client.force_authenticate(user=user)
    return client.get('/swirl/search/', params)


@pytest.mark.django_db
class TestUnmatchedProviderFilter:

    def test_unknown_name_is_a_bad_request(self, admin, providers):
        resp = _get(admin, {'qs': 'information management', 'providers': 'No Such Provider'})
        assert resp.status_code == 400
        assert 'No Such Provider' in str(resp.data)

    def test_unknown_id_is_a_bad_request(self, admin, providers):
        resp = _get(admin, {'qs': 'information management', 'providers': '999999'})
        assert resp.status_code == 400

    def test_inactive_provider_is_a_bad_request(self, admin, providers):
        resp = _get(admin, {'qs': 'information management', 'providers': 'Old - Retired'})
        assert resp.status_code == 400

    def test_matching_name_reaches_the_search(self, admin, providers):
        with patch('swirl.views.run_search') as run:
            run.return_value = True
            resp = _get(admin, {
                'qs': 'information management',
                'providers': 'Documentation - SWIRL (docs.swirlaiconnect.com)'})
        assert run.called
        assert resp.status_code < 400

    def test_failed_search_without_a_filter_stays_a_server_error(self, admin, providers):
        with patch('swirl.views.run_search') as run:
            run.return_value = False
            resp = _get(admin, {'qs': 'information management'})
        assert resp.status_code == 500

    def test_failed_search_for_another_reason_stays_a_server_error(self, admin, providers):
        # The filter matched; the search failed later for a different reason.
        with patch('swirl.views.run_search') as run:
            run.return_value = False
            resp = _get(admin, {
                'qs': 'information management',
                'providers': 'Documentation - SWIRL (docs.swirlaiconnect.com)'})
        assert resp.status_code == 500
