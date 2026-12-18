"""
The branding routes serve the logos and nothing else. Other methods, and
the detail route, used to end in a server error.
"""
import pytest
from rest_framework.test import APIClient

# Galaxy reads its branding from the second one before sign-in.
ROUTES = ('/swirl/branding/', '/api/swirl/sapi/branding/')


@pytest.fixture
def client():
    return APIClient(raise_request_exception=False)


@pytest.mark.django_db
@pytest.mark.parametrize('route', ROUTES)
def test_the_configuration_is_still_served(client, route):
    response = client.get(route, {'target': 'config'})

    assert response.status_code == 200
    assert response.json() == {}


@pytest.mark.django_db
@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('method', ['post', 'put', 'patch', 'delete'])
def test_other_methods_are_not_offered(client, route, method):
    response = getattr(client, method)(route, {}, format='json')

    assert response.status_code in (401, 403, 405)


@pytest.mark.django_db
@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('method', ['get', 'put', 'patch', 'delete'])
def test_there_is_no_detail_route(client, route, method):
    response = getattr(client, method)(route + '1/', {}, format='json')

    assert response.status_code in (401, 403, 404)
