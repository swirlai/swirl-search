"""
A token that is no longer valid is answered 401, so the client can tell
"sign in again" from "you may not do this".

Galaxy signs the user out and shows the sign-in page when the API answers
401, and leaves the session alone on 403. A token that was no longer on
file was answered 403, which left the user on a page where every request
failed. A token whose account has been deactivated is treated the same way.
"""
import pytest
from django.contrib.auth.models import User
from django.test import Client
from rest_framework.authtoken.models import Token

ROUTE = '/api/swirl/sapi/searchproviders/'


@pytest.fixture
def account(db):
    user = User.objects.create_user('t401_user', password='not-a-real-password')
    return user, Token.objects.create(user=user)


def get(header):
    return Client(HTTP_AUTHORIZATION=header).get(ROUTE)


def test_a_token_that_is_not_on_file_is_answered_401(db):
    response = get('Token 0123456789abcdef0123456789abcdef01234567')
    assert response.status_code == 401
    assert response['WWW-Authenticate'] == 'Token'


def test_a_token_removed_at_sign_out_is_answered_401(account):
    user, token = account
    key = token.key
    assert get(f'Token {key}').status_code != 401

    Token.objects.filter(user=user).delete()

    assert get(f'Token {key}').status_code == 401


def test_a_deactivated_accounts_token_is_answered_401(account):
    user, token = account
    user.is_active = False
    user.save()
    assert get(f'Token {token.key}').status_code == 401


@pytest.mark.parametrize('header', ['Token', 'Token ', 'Bearer'])
def test_a_malformed_header_is_still_answered_403(db, header):
    assert get(header).status_code == 403


def test_no_credential_is_still_answered_403(db):
    assert Client().get(ROUTE).status_code == 403


def test_a_valid_token_is_accepted_as_before(account):
    # This account holds no permissions, so the view itself may refuse it;
    # what matters here is that the token check let it through.
    _, token = account
    assert get(f'Token {token.key}').status_code != 401
