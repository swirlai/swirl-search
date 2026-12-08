"""
The authenticators page handles its form only for a signed-in user, and
answers a name that is not a configured authenticator with 400.
"""
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import User
from django.http import HttpResponse
from django.test import Client

URL = '/swirl/authenticators.html'


@pytest.fixture
def user(db):
    return User.objects.create_user('authn-page-user', 'p@example.com', 'x')


@pytest.fixture
def dispatch():
    instance = MagicMock()
    instance.update_token.return_value = True
    with patch.dict('swirl.views.SWIRL_AUTHENTICATORS_DISPATCH', {'Microsoft': lambda: instance}, clear=True):
        yield instance


@pytest.mark.django_db
@pytest.mark.parametrize('data', [{}, {'authenticator_name': 'nothing'}, {'authenticator_name': 'Microsoft'}])
def test_a_caller_who_is_not_signed_in_is_sent_to_sign_in(dispatch, data):
    response = Client().post(URL, data)
    assert response.status_code == 302
    assert '/api-auth/login' in response['Location']
    dispatch.update_token.assert_not_called()


@pytest.mark.parametrize('data', [{}, {'authenticator_name': ''}, {'authenticator_name': 'nothing'}])
def test_an_unknown_name_is_a_bad_request(user, dispatch, data):
    client = Client()
    client.force_login(user)
    assert client.post(URL, data).status_code == 400
    dispatch.update_token.assert_not_called()


def test_a_known_name_refreshes_the_token(user, dispatch):
    client = Client()
    client.force_login(user)
    with patch('swirl.views.return_authenticators', return_value=HttpResponse('ok')):
        assert client.post(URL, {'authenticator_name': 'Microsoft'}).status_code == 200
    dispatch.update_token.assert_called_once()


def test_the_form_is_covered_by_the_csrf_check(user, dispatch):
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)
    assert client.post(URL, {'authenticator_name': 'Microsoft'}).status_code == 403
    dispatch.update_token.assert_not_called()


def test_the_page_still_opens(user):
    client = Client()
    client.force_login(user)
    assert client.get(URL).status_code == 200
