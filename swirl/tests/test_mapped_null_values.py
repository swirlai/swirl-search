"""
A field that a source returns as null is treated by the result mapper the way
a field the source left out is treated: it is skipped. It used to be turned
into the text "None", which then showed up in titles, bodies and authors.

Run with: pytest swirl/tests/test_mapped_null_values.py -v
"""

import pytest

from swirl.models import SearchProvider
from swirl.processors.mapping import MappingResultProcessor


def mapped(result, mappings):
    provider = SearchProvider(
        name="Null test", connector="RequestsGet", result_mappings=mappings,
        results_per_query=10, tags=[])
    processor = MappingResultProcessor([result], provider, "query", request_id="test")
    assert processor.process() == 1
    return processor.processed_results[0]


@pytest.mark.django_db
def test_a_null_field_is_not_mapped_to_the_text_none():
    out = mapped(
        {"name": "A title", "summary": None, "writer": None, "link": "https://example.com/a"},
        "title=name,body=summary,author=writer,url=link")
    assert out["title"] == "A title"
    assert out["url"] == "https://example.com/a"
    assert out["body"] == ""
    assert out["author"] == ""
    assert "None" not in (out["title"], out["body"], out["author"])


@pytest.mark.django_db
def test_a_null_field_maps_the_same_as_a_missing_field():
    mappings = "title=name,body=summary,author=writer"
    with_null = mapped({"name": "A title", "summary": None, "writer": None}, mappings)
    without = mapped({"name": "A title"}, mappings)
    for key in ("title", "body", "author", "payload"):
        assert with_null[key] == without[key]


@pytest.mark.django_db
def test_a_null_falls_through_to_the_next_field_in_a_list():
    out = mapped(
        {"headline": None, "name": "The fallback title"},
        "title=headline|name")
    assert out["title"] == "The fallback title"


@pytest.mark.django_db
def test_nulls_are_dropped_from_a_list_of_values():
    out = mapped(
        {"name": "A title", "people": [{"n": "Ada"}, {"n": None}, {"n": "Grace"}]},
        "title=name,author=people[*].n")
    assert "None" not in str(out["author"])
    assert "Ada" in str(out["author"]) and "Grace" in str(out["author"])


@pytest.mark.django_db
def test_real_values_are_mapped_as_before():
    out = mapped(
        {"name": "A title", "summary": "Some text", "writer": "Ada", "count": 0, "flag": False},
        "title=name,body=summary,author=writer,count,flag")
    assert out["title"] == "A title"
    assert out["body"] == "Some text"
    assert out["author"] == "Ada"


@pytest.mark.django_db
def test_an_unmapped_null_field_is_left_out_of_the_payload():
    out = mapped({"name": "A title", "extra": None, "kept": "yes"}, "title=name")
    assert "extra" not in out["payload"]
    assert out["payload"]["kept"] == "yes"


@pytest.mark.django_db
def test_a_null_in_a_field_named_like_a_swirl_field_leaves_it_blank():
    out = mapped({"title": None, "body": None, "name": "A title"}, "")
    assert out["title"] == ""
    assert out["body"] == ""
