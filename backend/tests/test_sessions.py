import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from conftest import account, upload_ready
from app.database import Conversation, Message, Quiz, SessionLocal, User
from app.services import sessions as retention, rag


def create_chat(client, headers):
    response = client.post('/api/chat', headers=headers, json={'question': 'Explain my notes'})
    assert response.status_code == 200, response.text
    return response.json()['conversation_id']


def age_session(session_id, days=31):
    with SessionLocal() as db:
        db.get(Conversation, session_id).created_at = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        db.commit()


def test_delete_session_owner_only_and_preserve_other_materials(client):
    alice, bob = account(client), account(client, 'bob@example.com')
    session_id = create_chat(client, alice)
    other_id = create_chat(client, alice)
    doc = upload_ready(client, alice)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == 'student@example.com'))
        quiz = Quiz(user_id=user.id, title='Saved practice', questions=[])
        db.add(quiz)
        db.commit()
        quiz_id = quiz.id
    path = f'/api/sessions/{session_id}'
    assert client.delete(path).status_code == 401
    assert client.delete(path, headers=bob).status_code == 404
    assert client.get(path, headers=alice).status_code == 200
    assert client.delete(path, headers=alice).status_code == 204
    assert client.get(path, headers=alice).status_code == 404
    assert client.delete(path, headers=alice).status_code == 404
    assert [s['id'] for s in client.get('/api/sessions', headers=alice).json()] == [other_id]
    assert client.get(f'/api/documents/{doc["id"]}', headers=alice).status_code == 200
    with SessionLocal() as db:
        assert db.get(Conversation, session_id) is None
        assert db.scalar(select(Message).where(Message.conversation_id == session_id)) is None
        assert db.get(Quiz, quiz_id) is not None
        assert db.scalar(select(Message).where(Message.conversation_id == other_id)) is not None


def test_retention_exact_boundary_and_recent_messages_do_not_extend_it(client):
    headers = account(client)
    before, boundary, after = [create_chat(client, headers) for _ in range(3)]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=30)
    with SessionLocal() as db:
        for session_id, offset in [(before, -1), (boundary, 0), (after, 1)]:
            db.get(Conversation, session_id).created_at = (cutoff + timedelta(microseconds=offset)).isoformat()
        db.commit()
        assert retention.purge_expired_sessions(db, as_of=now) == 2
    with SessionLocal() as db:
        assert set(db.scalars(select(Conversation.id))) == {after}
        assert set(db.scalars(select(Message.conversation_id))) == {after}


@pytest.mark.parametrize('operation', ['list', 'get', 'continue'])
def test_expired_chat_is_removed_on_access(client, operation):
    headers = account(client)
    session_id = create_chat(client, headers)
    age_session(session_id)
    if operation == 'list':
        assert client.get('/api/sessions', headers=headers).json() == []
    elif operation == 'get':
        assert client.get(f'/api/sessions/{session_id}', headers=headers).status_code == 404
    else:
        assert client.post('/api/chat', headers=headers, json={'question': 'Continue', 'conversation_id': session_id}).status_code == 404
    with SessionLocal() as db:
        assert db.get(Conversation, session_id) is None
        assert db.scalar(select(Message).where(Message.conversation_id == session_id)) is None


def test_retention_scope_and_cleanup_for_inactive_accounts(client):
    alice, bob = account(client), account(client, 'bob@example.com')
    alice_id, bob_id = create_chat(client, alice), create_chat(client, bob)
    age_session(alice_id)
    age_session(bob_id)
    assert client.get('/api/sessions', headers=alice).json() == []
    with SessionLocal() as db:
        assert db.get(Conversation, bob_id) is not None
    assert retention.cleanup_sessions() == 1
    with SessionLocal() as db:
        assert list(db.scalars(select(Message))) == []


@pytest.mark.parametrize('change', ['delete', 'expire'])
def test_chat_changed_during_generation_cannot_be_resurrected(client, monkeypatch, change):
    headers = account(client)
    session_id = create_chat(client, headers)

    def answer(*args):
        if change == 'delete':
            assert client.delete(f'/api/sessions/{session_id}', headers=headers).status_code == 204
        else:
            age_session(session_id)
        return 'A late answer', []

    monkeypatch.setattr(rag, 'answer', answer)
    response = client.post('/api/chat', headers=headers, json={'question': 'Continue', 'conversation_id': session_id})
    assert response.status_code == 404, response.text
    assert client.get('/api/sessions', headers=headers).json() == []
    with SessionLocal() as db:
        assert db.scalar(select(Message).where(Message.conversation_id == session_id)) is None


def test_background_cleanup_retries_and_stops(monkeypatch):
    calls = []

    def cleanup():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError('Transient database failure')

    monkeypatch.setattr(retention, 'cleanup_sessions', cleanup)
    monkeypatch.setattr(retention, 'CLEANUP_INTERVAL_SECONDS', .01)

    async def check():
        stop = asyncio.Event()
        task = asyncio.create_task(retention.retention_loop(stop))
        try:
            for _ in range(100):
                if len(calls) >= 2:
                    break
                await asyncio.sleep(.01)
            assert len(calls) >= 2
        finally:
            stop.set()
            await asyncio.wait_for(task, timeout=1)

    asyncio.run(check())
