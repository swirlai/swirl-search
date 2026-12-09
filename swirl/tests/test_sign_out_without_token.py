"""
Sign-out answers 401 when the request carries no API token, or one that is
not known. It used to end in a server error.
"""
import pytest
from django.contrib.auth.models import User
from django.test import Client
from rest_framework.authtoken.models import Token

ROUTE = '/swirl/swirl-logout/'


@pytest.fixture
def user(db):
    return User.objects.create_user('sign_out_user', 'user@example.com', 'not-a-real-password')


@pytest.mark.django_db
@pytest.mark.parametrize('header', [None, '', 'Token', 'Token ', 'Token not-a-known-token', 'nonsense'])
def test_no_usable_token_is_answered_with_401(header):
    extra = {} if header is None else {'HTTP_AUTHORIZATION': header}

    response = Client(raise_request_exception=False).post(ROUTE, **extra)

    assert response.status_code == 401


def test_a_refused_sign_out_leaves_other_tokens_alone(user):
    Token.objects.create(user=user)

    Client(raise_request_exception=False).post(ROUTE, HTTP_AUTHORIZATION='Token not-a-known-token')

    assert Token.objects.filter(user=user).exists()


def test_a_signed_in_browser_session_without_a_token_is_answered_with_401(user):
    client = Client(raise_request_exception=False)
    client.force_login(user)

    assert client.post(ROUTE).status_code == 401


def test_sign_out_with_the_token_still_works(user):
    token = Token.objects.create(user=user)

    response = Client().post(ROUTE, HTTP_AUTHORIZATION=f'Token {token.key}')

    assert response.status_code == 200
    assert not Token.objects.filter(user=user).exists()
