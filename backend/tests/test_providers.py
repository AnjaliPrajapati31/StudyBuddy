import httpx
import pytest
from app.config import settings
from app.services import providers


@pytest.mark.parametrize(('status', 'code', 'expected'), [
    (404, 'model_not_found', 'Update CHAT_MODEL'),
    (401, 'invalid_api_key', 'Groq rejected the API key'),
    (429, 'rate_limit_exceeded', 'rate or quota limit'),
    (500, 'server_error', 'HTTP 500'),
])
def test_provider_errors_are_actionable_and_do_not_expose_secrets(monkeypatch, status, code, expected):
    secret = 'test-only-secret-never-display'
    monkeypatch.setattr(settings, 'groq_api_key', secret)
    original_client = httpx.Client
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json={'error': {'code': code, 'message': secret}}))
    monkeypatch.setattr(providers.httpx, 'Client', lambda **kwargs: original_client(transport=transport, **kwargs))
    with pytest.raises(providers.ProviderError) as error:
        providers.complete([{'role': 'user', 'content': 'test'}])
    assert expected in str(error.value)
    assert secret not in str(error.value)
