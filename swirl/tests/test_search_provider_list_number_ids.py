"""
A search may name its providers by id, as numbers or as text, by name, or by
tag, in any mix.

A list holding an id as a number used to fail as soon as another active
provider had tags: the list was compared with the tag through .lower(), which
a number does not have. Ids were also matched by the type of the first entry
only, so a list mixing numbers and text lost some.
"""
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client

from swirl.models import Search, SearchProvider
from swirl.search import get_query_selected_provider_list


@pytest.fixture
def owner(db):
    return User.objects.create_superuser(username='number_ids_owner', password='not-a-real-password')


@pytest.fixture
def providers(owner):
    SearchProvider.objects.all().update(active=False)

    def make(name, tags):
        return SearchProvider.objects.create(owner=owner, name=name, shared=True, active=True, tags=tags)
    return {'docs': make('Number Ids Docs', ['docs']), 'web': make('Number Ids Web', ['web']),
            'news': make('Number Ids News', [])}


def selected(owner, wanted):
    search = Search.objects.create(owner=owner, query_string='anything', searchprovider_list=wanted)
    return {p.name for p in get_query_selected_provider_list(search)}


def test_ids_as_numbers_select_their_providers(owner, providers):
    assert selected(owner, [providers['docs'].id]) == {'Number Ids Docs'}
    assert selected(owner, [providers['docs'].id, providers['news'].id]) == {'Number Ids Docs', 'Number Ids News'}


def test_ids_as_text_still_do(owner, providers):
    assert selected(owner, [str(providers['web'].id)]) == {'Number Ids Web'}


def test_a_mix_of_numbers_text_names_and_tags(owner, providers):
    wanted = [providers['docs'].id, str(providers['web'].id)]
    assert selected(owner, wanted) == {'Number Ids Docs', 'Number Ids Web'}
    assert selected(owner, ['WEB', providers['news'].id]) == {'Number Ids Web', 'Number Ids News'}
    assert selected(owner, ['number ids docs', providers['web'].id]) == {'Number Ids Docs', 'Number Ids Web'}


def test_an_id_that_matches_nothing_selects_nothing(owner, providers):
    assert selected(owner, [987654321]) == set()


def test_post_search_with_numeric_ids_is_created(owner, providers):
    client = Client()
    client.force_login(owner)
    with patch('swirl.views.run_search', return_value=True) as run:
        response = client.post('/swirl/search/', {'query_string': 'anything',
                                                  'searchprovider_list': [providers['docs'].id]},
                               content_type='application/json')
    assert response.status_code == 201
    run.assert_called_once()
