"""
Choosing an AI provider writes the fallback list to the debug log. Each entry
of that list carries the fallback provider's API key, so the log line names
the models only.
"""
import logging
from unittest import mock

import pytest
from django.contrib.auth.models import User

from swirl.ai_provider import AIProviderFactory
from swirl.models import AIProvider

FIRST_KEY = 'first-provider-key-for-this-test'
SECOND_KEY = 'second-provider-key-for-this-test'


@pytest.fixture
def providers(db):
    owner = User.objects.create_superuser('fallback_log_owner', password='not-a-real-password')
    AIProvider.objects.all().update(active=False)

    def make(name, model, key, defaults):
        return AIProvider.objects.create(
            owner=owner, name=name, shared=True, active=True, api_key=key, model=model,
            config={'family': 'openai'}, tags=['chat'], defaults=defaults)
    return make('OpenAI one', 'model-one', FIRST_KEY, ['chat']), make('OpenAI two', 'model-two', SECOND_KEY, [])


def test_the_fallback_log_line_names_models_and_no_key(providers, caplog):
    with caplog.at_level(logging.DEBUG, logger='swirl.ai_provider'), \
            mock.patch('swirl.ai_provider.LLMWrapper'):
        wrapped = AIProviderFactory().alloc_ai_provider('chat', options={'unit_test': True})

    assert wrapped is not None
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith('Fallback list'))
    assert 'model-two' in line
    assert FIRST_KEY not in caplog.text and SECOND_KEY not in caplog.text


def test_the_fallback_provider_still_gets_its_key(providers):
    factory = AIProviderFactory()
    with mock.patch('swirl.ai_provider.LLMWrapper'):
        factory.alloc_ai_provider('chat', options={'unit_test': True})

    assert [fb['api_key'] for fb in factory.fallback_list] == [SECOND_KEY]
