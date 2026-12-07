from pathlib import Path
from conftest import account, upload_ready
from app.database import SessionLocal, Document
from app.services import rag


def test_authentication_and_duplicate_account(client):
    headers = account(client)
    assert client.get('/api/documents').status_code == 401
    assert client.get('/api/auth/me', headers=headers).json()['email'] == 'student@example.com'
    assert client.post('/api/auth/login', json={'email': 'student@example.com', 'password': 'wrong-password'}).status_code == 401
    assert client.post('/api/auth/login', json={'email': 'student@example.com', 'password': 'a-safe-test-password'}).status_code == 200
    assert client.post('/api/auth/register', json={'email': 'student@example.com', 'password': 'a-safe-test-password'}).status_code == 409


def test_owner_isolation_files_and_chat(client):
    alice, bob = account(client), account(client, 'bob@example.com')
    doc = upload_ready(client, alice)
    assert client.get('/api/documents', headers=bob).json() == []
    for suffix in ['', '/file']:
        assert client.get(f'/api/documents/{doc["id"]}{suffix}', headers=bob).status_code == 404
    assert client.delete(f'/api/documents/{doc["id"]}', headers=bob).status_code == 404
    assert client.post('/api/chat', headers=bob, json={'question': 'Explain this', 'document_ids': [doc['id']]}).status_code == 400


def test_upload_duplicate_validation_and_cleanup(client):
    headers = account(client)
    doc = upload_ready(client, headers)
    duplicate = client.post('/api/documents/upload', headers=headers, files={'file': ('again.txt', b'The forget gate controls which information from the previous LSTM cell state is retained.')})
    assert duplicate.status_code == 409
    for filename, data, status in [('fake.pdf', b'not a pdf', 400), ('test.exe', b'bad', 415), ('empty.txt', b'', 400), ('fake.wav', b'bad', 400), ('fake.pptx', b'PKbad', 400)]:
        assert client.post('/api/documents/upload', headers=headers, files={'file': (filename, data)}).status_code == status
    with SessionLocal() as db:
        path = Path(db.get(Document, doc['id']).path)
    assert path.exists()
    assert client.delete(f'/api/documents/{doc["id"]}', headers=headers).status_code == 204
    assert not path.exists()
    assert client.get('/api/documents', headers=headers).json() == []


def test_empty_library_abstains_and_persists_history(client):
    headers = account(client)
    response = client.post('/api/chat', headers=headers, json={'question': 'What is an LSTM?'})
    assert response.status_code == 200
    assert response.json()['sources'] == []
    assert 'could not find' in response.json()['answer']
    session_id = response.json()['conversation_id']
    history = client.get(f'/api/sessions/{session_id}', headers=headers).json()
    assert [m['role'] for m in history['messages']] == ['user', 'assistant']
    bob = account(client, 'bob@example.com')
    assert client.get(f'/api/sessions/{session_id}', headers=bob).status_code == 404


def test_cited_chat_and_missing_key(client, monkeypatch):
    headers = account(client)
    doc = upload_ready(client, headers)
    response = client.post('/api/chat', headers=headers, json={'question': 'What does the forget gate do?'})
    assert response.status_code == 503
    assert 'GROQ_API_KEY' in response.json()['detail']
    assert client.get('/api/sessions', headers=headers).json() == []
    monkeypatch.setattr(rag, 'complete', lambda *args, **kwargs: '{"answer":"The forget gate controls retained cell state information. [1]","source_ids":[1]}')
    response = client.post('/api/chat', headers=headers, json={'question': 'What does the forget gate do?'})
    assert response.status_code == 200, response.text
    assert response.json()['sources'][0]['document_id'] == doc['id']
    assert response.json()['sources'][0]['location'] == 'Text'


def test_quiz_hides_answers_scores_and_prevents_resubmission(client, monkeypatch):
    headers = account(client)
    doc = upload_ready(client, headers)
    monkeypatch.setattr(rag, 'complete', lambda *args, **kwargs: '{"questions":[{"question":"What controls retained cell state?","options":["Forget gate","Output gate","Loss function","Optimizer"],"answer":0,"explanation":"The notes state this explicitly.","source_id":1}]}')
    generated = client.post('/api/quizzes/generate', headers=headers, json={'document_ids': [doc['id']], 'count': 1})
    assert generated.status_code == 201, generated.text
    quiz = generated.json()
    assert 'answer' not in quiz['questions'][0]
    assert 'explanation' not in quiz['questions'][0]
    assert client.post(f'/api/quizzes/{quiz["id"]}/submit', headers=headers, json={'answers': []}).status_code == 422
    bob = account(client, 'bob@example.com')
    assert client.post(f'/api/quizzes/{quiz["id"]}/submit', headers=bob, json={'answers': [0]}).status_code == 404
    result = client.post(f'/api/quizzes/{quiz["id"]}/submit', headers=headers, json={'answers': [0]})
    assert result.status_code == 200, result.text
    assert result.json()['score'] == 1
    assert result.json()['questions'][0]['source']['document_id'] == doc['id']
    assert client.post(f'/api/quizzes/{quiz["id"]}/submit', headers=headers, json={'answers': [0]}).status_code == 409


def test_size_limit_and_path_safety(client, monkeypatch):
    from app.config import settings
    headers = account(client)
    doc = upload_ready(client, headers, '../../outside.txt', b'An educational source.')
    assert doc['filename'] == 'outside.txt'
    with SessionLocal() as db:
        path = Path(db.get(Document, doc['id']).path)
        assert path.parent == (settings.data_dir / 'uploads').resolve()
    monkeypatch.setattr(settings, 'max_upload_mb', 1)
    assert client.post('/api/documents/upload', headers=headers, files={'file': ('large.txt', b'x' * (1024 * 1024 + 1))}).status_code == 413


def test_rate_limit_auth(client):
    for _ in range(10):
        client.post('/api/auth/login', json={'email': 'no@example.com', 'password': 'wrong-password'})
    assert client.post('/api/auth/login', json={'email': 'no@example.com', 'password': 'wrong-password'}).status_code == 429


def test_voice_transcription_cleans_temporary_file(client, monkeypatch):
    from app import main
    headers = account(client)
    paths = []
    def fake_transcribe(path):
        assert path.exists()
        paths.append(path)
        return [{'start': 0, 'end': 2, 'text': 'Explain the forget gate.'}]
    monkeypatch.setattr(main, 'transcribe', fake_transcribe)
    response = client.post('/api/voice/transcribe', headers=headers, files={'file': ('question.webm', b'\x1aE\xdf\xa3test fixture')})
    assert response.status_code == 200
    assert response.json()['text'] == 'Explain the forget gate.'
    assert not paths[0].exists()


def test_expired_token_rejected(client):
    import jwt
    from app.config import settings
    account(client)
    expired = jwt.encode({'sub': 'any-user', 'exp': 1}, settings.secret_key, algorithm='HS256')
    assert client.get('/api/documents', headers={'Authorization': 'Bearer ' + expired}).status_code == 401
