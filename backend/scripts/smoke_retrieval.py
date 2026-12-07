"""Exercise real PDF ingestion, MiniLM embeddings, Chroma retrieval and deletion.

Run from backend: python scripts/smoke_retrieval.py
Uses a separate data/smoke workspace and no paid AI calls.
"""
import os
import sys
import time
import uuid
from pathlib import Path

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
workspace = backend / 'data' / 'smoke'
workspace.mkdir(parents=True, exist_ok=True)
os.environ['DATA_DIR'] = str(workspace)
os.environ['DATABASE_URL'] = 'sqlite:///' + str(workspace / 'smoke.db')
os.environ['GROQ_API_KEY'] = ''
os.environ['VISION_MODEL'] = ''

import pymupdf
from fastapi.testclient import TestClient
from app.main import app
from app.services.retrieval import retrieve


def run():
    with TestClient(app) as client:
        identity = uuid.uuid4().hex
        account = client.post('/api/auth/register', json={
            'name': 'Smoke Test', 'email': f'{identity}@example.com',
            'password': uuid.uuid4().hex,
        })
        assert account.status_code == 201, account.text
        user = account.json()
        headers = {'Authorization': 'Bearer ' + user['token']}
        pdf = pymupdf.open()
        pdf.new_page().insert_text((72, 72), 'LSTM notes: The forget gate determines which previous cell state information is retained.')
        payload = pdf.tobytes()
        pdf.close()
        uploaded = client.post('/api/documents/upload', headers=headers, files={'file': ('lstm-notes.pdf', payload)})
        assert uploaded.status_code == 202, uploaded.text
        document_id = uploaded.json()['id']
        print('PDF uploaded; waiting for real MiniLM indexing (first run downloads the model).', flush=True)
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            document = client.get(f'/api/documents/{document_id}', headers=headers).json()
            if document['status'] == 'ready':
                break
            if document['status'] == 'failed':
                raise AssertionError(document['error'])
            time.sleep(1)
        else:
            raise AssertionError('Indexing exceeded 10 minutes')
        matches = retrieve('Which gate retains old memory?', user['user']['id'], [document_id])
        assert matches and matches[0]['document_id'] == document_id
        assert matches[0]['location'] == 'Page 1'
        assert 'forget gate' in matches[0]['text']
        assert retrieve('Which gate retains old memory?', 'different-user', [document_id]) == []
        print(f'Real retrieval passed: {matches[0]["location"]}, distance={matches[0]["distance"]}. Owner isolation passed.', flush=True)
        response = client.post('/api/chat', headers=headers, json={'question': 'Explain the forget gate'})
        assert response.status_code == 503 and 'GROQ_API_KEY' in response.json()['detail']
        assert client.delete(f'/api/documents/{document_id}', headers=headers).status_code == 204
        assert retrieve('Which gate retains old memory?', user['user']['id'], [document_id]) == []
        print('Missing-provider error and original/vector deletion passed.', flush=True)


if __name__ == '__main__':
    run()
