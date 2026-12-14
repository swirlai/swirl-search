"""
With no AI provider set up at all, the AI Summary card said
"Timeout: No response from Generative AI within 90s." a tenth of a second
after the click. Nothing had been sent and nothing had timed out; the reader
of a fresh install was sent looking for a slow model instead of a missing
key. It now says what is missing. A provider that exists and fails or times
out keeps the documented timeout wording.
"""
import pytest

from swirl.views_helpers.search_rag import SearchRag


class _Get:
    def __init__(self, data):
        self._data = data

    def dict(self):
        return dict(self._data)


class _Request:
    def __init__(self, data):
        self.GET = _Get(data)


def _search_rag(monkeypatch, no_ai_provider, timeout="90"):
    from swirl.models import Result

    def _none(*args, **kwargs):
        raise Result.DoesNotExist
    monkeypatch.setattr(Result.objects, "get", _none)

    class Proc:
        def __init__(self, **kwargs):
            self.no_ai_provider = no_ai_provider

        def validate(self):
            return True

        def process(self, should_return=False):
            return 0

    monkeypatch.setattr("swirl.views_helpers.search_rag.RAGPostResultProcessor", Proc)
    data = {"search_id": "7"}
    if timeout is not None:
        data["rag_timeout"] = timeout
    return SearchRag(_Request(data))


@pytest.mark.parametrize("timeout", ["90", None])
def test_no_provider_says_so_and_not_timeout(monkeypatch, timeout):
    body, extra = _search_rag(monkeypatch, no_ai_provider=True, timeout=timeout).get_rag_result()
    assert "no AI provider is set up" in body
    assert "Timeout" not in body
    assert "credentials" not in body
    assert extra == {}


def test_provider_that_fails_keeps_the_timeout_wording(monkeypatch):
    body, _ = _search_rag(monkeypatch, no_ai_provider=False).get_rag_result()
    assert body == "Timeout: No response from Generative AI within 90s."


def test_processor_marks_only_the_no_provider_case(monkeypatch):
    """process() gives up with the mark set when neither an AIProvider nor a
    key for the fallback client exists; a processor that never got there has
    it unset."""
    from swirl.processors import rag as R

    proc = R.RAGPostResultProcessor.__new__(R.RAGPostResultProcessor)
    proc.no_ai_provider = False
    proc.search = type("S", (), {"owner": None})()

    class _Factory:
        def alloc_ai_provider(self, *args, **kwargs):
            return None

    def _no_key(*args, **kwargs):
        raise ValueError("API key is required to initialize OpenAIClient")

    monkeypatch.setattr(R, "AIProviderFactory", _Factory)
    monkeypatch.setattr(R, "OpenAIClient", _no_key)
    assert proc.process(should_return=True) == 0
    assert proc.no_ai_provider is True
