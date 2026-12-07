import base64
import httpx
from ..config import settings


class ProviderError(Exception):
    pass


def request(path, **kwargs):
    if not settings.groq_api_key:
        raise ProviderError('Add GROQ_API_KEY to backend/.env to enable AI answers, quizzes, and transcription.')
    try:
        with httpx.Client(timeout=90) as client:
            response = client.post('https://api.groq.com/openai/v1/' + path, headers={'Authorization': f'Bearer {settings.groq_api_key}'}, **kwargs)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404:
            try:
                error = exc.response.json().get('error', {})
                code = error.get('code') if isinstance(error, dict) else None
            except (ValueError, AttributeError):
                code = None
            if code == 'model_not_found':
                raise ProviderError('The configured AI model is unavailable for your Groq account. Update CHAT_MODEL in backend/.env (or VISION_MODEL / TRANSCRIPTION_MODEL for those features), then restart the backend. The current chat default is openai/gpt-oss-120b.') from exc
        if status == 401:
            raise ProviderError('Groq rejected the API key. Check GROQ_API_KEY in backend/.env and restart the backend.') from exc
        if status == 429:
            raise ProviderError('Groq rate or quota limit reached. Wait and retry, or check your Groq account limits.') from exc
        raise ProviderError(f'AI provider returned HTTP {exc.response.status_code}. Check your API key, model access, and quota.') from exc
    except httpx.HTTPError as exc:
        raise ProviderError('Could not reach the AI provider. Please try again.') from exc


def complete(messages, json_mode=False, model=None):
    body = {'model': model or settings.chat_model, 'messages': messages, 'temperature': 0.2, 'max_completion_tokens': 2200}
    if json_mode:
        body['response_format'] = {'type': 'json_object'}
    return request('chat/completions', json=body)['choices'][0]['message']['content']


def transcribe(path):
    with open(path, 'rb') as audio:
        result = request('audio/transcriptions', files={'file': (path.name, audio)}, data={'model': settings.transcription_model, 'response_format': 'verbose_json', 'timestamp_granularities[]': 'segment'})
    return result.get('segments') or [{'start': 0, 'end': 0, 'text': result.get('text', '')}]


def describe_image(data, mime='image/png'):
    if not settings.vision_model:
        return ''
    encoded = base64.b64encode(data).decode()
    return complete([{'role': 'user', 'content': [
        {'type': 'text', 'text': 'Describe this study diagram faithfully, including labels, arrows, equations and relationships. Transcribe handwritten text if visible. Say when a detail is unreadable. Do not add facts absent from the image.'},
        {'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,{encoded}'}}
    ]}], model=settings.vision_model)
