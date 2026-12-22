'''
The "Web - SearchApi (Google)" SearchProvider, run from its
SearchProviders/untested/searchapi.json file through the production RequestsGet
connector and the mapping result processor, with only the HTTP call replaced.

Request and response shape from the SearchApi Google Search API:
  https://www.searchapi.io/docs/google
    (GET /api/v1/search?engine=google&q=..., Authorization: Bearer <key>;
    organic_results[] with title, link, snippet, domain, source,
    displayed_link and, when Google shows one, date; a search with nothing
    found is a 200 without organic_results)
'''

import copy
import json
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest

pytestmark = pytest.mark.django_db

ROW = 'Web - SearchApi (Google)'
UNTESTED = os.path.join(os.path.dirname(__file__), '..', '..', 'SearchProviders', 'untested', 'searchapi.json')
KEY = 'test-searchapi-key'


def load_row():
    with open(UNTESTED) as f:
        return copy.deepcopy(json.load(f))


def searchapi_page(n=10):
    return {
        "search_metadata": {"id": "search_test", "status": "Success"},
        "search_parameters": {"engine": "google", "q": "federated search"},
        "search_information": {"query_displayed": "federated search"},
        "organic_results": [
            {"position": i + 1,
             "title": f"Federated search {i}",
             "link": f"https://example{i}.com/federated-search",
             "source": f"Example {i}",
             "domain": f"example{i}.com",
             "displayed_link": f"https://example{i}.com › federated-search",
             "snippet": f"Federated search retrieves from many sources, item {i}.",
             "date": "Sep 24, 2026"}
            for i in range(n)],
    }


def fake_response(payload, status=200):
    resp = MagicMock()
    resp.status_code = status
    resp.reason = 'OK' if status == 200 else 'Unauthorized'
    resp.headers = {"Content-Type": "application/json; charset=utf-8"}
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    return resp


def build_connector(row, query):
    from swirl.connectors.requestsget import RequestsGet
    from swirl.connectors.utils import get_mappings_dict
    c = RequestsGet.__new__(RequestsGet)
    provider = dict(row)
    provider.update(
        id=1, owner=None, authenticator=None,
        config=row.get('config') or {},
        credentials=row['credentials'].replace('<your-SearchApi-API-key>', KEY),
    )
    c.provider = SimpleNamespace(**provider)
    c.provider_id = 1
    c.search_id = 1
    c.search = SimpleNamespace(owner=None, sort="relevancy")
    c.update = False
    c.status = "FEDERATING"
    c.query_mappings = get_mappings_dict(row['query_mappings'])
    c.response_mappings = get_mappings_dict(row['response_mappings'])
    c.result_mappings = {}
    c.query_string_to_provider = query
    c.query_outbound_to_provider = None
    c.cancel_token = None
    c.authenticator = None
    c.request_id = ""
    c.messages = []
    c.retrieved = 0
    c.found = 0
    c.response = None
    c._is_single_provider = False
    c._single_provider_results_requested = None
    c._resume_cursor = None
    c._next_cursor = None
    c._exhausted = False
    c._fetch_generation = 0
    c._is_fetch_more = False
    c._make_retrying_session = MagicMock(return_value=MagicMock())
    c.construct_query()
    return c


def run(connector, payloads, status=200):
    '''Run execute_search with the HTTP call answering each page from
    *payloads* in order. Returns the captured requests.'''
    sent = []

    def _send(url, params=None, query=None, **kwargs):
        sent.append({'method': 'GET', 'url': url, 'headers': dict(kwargs.get('headers') or {})})
        return fake_response(payloads[len(sent) - 1], status)

    connector.send_request = _send
    with patch("swirl.connectors.requests.time.sleep"):
        connector.execute_search(session=None)
    return sent


def mapped(connector, query):
    from swirl.processors.mapping import MappingResultProcessor
    mp = MappingResultProcessor(connector.response or [], connector.provider, query)
    mp.process()
    return mp.processed_results


def _param(url, name):
    return parse_qs(urlparse(url).query).get(name, [None])[0]


def test_row_ships_inactive_with_a_key_placeholder():
    row = load_row()
    assert row['name'] == ROW
    assert row['active'] is False
    assert row['default'] is False
    assert row['connector'] == 'RequestsGet'
    assert row['credentials'] == 'bearer=<your-SearchApi-API-key>'
    assert urlparse(row['url']).netloc == 'www.searchapi.io'


def test_request_carries_the_engine_the_query_and_the_bearer_key():
    c = build_connector(load_row(), 'federated search -elasticsearch')
    sent = run(c, [searchapi_page()])
    assert len(sent) == 1
    url = sent[0]['url']
    assert url.startswith('https://www.searchapi.io/api/v1/search?')
    assert _param(url, 'engine') == 'google'
    assert _param(url, 'q') == 'federated search -elasticsearch'
    # Google ignores num; the page is always up to 10 results
    assert _param(url, 'num') is None
    assert sent[0]['headers']['Authorization'] == f'Bearer {KEY}'
    # the key goes in the header only, never in the URL
    assert KEY not in url


def test_results_are_mapped_to_title_body_and_url():
    c = build_connector(load_row(), 'federated search')
    run(c, [searchapi_page()])
    assert c.found == 10
    assert c.retrieved == 10
    results = mapped(c, 'federated search')
    assert len(results) == 10
    first = results[0]
    assert first['title'] == 'Federated search 0'
    assert 'retrieves from many sources' in first['body']
    assert first['url'] == 'https://example0.com/federated-search'
    assert first['searchprovider'] == ROW


def test_host_and_google_date_stay_in_the_payload():
    '''Google often links through an opaque google.com/goto?url= redirect, so
    the real host is kept from the domain field; dates like "7 years ago"
    are kept as Google shows them.'''
    page = searchapi_page(2)
    page['organic_results'][1]['link'] = 'https://www.google.com/goto?url=CAESabc'
    page['organic_results'][1]['date'] = '7 years ago'
    c = build_connector(load_row(), 'federated search')
    run(c, [page])
    results = mapped(c, 'federated search')
    assert results[1]['url'] == 'https://www.google.com/goto?url=CAESabc'
    assert results[1]['payload']['domain'] == 'example1.com'
    assert results[1]['payload']['date'] == '7 years ago'
    assert results[0]['payload']['source'] == 'Example 0'


def test_rejected_key_is_an_error():
    c = build_connector(load_row(), 'federated search')
    c.error = MagicMock()
    run(c, [{"error": "Invalid API key."}], status=401)
    c.error.assert_called_once()
    assert '401' in c.error.call_args[0][0]
    assert c.response is None


def test_nothing_found_is_zero_results_not_an_empty_result():
    '''SearchApi answers a search with nothing found with a 200 that has no
    organic_results, with or without an error message.'''
    for payload in (
        {"search_metadata": {"status": "Success"},
         "search_information": {"query_displayed": "xk9q7v3zt1w8r4y6n2p5x"}},
        {"search_metadata": {"status": "Success"},
         "error": "Google didn't return any results."},
    ):
        c = build_connector(load_row(), 'xk9q7v3zt1w8r4y6n2p5x')
        c.error = MagicMock()
        run(c, [payload])
        assert c.found == 0
        assert c.retrieved == 0
        assert c.status == 'READY'
        assert c.response is None
        c.error.assert_not_called()
