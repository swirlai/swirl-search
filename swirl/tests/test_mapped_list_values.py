"""
A field that a source returns as a JSON list or object reaches the result
mapper as that list or object, not as its Python text ("['a', 'b']"). A list
mapped to a text field is joined, a list mapped to a hit-highlight field stays
a list, and a list or object put in the payload is stored as it is. Strings,
numbers and booleans are mapped as before.

Run with: pytest swirl/tests/test_mapped_list_values.py -v
"""

import pytest

from swirl.models import SearchProvider
from swirl.processors.mapping import MappingResultProcessor
from swirl.processors.result_map_converter import ResultMapConverter


def mapped_all(result, mappings):
    provider = SearchProvider(
        name="List test", connector="RequestsGet", result_mappings=mappings,
        results_per_query=10, tags=[])
    processor = MappingResultProcessor([result], provider, "query", request_id="test")
    processor.process()
    return processor.processed_results


def mapped(result, mappings):
    results = mapped_all(result, mappings)
    assert len(results) >= 1
    return results[0]


def converted(key, value):
    converter = ResultMapConverter(key)
    converter.get_key()
    return converter.get_value(value)


def test_the_converter_returns_a_list_or_dict_unchanged():
    assert converted('$.a', ['x', 'y']) == ['x', 'y']
    assert converted('$.a', {'k': 1}) == {'k': 1}
    assert converted('$.a', []) == []


def test_the_converter_still_returns_other_values_as_strings():
    assert converted('$.a', 'ok') == 'ok'
    assert converted('$.a', 0) == '0'
    assert converted('$.a', 1.5) == '1.5'
    assert converted('$.a', True) == 'True'


def test_a_directive_still_converts_the_text_of_a_list():
    assert converted('$.sw_urlencode(a)', ['x', 'y']) == "%5B%27x%27%2C%20%27y%27%5D"
    with pytest.raises(ValueError):
        converted('$.sw_btcconvert(a)', ['100'])


@pytest.mark.django_db
def test_a_list_mapped_to_a_text_field_is_joined_not_printed_as_a_list():
    # Internet Archive returns "creator" as a list when an item has several creators
    out = mapped(
        {"title": "A talk", "creator": ["Ada Lovelace", "Grace Hopper"], "identifier": "x"},
        "title=title,author=creator,url='https://archive.org/details/{identifier}'")
    assert out["author"] == "Ada Lovelace Grace Hopper"
    assert out["title"] == "A talk"


@pytest.mark.django_db
def test_a_list_of_numbers_mapped_to_a_text_field_is_joined():
    out = mapped({"name": "A title", "codes": [7, 8]}, "title=name,body=codes")
    assert out["body"] == "7 8"


@pytest.mark.django_db
def test_a_list_in_the_payload_stays_a_list():
    # Jira returns fields.labels as a list of strings
    out = mapped(
        {"fields": {"summary": "S", "labels": ["bug", "ui"], "meta": {"k": "v"}}},
        "title=fields.summary,fields.labels,fields.meta,NO_PAYLOAD")
    assert out["payload"]["fields.labels"] == ["bug", "ui"]
    assert out["payload"]["fields.meta"] == {"k": "v"}


@pytest.mark.django_db
def test_a_highlight_list_is_kept_and_its_terms_are_read():
    results = mapped_all(
        {"t": "Doc", "hl": ["a <em>Swirl</em> hit", "another <em>search</em>"]},
        "title=t,body_hit_highlights=hl")
    assert results[0]["body_hit_highlights"] == ["a <em>Swirl</em> hit", "another <em>search</em>"]
    assert len(results) == 2
    feedback = results[1]["result_processor_feedback"]["query"]["provider_query_terms"]
    assert feedback == ["search", "swirl"]


@pytest.mark.django_db
def test_a_highlight_list_with_non_text_items_does_not_stop_the_mapping():
    out = mapped({"t": "Doc", "hl": [{"x": 1}, "a <em>hit</em>"]}, "title=t,body_hit_highlights=hl")
    assert out["title"] == "Doc"
    assert out["body_hit_highlights"] == [{"x": 1}, "a <em>hit</em>"]


@pytest.mark.django_db
def test_an_empty_list_leaves_the_field_blank():
    out = mapped({"headline": [], "link": "https://example.com/a"}, "title=headline,url=link")
    # blank title falls back to the url, as it does for a missing title
    assert out["title"] == "https://example.com/a"


@pytest.mark.django_db
def test_an_empty_list_falls_through_to_the_next_field():
    out = mapped({"headline": [], "name": "The fallback title"}, "title=headline|name")
    assert out["title"] == "The fallback title"


@pytest.mark.django_db
def test_strings_numbers_and_several_matches_map_as_before():
    out = mapped(
        {"name": 42, "people": [{"n": "Ada"}, {"n": "Grace"}], "flag": True, "count": 3},
        "title=name,author=people[*].n,flag,count,NO_PAYLOAD")
    assert out["title"] == "42"
    assert out["author"] == "Ada Grace"
    assert out["payload"]["flag"] == "True"
    assert out["payload"]["count"] == "3"


@pytest.mark.django_db
def test_a_list_in_a_template_renders_as_before():
    out = mapped({"name": "A", "tags": ["x", "y"]}, "title=name,body='Tags: {tags}'")
    assert out["body"] == "Tags: ['x', 'y']"
