"""Context web search with query-relevant Highlights."""

import json
from datetime import datetime
from http import HTTPStatus
from urllib.parse import urlparse

import requests

from swirl.connectors.requests import Requests, request_timeout


class ContextDev(Requests):
    type = 'ContextDev'

    def get_method(self):
        return 'post'

    def validate_query(self, session=None):
        if not self.provider.credentials.startswith('bearer=') or not self.get_creds(True)[4]:
            self.error('Context requires credentials in the form bearer=<API-key>')
            return False
        if self.status == 'ERR_INVALID_CREDENTIALS':
            return False
        if not self.query_string_to_provider.strip() or len(self.query_string_to_provider) > 500:
            self.error('Context web search requires a query of 1 to 500 characters')
            return False
        if not 1 <= self.provider.results_per_query <= 100:
            self.error('Context results_per_query must be between 1 and 100')
            return False
        return super().validate_query(session)

    def send_request(self, url, params=None, query=None, **kwargs):
        headers = {'Content-Type': 'application/json'}
        headers.update(kwargs.pop('headers', {}))
        payload = {
            'query': query,
            'index': {'id': 'web', 'highlights': {}},
            'limit': self.provider.results_per_query,
        }
        kwargs.setdefault('timeout', request_timeout())
        try:
            with requests.post(url, params=params, json=payload, headers=headers,
                               allow_redirects=False, stream=True, **kwargs) as response:
                if response.status_code != HTTPStatus.OK:
                    try:
                        response.reason = HTTPStatus(response.status_code).phrase
                    except ValueError:
                        response.reason = 'HTTP error'
                    return response
                body = bytearray()
                for chunk in response.iter_content(chunk_size=65536):
                    body.extend(chunk)
                    if len(body) > 4 * 1024 * 1024:
                        raise requests.ConnectionError('Context response exceeded 4 MiB')
                try:
                    data = json.loads(body)
                    results = data['results']
                    if not isinstance(results, list):
                        raise ValueError
                    normalized = []
                    for result in results:
                        if not isinstance(result, dict) or not isinstance(result.get('url'), str):
                            continue
                        try:
                            parsed_url = urlparse(result['url'])
                            if parsed_url.scheme not in ('http', 'https') or not parsed_url.hostname or parsed_url.username or parsed_url.password:
                                continue
                            parsed_url.port
                        except ValueError:
                            continue
                        description = result.get('description')
                        if not isinstance(description, str):
                            description = ''
                        highlights = result.get('highlights')
                        passages = [text for text in highlights if isinstance(text, str)] if isinstance(highlights, list) else []
                        published_at = result.get('published_at')
                        try:
                            published_at = datetime.fromisoformat(published_at).isoformat() if isinstance(published_at, str) else None
                        except ValueError:
                            published_at = None
                        title = result.get('title')
                        normalized.append({
                            'title': title if isinstance(title, str) and title.strip() else result['url'],
                            'url': result['url'],
                            'body': ' '.join(passages).strip() or description,
                            'published_at': published_at,
                        })
                    if results and not normalized:
                        raise ValueError
                except (ValueError, KeyError, TypeError):
                    raise requests.ConnectionError('Context returned an invalid search response') from None
                data['results'] = normalized[:self.provider.results_per_query]
                response._content = json.dumps(data).encode('utf-8')
                response._content_consumed = True
                response.headers['Content-Type'] = 'application/json'
                return response
        except requests.RequestException:
            # Provider payloads and transport exceptions can contain credentials.
            raise requests.ConnectionError('Context web search request failed') from None
