"""
Results are written by a search. POST to the results route is not offered;
it used to end in a server error.
"""
import pytest
from django.contrib.auth.models import Permission, User
from rest_framework.test import APIClient

from swirl.models import Result, Search, SearchProvider


@pytest.fixture
def owner(db):
    user = User.objects.create_user('results_owner', 'owner@example.com', 'not-a-real-password')
    user.user_permissions.set(Permission.objects.filter(content_type__app_label='swirl'))
    return user


@pytest.fixture
def body(owner):
    provider = SearchProvider.objects.create(owner=owner, name='Results provider')
    search = Search.objects.create(owner=owner, query_string='q')
    return {'search_id': search.id, 'provider_id': provider.id, 'searchprovider': provider.name,
            'json_results': []}


def test_post_without_sign_in_is_refused_and_writes_nothing(body):
    response = APIClient(raise_request_exception=False).post('/swirl/results/', body, format='json')

    assert response.status_code in (401, 403, 405)
    assert Result.objects.count() == 0


def test_post_by_a_signed_in_user_is_not_offered(owner, body):
    client = APIClient(raise_request_exception=False)
    client.force_login(owner)

    response = client.post('/swirl/results/', body, format='json')

    assert response.status_code == 405
    assert Result.objects.count() == 0


def test_listing_results_still_works(owner):
    client = APIClient(raise_request_exception=False)
    client.force_login(owner)

    assert client.get('/swirl/results/').status_code == 200
