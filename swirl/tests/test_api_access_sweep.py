"""
Who can reach what: every API route, as an anonymous caller, as a signed-in
user with no permissions (what sign-in creates), and as a signed-in user who
holds every permission on SWIRL's models but is neither staff nor superuser.

The sweep walks the URL configuration, sends each route every HTTP method
through the real middleware and view, and records the status code. Objects
that detail routes need are created up front and belong to a third user, so
an ordinary user reading or changing them is visible in the table.

Nothing leaves the process: outbound sockets are refused and background tasks
are not queued. A route that tried either is marked in the table.
"""

import json
import logging
import os
import re
import socket

import pytest
from django.contrib.auth.models import User
from django.db import transaction
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIClient

PREFIX = '/swirl/'
METHODS = ('get', 'post', 'put', 'patch', 'delete')
PASSWORD = 'not-a-real-password'


def _walk(patterns, prefix=''):
    for entry in patterns:
        if isinstance(entry, URLResolver):
            yield from _walk(entry.url_patterns, prefix + str(entry.pattern))
        elif isinstance(entry, URLPattern):
            yield prefix + str(entry.pattern), entry


def api_routes():
    """(route, view name) for every route under PREFIX, format-suffix variants left out."""
    seen = {}
    for route, entry in _walk(get_resolver().url_patterns):
        route = '/' + route.replace('/^', '/').replace('$', '').replace('\\Z', '')
        if not route.startswith(PREFIX) or 'format' in route:
            continue
        callback = entry.callback
        view = getattr(callback, 'cls', None) or getattr(callback, 'view_class', None)
        name = view.__name__ if view else getattr(callback, '__name__', repr(callback))
        seen.setdefault(route, name)
    return sorted(seen.items())


PLACEHOLDER_UUID = '00000000-0000-4000-8000-000000000001'


def concrete(route, ids):
    """Fill a route's parameters so the URL resolves: a created object's id for a
    primary key, and a value of the right type for everything else."""
    resource = route.split('/')[2]

    def fill(match):
        text = match.group(0)
        if 'pk' in text:
            return str(ids.get(resource, 1))
        if text.startswith('<int:'):
            return '1'
        if text.startswith('<uuid:'):
            return PLACEHOLDER_UUID
        if text.startswith('<uidb64'):
            return 'MQ'
        return 'x'
    url = re.sub(r'\(\?P<[^>]+>[^)]*\)', fill, route)
    return re.sub(r'<[^>]+>', fill, url)


def _with_all_swirl_permissions(user):
    from django.contrib.auth.models import Permission
    user.user_permissions.set(Permission.objects.filter(content_type__app_label='swirl'))
    return user


@pytest.fixture
def owner(db):
    """Owns the objects the detail routes point at. A control: the owner must be able to read them."""
    return _with_all_swirl_permissions(User.objects.create_user('owner', 'owner@example.com', PASSWORD))


@pytest.fixture
def regular(db):
    return User.objects.create_user('regular', 'regular@example.com', PASSWORD)


@pytest.fixture
def permitted(db):
    """Not staff, not a superuser, but holding every permission on SWIRL's own models."""
    return _with_all_swirl_permissions(
        User.objects.create_user('permitted', 'permitted@example.com', PASSWORD))


@pytest.fixture
def owned_ids(owner):
    """One object of each kind, owned by a user who is neither caller."""
    from swirl.models import AIProvider, QueryTransform, Result, Search, SearchProvider
    provider = SearchProvider.objects.create(owner=owner, name='Owned provider', shared=False)
    search = Search.objects.create(owner=owner, query_string='owned search')
    result = Result.objects.create(owner=owner, search_id=search, provider_id=provider.id,
                                   searchprovider=provider.name, json_results=[])
    transform = QueryTransform.objects.create(owner=owner, name='owned', shared=False,
                                              qrx_type='rewrite', config_content='a; b')
    ai_provider = AIProvider.objects.create(owner=owner, name='Owned AI provider', shared=False)
    return {
        'searchproviders': provider.id, 'search': search.id, 'results': result.id,
        'querytransforms': transform.id, 'aiproviders': ai_provider.id,
        'sapi': None,
        'users': owner.id,
    }


@pytest.fixture
def side_effects(monkeypatch):
    """Refuse outbound sockets and background tasks; remember that they were tried.

    A route that does not handle the refusal answers 500, and Django logs that
    with a traceback through this file. The sweep expects it and records the
    status in its table, so error logs are switched off while it runs: printed,
    each traceback becomes a red annotation on the CI job although no test
    failed. (A level set on the django.request logger does not hold: logging is
    configured again during the first request.)"""
    previous = logging.root.manager.disable
    logging.disable(logging.ERROR)
    tried = []

    def refuse_connect(self, address, *args, **kwargs):
        tried.append('network')
        raise OSError('outbound connections are refused during the access sweep')

    def refuse_task(self, *args, **kwargs):
        tried.append('task')
        raise RuntimeError('background tasks are not queued during the access sweep')

    monkeypatch.setattr(socket.socket, 'connect', refuse_connect)
    from celery.app.task import Task
    monkeypatch.setattr(Task, 'apply_async', refuse_task)
    yield tried
    logging.disable(previous)


DENIED = (401, 403)


def signed_in(user):
    """Two clients for one user: Galaxy's way (session plus the API token in the
    header) and a browser's way (session only). Some routes accept only one of
    them, and a caller can choose, so the sweep records the more permissive answer."""
    from rest_framework.authtoken.models import Token
    with_token = APIClient(raise_request_exception=False)
    with_token.force_login(user)
    token, _ = Token.objects.get_or_create(user=user)
    with_token.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
    session_only = APIClient(raise_request_exception=False)
    session_only.force_login(user)
    return [with_token, session_only]


def sweep(users, ids, tried):
    callers = {'anonymous': [APIClient(raise_request_exception=False)]}
    callers.update({name: signed_in(user) for name, user in users.items()})
    sapi_ids = {'search': ids['search'], 'results': ids['results'],
                'searchproviders': ids['searchproviders'], 'ai_providers': ids['aiproviders']}
    rows = []
    for route, view in api_routes():
        lookup = dict(ids)
        if route.startswith(PREFIX + 'sapi/'):
            lookup['sapi'] = sapi_ids.get(route.split('/')[3], 1)
        url = concrete(route, lookup)
        row = {'route': route, 'view': view, 'url': url}
        for who, clients in callers.items():
            for method in METHODS:
                cell = None
                for client in clients:
                    del tried[:]
                    with transaction.atomic():
                        response = getattr(client, method)(url, data={}, format='json')
                        transaction.set_rollback(True)
                    cell = str(response.status_code) + ('*' if tried else '')
                    if response.status_code not in DENIED:
                        break
                row[f'{who}:{method}'] = cell
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Pinned expectations. The sweep above only records; the two tests
# below hold the line.
#
# ANSWERS_WITHOUT_SIGN_IN: every route and method that gives a caller with no
# credentials anything other than a refusal (401, 403), "not offered" (404,
# 405) or a redirect to sign-in (302). These are the sign-in, sign-out and
# password-reset pages, the identity-provider callbacks, branding, the API
# docs page and the health probes. A route that is not listed here must not
# answer such a caller. When this test fails on a new route, decide whether
# the route is meant to be public: if so add it here in the same pull request,
# with the reviewer's eyes on it; if not, give the view a permission check.
#
# REFUSES_A_USER_WITHOUT_PERMISSIONS: routes that refuse a signed-in user who
# holds no permissions on every method they offer (a 404 for an object that
# is not there counts as refused). This is the administrator
# surface as seen from an ordinary account. A route leaves this list only on
# purpose.
# ---------------------------------------------------------------------------

CLOSED_TO_ANONYMOUS = (401, 403, 404, 405, 302)

ANSWERS_WITHOUT_SIGN_IN = {   '/swirl/api-auth/login/': ['get', 'post', 'put'],
    '/swirl/api-auth/logout/': ['post'],
    '/swirl/api/docs/': ['get'],
    '/swirl/api/schema/': ['get'],
    '/swirl/callback/microsoft-callback': ['get', 'post', 'put', 'patch', 'delete'],
    '/swirl/error.html': ['get', 'post', 'put', 'patch', 'delete'],
    '/swirl/login/': ['post'],
    '/swirl/microsoft-callback': ['get', 'post', 'put', 'patch', 'delete'],
    '/swirl/microsoft/update_token': ['post'],
    '/swirl/password_reset/': ['get'],
    '/swirl/sapi/health/backstage/': ['get']}

REFUSES_A_USER_WITHOUT_PERMISSIONS = [   '/swirl/aiproviders/',
    '/swirl/aiproviders/(?P<pk>[^/.]+)/',
    '/swirl/groups/',
    '/swirl/groups/(?P<pk>[^/.]+)/',
    '/swirl/index/',
    '/swirl/index/<str:type_name>/',
    '/swirl/index/<str:type_name>/<str:generation>/abort/',
    '/swirl/index/<str:type_name>/<str:generation>/docs/',
    '/swirl/index/<str:type_name>/<str:generation>/finalize/',
    '/swirl/index/<str:type_name>/begin/',
    '/swirl/index/config/',
    '/swirl/oidc_authenticate/',
    '/swirl/querytransforms/',
    '/swirl/querytransforms/(?P<pk>[^/.]+)/',
    '/swirl/querytransforms/create',
    '/swirl/querytransforms/delete/<int:pk>/',
    '/swirl/querytransforms/list',
    '/swirl/querytransforms/retrieve/<int:pk>/',
    '/swirl/querytransforms/update/<int:pk>/',
    '/swirl/results/(?P<pk>[^/.]+)/',
    '/swirl/sapi/ai_providers/',
    '/swirl/sapi/ai_providers/(?P<pk>[^/.]+)/',
    '/swirl/sapi/authenticators/(?P<pk>[^/.]+)/',
    '/swirl/sapi/results/(?P<pk>[^/.]+)/',
    '/swirl/sapi/search/',
    '/swirl/sapi/search/(?P<pk>[^/.]+)/',
    '/swirl/sapi/searchproviders/',
    '/swirl/sapi/searchproviders/(?P<pk>[^/.]+)/',
    '/swirl/sapi/searchproviders/(?P<pk>[^/.]+)/test/',
    '/swirl/search/',
    '/swirl/search/(?P<pk>[^/.]+)/',
    '/swirl/search/search',
    '/swirl/searchproviders/',
    '/swirl/searchproviders/(?P<pk>[^/.]+)/',
    '/swirl/searchproviders/(?P<pk>[^/.]+)/test/',
    '/swirl/users/',
    '/swirl/users/(?P<pk>[^/.]+)/']


def _code(cell):
    return int(cell.rstrip('*'))


@pytest.mark.django_db
def test_only_the_listed_routes_answer_without_sign_in(owner, owned_ids, side_effects):
    rows = sweep({}, owned_ids, side_effects)
    found = {}
    for row in rows:
        methods = [m for m in METHODS if _code(row[f'anonymous:{m}']) not in CLOSED_TO_ANONYMOUS]
        if methods:
            found[row['route']] = methods
    opened = {route: [f"{m}={_row(rows, route)[f'anonymous:{m}']}" for m in methods
                      if m not in ANSWERS_WITHOUT_SIGN_IN.get(route, [])]
              for route, methods in found.items()}
    opened = {route: cells for route, cells in opened.items() if cells}
    assert not opened, (
        'These routes answer a caller with no credentials and are not in '
        f'ANSWERS_WITHOUT_SIGN_IN: {opened}')
    stale = {route: [m for m in methods if m not in found.get(route, [])]
             for route, methods in ANSWERS_WITHOUT_SIGN_IN.items()}
    stale = {route: methods for route, methods in stale.items() if methods}
    assert not stale, (
        'These entries of ANSWERS_WITHOUT_SIGN_IN no longer answer without sign-in '
        f'(or the route is gone); remove them from the list: {stale}')


@pytest.mark.django_db
def test_a_user_without_permissions_is_still_refused(regular, owner, owned_ids, side_effects):
    rows = sweep({'regular': regular}, owned_ids, side_effects)
    by_route = {row['route']: row for row in rows}
    gone = [route for route in REFUSES_A_USER_WITHOUT_PERMISSIONS if route not in by_route]
    assert not gone, f'Routes in REFUSES_A_USER_WITHOUT_PERMISSIONS that no longer exist: {gone}'
    allowed = {}
    for route in REFUSES_A_USER_WITHOUT_PERMISSIONS:
        cells = {m: by_route[route][f'regular:{m}'] for m in METHODS
                 if _code(by_route[route][f'regular:{m}']) not in (401, 403, 404, 405)}
        if cells:
            allowed[route] = cells
    assert not allowed, (
        'These routes used to refuse a signed-in user with no permissions and now '
        f'answer one: {allowed}')


def _row(rows, route):
    return next(row for row in rows if row['route'] == route)


@pytest.mark.django_db
@pytest.mark.skipif(not os.environ.get('ACCESS_SWEEP_OUT'),
                    reason='records the full table; set ACCESS_SWEEP_OUT=<file>.json to run it')
def test_sweep_records_every_route(regular, permitted, owner, owned_ids, side_effects):
    rows = sweep({'regular': regular, 'permitted': permitted, 'owner': owner},
                 owned_ids, side_effects)
    assert rows, 'no API routes found'
    out = os.environ.get('ACCESS_SWEEP_OUT')
    if out:
        with open(out, 'w') as handle:
            json.dump(rows, handle, indent=1)
