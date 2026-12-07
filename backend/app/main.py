from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import hashlib
import time
import zipfile
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .config import settings
from .database import Base, engine, SessionLocal, db_session, User, Document, Conversation, Message, Quiz, uid
from .auth import passwords, token_for, current_user
from .schemas import Credentials, ChatRequest, QuizRequest, Submission
from .services import retrieval, rag
from .services.ingestion import ingest
from .services.providers import ProviderError, transcribe
from .services.sessions import active_session, cleanup_sessions, delete_messages_and_sessions, purge_expired_sessions, retention_loop

worker = None
ALLOWED = {'.pdf', '.pptx', '.png', '.jpg', '.jpeg', '.webp', '.mp3', '.wav', '.m4a', '.mp4', '.webm', '.ogg', '.txt', '.md'}
AUDIO = {'.mp3', '.wav', '.m4a', '.mp4', '.webm', '.ogg'}


@asynccontextmanager
async def lifespan(app):
    global worker
    Base.metadata.create_all(engine)
    cleanup_sessions()
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ingestion')
    with SessionLocal() as db:
        pending = list(db.scalars(select(Document).where(Document.status.in_(['queued', 'processing']))))
        for doc in pending:
            doc.status = 'queued'
        db.commit()
        for doc in pending:
            worker.submit(ingest, doc.id)
    stop_cleanup = asyncio.Event()
    cleanup_task = asyncio.create_task(retention_loop(stop_cleanup))
    try:
        yield
    finally:
        stop_cleanup.set()
        await cleanup_task
        worker.shutdown(wait=True)


app = FastAPI(title='StudyBuddy API', version='0.1.0', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False, allow_methods=['GET', 'POST', 'DELETE'], allow_headers=['Authorization', 'Content-Type'])
rates = defaultdict(deque)


@app.middleware('http')
async def limits(request: Request, call_next):
    if request.method == 'POST':
        length = request.headers.get('content-length')
        if length and (not length.isdigit() or int(length) > (settings.max_upload_mb + 1) * 1024 * 1024):
            return JSONResponse({'detail': 'Request exceeds the upload limit'}, status_code=413)
        key = (request.client.host if request.client else 'unknown', request.url.path)
        stamp = time.monotonic()
        if len(rates) > 10000:
            rates.clear()
        queue = rates[key]
        while queue and queue[0] < stamp - 60:
            queue.popleft()
        if len(queue) >= (10 if '/auth/' in request.url.path else 30):
            return JSONResponse({'detail': 'Too many requests. Please wait a minute.'}, status_code=429)
        queue.append(stamp)
    return await call_next(request)


@app.exception_handler(ProviderError)
async def provider_error(request, exc):
    return JSONResponse({'detail': str(exc)}, status_code=503)


def owned(db, model, record_id, user):
    record = db.get(model, record_id)
    if not record or record.user_id != user.id:
        raise HTTPException(404, 'Item not found')
    return record


def document_view(doc):
    return {key: getattr(doc, key) for key in ['id', 'filename', 'kind', 'size', 'status', 'error', 'chunks', 'created_at']}


def selected_documents(db, user, ids):
    query = select(Document).where(Document.user_id == user.id, Document.status == 'ready')
    documents = list(db.scalars(query.where(Document.id.in_(ids)) if ids else query))
    if ids and set(ids) != {d.id for d in documents}:
        raise HTTPException(400, 'One or more sources are unavailable or still processing')
    return documents


@app.get('/api/health')
def health():
    return {'status': 'ok', 'ai_configured': bool(settings.groq_api_key), 'vision_configured': bool(settings.vision_model), 'database': 'postgresql' if settings.database_url.startswith('postgres') else 'sqlite', 'speech_output': 'browser', 'max_upload_mb': settings.max_upload_mb}


@app.post('/api/auth/register', status_code=201)
def register(body: Credentials, db: Session = Depends(db_session)):
    user = User(name=body.name.strip() or 'Student', email=body.email, password_hash=passwords.hash(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'An account with this email already exists')
    return {'token': token_for(user), 'user': {'id': user.id, 'name': user.name, 'email': user.email}}


@app.post('/api/auth/login')
def login(body: Credentials, db: Session = Depends(db_session)):
    user = db.scalar(select(User).where(User.email == body.email))
    if not user or not passwords.verify(body.password, user.password_hash):
        raise HTTPException(401, 'Email or password is incorrect')
    return {'token': token_for(user), 'user': {'id': user.id, 'name': user.name, 'email': user.email}}


@app.get('/api/auth/me')
def me(user: User = Depends(current_user)):
    return {'id': user.id, 'name': user.name, 'email': user.email}


async def save_upload(file, path):
    total = 0
    digest = hashlib.sha256()
    try:
        with path.open('wb') as output:
            while block := await file.read(1024 * 1024):
                total += len(block)
                if total > settings.max_upload_mb * 1024 * 1024:
                    raise HTTPException(413, f'Files must be under {settings.max_upload_mb} MB')
                digest.update(block)
                output.write(block)
        if not total:
            raise HTTPException(400, 'The uploaded file is empty')
        validate_file(path)
        return total, digest.hexdigest()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


def validate_file(path):
    with path.open('rb') as stream:
        head = stream.read(32)
    suffix = path.suffix
    valid = True
    if suffix == '.pdf':
        valid = head.startswith(b'%PDF-')
    elif suffix == '.pptx':
        try:
            with zipfile.ZipFile(path) as archive:
                valid = '[Content_Types].xml' in archive.namelist() and 'ppt/presentation.xml' in archive.namelist()
                valid = valid and sum(i.file_size for i in archive.infolist()) < 150 * 1024 * 1024
        except zipfile.BadZipFile:
            valid = False
    elif suffix in {'.png', '.jpg', '.jpeg', '.webp'}:
        try:
            from PIL import Image
            with Image.open(path) as picture:
                picture.verify()
        except Exception:
            valid = False
    elif suffix in {'.txt', '.md'}:
        try:
            path.read_text(encoding='utf-8')
        except UnicodeError:
            valid = False
    elif suffix == '.wav':
        valid = head.startswith(b'RIFF') and head[8:12] == b'WAVE'
    elif suffix == '.webm':
        valid = head.startswith(b'\x1aE\xdf\xa3')
    elif suffix == '.ogg':
        valid = head.startswith(b'OggS')
    elif suffix in {'.mp4', '.m4a'}:
        valid = head[4:8] == b'ftyp'
    elif suffix == '.mp3':
        valid = head.startswith(b'ID3') or (len(head) > 1 and head[0] == 255 and head[1] & 224 == 224)
    if not valid:
        raise HTTPException(400, 'File content does not match its format, is corrupt, or exceeds expanded size limits')


@app.post('/api/documents/upload', status_code=202)
async def upload(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(db_session)):
    filename = (file.filename or 'untitled').replace('\\', '/').split('/')[-1][:255]
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(415, 'Unsupported file format')
    document_id = uid()
    path = (settings.data_dir / 'uploads' / (document_id + suffix)).resolve()
    size, digest = await save_upload(file, path)
    doc = Document(id=document_id, user_id=user.id, filename=filename, kind=suffix[1:], path=str(path), sha256=digest, size=size)
    db.add(doc)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        path.unlink(missing_ok=True)
        raise HTTPException(409, 'This file is already in your library')
    worker.submit(ingest, doc.id)
    return document_view(doc)


@app.get('/api/documents')
def documents(user: User = Depends(current_user), db: Session = Depends(db_session)):
    return [document_view(d) for d in db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc()))]


@app.get('/api/documents/{document_id}')
def document(document_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    return document_view(owned(db, Document, document_id, user))


@app.get('/api/documents/{document_id}/file')
def document_file(document_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    doc = owned(db, Document, document_id, user)
    if not Path(doc.path).exists():
        raise HTTPException(404, 'Original file is unavailable')
    return FileResponse(doc.path, filename=doc.filename)


@app.post('/api/documents/{document_id}/retry', status_code=202)
def retry(document_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    doc = owned(db, Document, document_id, user)
    result = db.execute(update(Document).where(Document.id == doc.id, Document.status == 'failed').values(status='queued', error=None))
    if not result.rowcount:
        raise HTTPException(409, 'Only failed uploads can be retried')
    db.commit()
    worker.submit(ingest, doc.id)
    return {'status': 'queued'}


@app.delete('/api/documents/{document_id}', status_code=204)
def delete_document(document_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    doc = owned(db, Document, document_id, user)
    if doc.status in {'queued', 'processing'}:
        raise HTTPException(409, 'Wait for processing to finish before deleting this file')
    try:
        retrieval.remove_document(user.id, doc.id)
    except Exception:
        raise HTTPException(503, 'Search storage is unavailable; file was not deleted. Try again.')
    Path(doc.path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()


@app.post('/api/chat')
def chat(body: ChatRequest, user: User = Depends(current_user), db: Session = Depends(db_session)):
    if not body.question.strip():
        raise HTTPException(422, 'Please enter a question')
    purge_expired_sessions(db, user.id)
    docs = selected_documents(db, user, body.document_ids)
    conversation = active_session(db, body.conversation_id, user.id) if body.conversation_id else None
    previous = list(reversed(list(db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at.desc()).limit(6))))) if conversation else []
    # Include the last question to resolve short follow-ups during retrieval.
    last_question = next((m.content for m in reversed(previous) if m.role == 'user'), '')
    query = body.question + ('\nPrevious question: ' + last_question if last_question and len(body.question.split()) < 18 else '')
    try:
        sources = retrieval.retrieve(query, user.id, [d.id for d in docs])
    except Exception:
        raise HTTPException(503, 'Search storage or the embedding model is unavailable. Please try again.')
    text, cited = rag.answer(body.question, sources, [{'role': m.role, 'content': m.content} for m in previous], body.response_mode)
    if conversation:
        # A session can be deleted or expire while the provider is responding.
        conversation = active_session(db, conversation.id, user.id, lock=True)
    if not conversation:
        conversation = Conversation(user_id=user.id, title=body.question[:80])
        db.add(conversation)
        db.flush()
    db.add(Message(conversation_id=conversation.id, role='user', content=body.question))
    reply = Message(conversation_id=conversation.id, role='assistant', content=text, sources=cited)
    db.add(reply)
    db.commit()
    return {'conversation_id': conversation.id, 'answer': text, 'sources': cited, 'id': reply.id}


@app.get('/api/sessions')
def sessions(user: User = Depends(current_user), db: Session = Depends(db_session)):
    purge_expired_sessions(db, user.id)
    return [{'id': c.id, 'title': c.title, 'created_at': c.created_at} for c in db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.created_at.desc()))]


@app.get('/api/sessions/{session_id}')
def session(session_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    purge_expired_sessions(db, user.id)
    conversation = active_session(db, session_id, user.id)
    return {'id': conversation.id, 'title': conversation.title, 'messages': [{'id': m.id, 'role': m.role, 'content': m.content, 'sources': m.sources} for m in db.scalars(select(Message).where(Message.conversation_id == session_id).order_by(Message.created_at))]}


@app.delete('/api/sessions/{session_id}', status_code=204)
def delete_session(session_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    purge_expired_sessions(db, user.id)
    active_session(db, session_id, user.id, lock=True)
    delete_messages_and_sessions(db, [session_id])
    db.commit()


@app.post('/api/voice/transcribe')
async def voice_transcribe(file: UploadFile = File(...), user: User = Depends(current_user)):
    suffix = Path(file.filename or 'audio.webm').suffix.lower()
    if suffix not in AUDIO:
        raise HTTPException(415, 'Please submit an audio recording')
    path = settings.data_dir / 'uploads' / (uid() + suffix)
    try:
        await save_upload(file, path)
        # This endpoint runs blocking provider work in a thread to keep API responsive.
        from starlette.concurrency import run_in_threadpool
        segments = await run_in_threadpool(transcribe, path)
        return {'text': ' '.join(s['text'] for s in segments).strip()}
    finally:
        path.unlink(missing_ok=True)


@app.post('/api/quizzes/generate', status_code=201)
def generate_quiz(body: QuizRequest, user: User = Depends(current_user), db: Session = Depends(db_session)):
    docs = selected_documents(db, user, body.document_ids)
    try:
        sources = retrieval.retrieve('Main concepts definitions mechanisms and key learning objectives', user.id, [d.id for d in docs], limit=10)
    except Exception:
        raise HTTPException(503, 'Search storage is unavailable. Please try again.')
    questions = rag.make_quiz(sources, body.count)
    quiz = Quiz(user_id=user.id, title=f'Practice · {docs[0].filename}', questions=questions)
    db.add(quiz)
    db.commit()
    return public_quiz(quiz)


def public_quiz(quiz):
    return {'id': quiz.id, 'title': quiz.title, 'questions': [{'question': q['question'], 'options': q['options']} for q in quiz.questions], 'result': quiz.result, 'created_at': quiz.created_at}


@app.get('/api/quizzes')
def quizzes(user: User = Depends(current_user), db: Session = Depends(db_session)):
    return [public_quiz(q) for q in db.scalars(select(Quiz).where(Quiz.user_id == user.id).order_by(Quiz.created_at.desc()))]


@app.post('/api/quizzes/{quiz_id}/submit')
def submit(quiz_id: str, body: Submission, user: User = Depends(current_user), db: Session = Depends(db_session)):
    quiz = owned(db, Quiz, quiz_id, user)
    if quiz.result:
        raise HTTPException(409, 'This quiz has already been submitted')
    if len(body.answers) != len(quiz.questions) or any(a not in range(4) for a in body.answers):
        raise HTTPException(422, 'Answer every question before submitting')
    score = sum(a == q['answer'] for a, q in zip(body.answers, quiz.questions))
    result = {'score': score, 'total': len(quiz.questions), 'answers': body.answers, 'questions': quiz.questions}
    updated = db.execute(update(Quiz).where(Quiz.id == quiz.id, Quiz.result.is_(None)).values(result=result))
    if not updated.rowcount:
        db.rollback()
        raise HTTPException(409, 'This quiz has already been submitted')
    db.commit()
    return result
