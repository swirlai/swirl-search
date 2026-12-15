'''
The "Web - Wikipedia (wikipedia.org)" SearchProvider, run from its
SearchProviders/preloaded.json row through the production RequestsGet
connector and the mapping result processor, with only the HTTP call replaced.

Request and response shape from the MediaWiki Action API, list=search:
  https://www.mediawiki.org/wiki/API:Search
    (srsearch = the query, sroffset = 0-indexed result offset;
    query.searchinfo.totalhits, query.search[] with title, pageid, snippet,
    timestamp, wordcount)
Wikimedia asks API clients for a User-Agent that identifies them:
  https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy
'''

import copy
import json
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest

pytestmark = pytest.mark.django_db

ROW = 'Web - Wikipedia (wikipedia.org)'
PRELOADED = os.path.join(os.path.dirname(__file__), '..', '..', 'SearchProviders', 'preloaded.json')


def load_rows():
    with open(PRELOADED) as f:
        return json.load(f)


def load_row(name=ROW):
    for row in load_rows():
        if row['name'] == name:
            return copy.deepcopy(row)
    raise KeyError(name)


def wikipedia_page(start, n=10, total=865):
    return {
        "batchcomplete": "",
        "continue": {"sroffset": start + n, "continue": "-||"},
        "query": {
            "searchinfo": {"totalhits": total},
            "search": [
                {"ns": 0,
                 "title": f"Federated search {start + i}",
                 "pageid": 1000 + start + i,
                 "wordcount": 1500 + i,
                 "snippet": f'<span class="searchmatch">Federated</span> <span class="searchmatch">search</span> retrieves from many sources, item {start + i}.',
                 "timestamp": "2026-11-01T12:00:00Z"}
                for i in range(n)],
        },
    }


def fake_response(payload):
    resp = MagicMock()
    resp.status_code = 200
    resp.headers = {"Content-Type": "application/json"}
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    return resp


def build_connector(row, query, results_per_query=None):
    from swirl.connectors.requestsget import RequestsGet
    from swirl.connectors.utils import get_mappings_dict
    c = RequestsGet.__new__(RequestsGet)
    provider = dict(row)
    provider.update(
        id=1, owner=None, authenticator=None,
        config=row.get('config') or {},
        results_per_query=results_per_query or row.get('results_per_query', 10),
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


def run(connector, payloads):
    '''Run execute_search with the HTTP call answering each page from
    *payloads* in order. Returns the captured requests.'''
    sent = []

    def _send(url, params=None, query=None, **kwargs):
        sent.append({'method': 'GET', 'url': url, 'headers': dict(kwargs.get('headers') or {})})
        return fake_response(payloads[len(sent) - 1])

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


def test_row_ships_inactive_and_needs_no_key():
    row = load_row()
    assert row['active'] is False
    assert row['default'] is True
    assert row['connector'] == 'RequestsGet'
    assert row['credentials'] == ''
    assert urlparse(row['url']).netloc == 'en.wikipedia.org'


def test_row_identifies_itself_to_wikimedia():
    row = load_row()
    assert row['http_request_headers']['User-Agent'].startswith('Swirlbot/')
    assert row['page_fetch_config_json']['headers']['User-Agent'].startswith('Swirlbot/')


def test_no_shipped_provider_uses_google_custom_search():
    '''Google ends the Custom Search JSON API on 2027-01-01.'''
    offenders = [r['name'] for r in load_rows() if 'googleapis.com/customsearch' in r.get('url', '')]
    assert offenders == []


def test_request_carries_the_query_offset_and_user_agent():
    c = build_connector(load_row(), 'federated search', results_per_query=20)
    sent = run(c, [wikipedia_page(0), wikipedia_page(10)])
    assert [s['method'] for s in sent] == ['GET', 'GET']
    for s in sent:
        assert urlparse(s['url']).netloc == 'en.wikipedia.org'
        assert _param(s['url'], 'action') == 'query'
        assert _param(s['url'], 'list') == 'search'
        assert _param(s['url'], 'format') == 'json'
        assert _param(s['url'], 'srsearch') == 'federated search'
        assert s['headers'].get('User-Agent', '').startswith('Swirlbot/')
    # sroffset counts results from zero
    assert [_param(s['url'], 'sroffset') for s in sent] == ['0', '10']


def test_found_and_retrieved_come_from_the_response():
    c = build_connector(load_row(), 'federated search')
    run(c, [wikipedia_page(0)])
    assert c.found == 865
    assert c.retrieved == 10
    assert len(c.response) == 10


def test_results_are_mapped_to_title_body_link_and_date():
    c = build_connector(load_row(), 'federated search')
    run(c, [wikipedia_page(0)])
    results = mapped(c, 'federated search')
    assert len(results) == 10
    first = results[0]
    assert first['title'] == 'Federated search 0'
    assert 'retrieves from many sources' in first['body']
    assert first['url'] == 'https://en.wikipedia.org/?curid=1000'
    assert first['date_published'].startswith('2026-11-01')
    assert first['searchprovider'] == ROW


def test_nothing_found_is_zero_results_not_an_error():
    c = build_connector(load_row(), 'xk9q7v3zt1w8r4y6n2p5x')
    run(c, [{"batchcomplete": "", "query": {"searchinfo": {"totalhits": 0}, "search": []}}])
    assert c.found == 0
    assert c.retrieved == 0
    assert c.status != 'ERR'
