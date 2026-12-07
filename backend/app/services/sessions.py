"""Session deletion and fixed 30-day retention, using the existing schema."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from ..database import Conversation, Message, SessionLocal

RETENTION_DAYS = 30
CLEANUP_INTERVAL_SECONDS = 60
logger = logging.getLogger(__name__)


def expiry_cutoff(as_of=None):
    return ((as_of or datetime.now(timezone.utc)) - timedelta(days=RETENTION_DAYS)).isoformat()


def delete_messages_and_sessions(db, ids):
    if ids:
        db.execute(delete(Message).where(Message.conversation_id.in_(ids)))
        db.execute(delete(Conversation).where(Conversation.id.in_(ids)))


def purge_expired_sessions(db, user_id=None, as_of=None):
    query = select(Conversation.id).where(Conversation.created_at <= expiry_cutoff(as_of))
    if user_id is not None:
        query = query.where(Conversation.user_id == user_id)
    # Serialize removal with writes to an existing chat. Delete children first
    # because older databases do not have cascading foreign keys.
    ids = list(db.scalars(query.order_by(Conversation.id).with_for_update()))
    delete_messages_and_sessions(db, ids)
    db.commit()
    return len(ids)


def active_session(db, session_id, user_id, *, lock=False):
    query = select(Conversation).where(
        Conversation.id == session_id,
        Conversation.user_id == user_id,
        Conversation.created_at > expiry_cutoff(),
    )
    conversation = db.scalar(query.with_for_update() if lock else query)
    if conversation is None:
        raise HTTPException(404, 'Study session not found. It may have been deleted or expired after 30 days.')
    return conversation


def cleanup_sessions():
    with SessionLocal() as db:
        return purge_expired_sessions(db)


async def retention_loop(stop):
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=CLEANUP_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            try:
                await run_in_threadpool(cleanup_sessions)
            except Exception:
                # Do not log database contents or connection credentials.
                logger.error('Session cleanup failed; retrying on the next interval.')
