import os
import tempfile
from pathlib import Path

test_home = tempfile.TemporaryDirectory(prefix='studybuddy-tests-')
os.environ['DATA_DIR'] = test_home.name
os.environ['DATABASE_URL'] = 'sqlite:///' + str(Path(test_home.name) / 'tests.db')
os.environ['SECRET_KEY'] = 'test-secret-only-not-for-production-123456789'
os.environ['GROQ_API_KEY'] = ''

import pytest
from fastapi.testclient import TestClient
from app.main import app, rates
from app.database import Base, engine
from app.services import retrieval


@pytest.fixture(scope='session', autouse=True)
def release_database():
    yield
    # Release pooled SQLite handles before TemporaryDirectory's Windows cleanup.
    engine.dispose()
    test_home.cleanup()


@pytest.fixture
def client(monkeypatch):
    store = {}

    def index(doc, sections):
        store[doc.id] = [dict(document_id=doc.id, user_id=doc.user_id, filename=doc.filename, location=s.location, text=s.text) for s in sections]

    def search(question, user_id, ids, limit=5):
        return [s for doc_id, sections in store.items() if doc_id in ids for s in sections if s['user_id'] == user_id][:limit]

    monkeypatch.setattr(retrieval, 'index_document', index)
    monkeypatch.setattr(retrieval, 'retrieve', search)
    monkeypatch.setattr(retrieval, 'remove_document', lambda user_id, document_id: store.pop(document_id, None))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    rates.clear()
    with TestClient(app) as test_client:
        yield test_client


def account(client, email='student@example.com'):
    result = client.post('/api/auth/register', json={'email': email, 'password': 'a-safe-test-password', 'name': 'Student'})
    assert result.status_code == 201, result.text
    return {'Authorization': 'Bearer ' + result.json()['token']}


def upload_ready(client, headers, name='notes.txt', data=b'The forget gate controls which information from the previous LSTM cell state is retained.'):
    import time
    result = client.post('/api/documents/upload', headers=headers, files={'file': (name, data)})
    assert result.status_code == 202, result.text
    doc_id = result.json()['id']
    for _ in range(100):
        doc = client.get('/api/documents/' + doc_id, headers=headers).json()
        if doc['status'] not in {'queued', 'processing'}:
            assert doc['status'] == 'ready', doc
            return doc
        time.sleep(.02)
    raise AssertionError('Ingestion did not finish')
