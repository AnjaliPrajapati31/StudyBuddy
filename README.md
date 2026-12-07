# StudyBuddy

A working first version of a multimodal RAG learning workspace: React + TypeScript + Vite, FastAPI, ChromaDB, and PostgreSQL. It includes accounts, document processing, cited conversations, microphone transcription, browser speech playback, and source-based practice quizzes.

## Start locally

Requires Python 3.11–3.13 and Node.js 20.19+; Docker Desktop is needed only for PostgreSQL. Run these commands from the indicated folders.

PostgreSQL is now the default application database. ChromaDB still stores the searchable document chunks and embeddings. PostgreSQL runs in Docker; the backend and frontend run on your machine.

PostgreSQL is exposed on host port **15432**, mapped to port 5432 inside the container. This avoids the host's refusal to bind port 5432. The backend URL and Docker Compose mapping both use 15432 on the host.

1. From the project root, start PostgreSQL and wait for its health check:

```powershell
docker compose up -d --wait postgres
docker compose ps
```

2. Start the backend in the same terminal (dependencies are already installed in the current workspace):

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\check_database.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

For a fresh download only, install dependencies before starting the backend:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The current workspace already has `backend/.env` configured with `DATABASE_URL=postgresql+psycopg://studybuddy:studybuddy@127.0.0.1:15432/studybuddy`. The container database, user, and local password are all `studybuddy`. If you override `POSTGRES_PASSWORD` in Docker Compose, update the password in `DATABASE_URL` to match. A named Docker volume persists database records between restarts. The port is bound only to loopback.

Add `GROQ_API_KEY` to `backend/.env` for AI features. Keep keys out of the frontend and source control. A blank `SECRET_KEY` reuses the generated local secret in `backend/data/.secret`. PostgreSQL remains the default even when `.env` is absent. SQLite is available only by explicitly setting `DATABASE_URL=sqlite:///./data/studybuddy.db`; it is used by the isolated automated tests.

The current chat model is `CHAT_MODEL=openai/gpt-oss-120b`. Older copies used `llama-3.3-70b-versatile`, which Groq retired for free/developer-tier accounts and may return `404 model_not_found`. Update that setting and restart the backend if using an older `.env`. See [Groq model deprecations](https://console.groq.com/docs/deprecations). Model availability is checked against the account, not inferred from an API key being present.

3. Open a second terminal at the project root:

```powershell
cd frontend
npm run dev
```

For a fresh download, run `npm ci` in `frontend` before `npm run dev`.

Open http://127.0.0.1:5173. API docs: http://127.0.0.1:8001/docs. Create an account, upload materials, wait for **Ready**, and open Study chat. The sample-notes action uploads a small real text document; it does not simulate AI answers. The default frontend proxy and local override both target backend port 8001.

If an old SQLite backend is still running, stop it with Ctrl+C and restart using the command above so it loads the new configuration. The previous SQLite database was checked during the switch: all five application tables were empty. No record migration was needed, and the original file was left intact. Original uploads and Chroma data remain under `backend/data`.

To verify the running backend, open http://127.0.0.1:8001/api/health or use Settings & connections → Refresh connections. The database should report `postgresql`. Stop the frontend and backend with Ctrl+C. Stop PostgreSQL without removing its data using `docker compose stop postgres` from the project root.

## AI and multimodal setup

| Capability | Implementation | Setup |
| --- | --- | --- |
| Text PDF | PyMuPDF, page citations | Included |
| Scanned PDF / handwritten image | Tesseract OCR; optional vision description | Install the Tesseract executable on PATH, or configure vision |
| Slides | python-pptx text, tables, speaker notes | Included; embedded picture interpretation needs vision |
| Diagram interpretation | Configurable Groq vision model | Set `VISION_MODEL` to a model available to your account |
| Audio / spoken question | Groq Whisper, timestamped transcription | `GROQ_API_KEY` |
| Embeddings | Chroma ONNX all-MiniLM-L6-v2 | First ingestion downloads the model; internet required once |
| Answers / quizzes | Groq chat completions, JSON validation | `GROQ_API_KEY`; configurable `CHAT_MODEL` |
| Spoken answer | Browser speech synthesis | Browser / OS voice support; no server TTS dependency |

The first embedding model download may take several minutes. The app reports processing failures and offers retry. No fake LLM responses or lexical search are silently substituted. Model access and availability can change; adjust model IDs in `.env`. Uploaded excerpts, images, or audio are sent to Groq only when that feature is invoked. Browser voice services may process speech according to the browser/OS provider.

## Architecture

```mermaid
flowchart LR
  UI[React workspace] --> API[FastAPI + JWT auth]
  API --> SQL[(PostgreSQL records)]
  API --> FILES[Local original files]
  API --> JOB[Single ingestion worker]
  JOB --> EX[PDF / slide extraction / OCR / vision / Whisper]
  EX --> CH[Chunk with page, slide or timestamp]
  CH --> V[(Chroma + MiniLM embeddings)]
  API --> RAG[Owner-scoped retrieval + conversation context]
  V --> RAG
  RAG --> LLM[Groq grounded generation]
  LLM --> C[Citation and JSON validation]
  C --> UI
  UI --> TTS[Browser speech synthesis]
```

PostgreSQL is the source of truth for users, documents, conversations, messages, quizzes, and scores. Chroma stores text, vectors, owner IDs, document IDs, and source locations. Originals remain in `backend/data/uploads`. Chroma IDs are deterministic (`document_id:chunk_index`); a separate SQL chunk table is unnecessary for this version.

Multimodal retrieval is text-based: OCR, captions, and transcripts share the same index. Image and audio embeddings in a shared multimodal space are a future extension. Chunking uses approximately 180 words with 35-word overlap to reduce truncation by MiniLM's short context window. Retrieval applies owner and ready-document filters before search. The distance threshold is configurable and should be calibrated on your evaluation set; it is not a correctness guarantee.

Short follow-up queries include the previous question for retrieval. Generation sees the last six messages, but is instructed to ground new claims in the current sources. Answer JSON is validated, citation numbers must exist and match displayed references, and uncited answers become a conservative insufficient-evidence response. This validates citation structure, not semantic entailment; evaluate factual support separately.

Malformed JSON or mismatched citation formatting triggers at most one generation retry with correction instructions. The retried answer passes the same source-ID validation; unknown references are still rejected.

## Project structure

```text
backend/app/
  main.py                 API routes, validation, jobs, lifecycle
  auth.py                 Argon2 password hashing and expiring JWTs
  database.py             SQLAlchemy models and session management
  config.py               Environment settings
  schemas.py              Request and generated-output validation
  services/
    extraction.py         PDF, PPTX, OCR, audio, chunking
    ingestion.py          Processing status and indexing
    retrieval.py          Chroma embedding and scoped search
    providers.py          Groq chat, vision, transcription
    rag.py                Grounded generation and quiz prompts
backend/tests/            API isolation, validation, pipeline tests
frontend/src/             React workspace, typed API client, styling
```

## API

- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- `POST /api/documents/upload`, `GET /api/documents`
- `GET /api/documents/{id}`, `GET /api/documents/{id}/file`
- `POST /api/documents/{id}/retry`, `DELETE /api/documents/{id}`
- `POST /api/chat`, `GET /api/sessions`, `GET /api/sessions/{id}`, `DELETE /api/sessions/{id}`
- `POST /api/voice/transcribe` (review transcript before sending through `/api/chat`)
- `POST /api/quizzes/generate`, `GET /api/quizzes`, `POST /api/quizzes/{id}/submit`
- `GET /api/health`

## Session history and retention

Each saved session has a dustbin button. Confirming deletion permanently removes that session and all its messages, including saved citation excerpts. Deleting the currently open session clears the chat view. On narrow screens, open **Session history** in Study chat to find these controls.

Chats expire **30 days after the session was created**, measured in UTC; follow-up messages do not extend this period. Expired sessions cannot be read or continued. The backend removes them on startup, every 60 seconds while running, and when session history or chat is requested. If the backend is stopped, overdue sessions are removed when it next starts. The interface refreshes history every minute.

Retention and session deletion leave uploaded materials, search vectors, quizzes, and accounts intact. The implementation uses existing timestamps and tables, so no database migration is needed. Restart FastAPI to activate the cleanup job.

The panda logo has a transparent background and is used in the sidebar, sign-in dialog, chat, and favicon. See [logo provenance](docs/LOGO.md) for the image-edit prompt.

## Verification

```powershell
# backend
.\.venv\Scripts\python.exe -m pytest -q
# frontend
npm run build
```

Tests use an isolated SQLite database and a deterministic test retriever where noted. They do not require paid API calls. Live Groq model quality, OCR accuracy, microphone hardware, and PostgreSQL connectivity must be verified in the configured runtime. See `VERIFICATION.md` for checks performed during this build.

Run `.\.venv\Scripts\python.exe scripts/smoke_retrieval.py` from `backend` for a real PDF → MiniLM → Chroma smoke test. It uses a separate `data/smoke` workspace, downloads the embedding model on first use, verifies page attribution and owner isolation, and removes the test document and its vectors. It needs internet on first run but no Groq key. The test's account records and model cache remain in that separate workspace.

## Scope and next steps

This is a local MVP, not a production deployment. Use one backend process: its single ingestion worker persists job status in SQL, recovers interrupted jobs on restart, and prevents deleting active jobs. Heavy work leaves the request loop, but the queue is in-process and does not provide distributed guarantees. Move it to a durable task queue before scaling.

The backend creates tables on startup for first-run convenience. Add Alembic migrations before changing a deployed schema. Other production work: HTTPS, secure cookie sessions with CSRF protection, password reset, stricter distributed rate and resource limits, a reverse-proxy body limit, storage quotas, processing timeouts, upload malware scanning, PostgreSQL integration CI, backup/restore, and observability. The included in-memory IP limiter is intended for single-process local use. JWTs are stored in browser session storage and expire after 12 hours.

Files are restricted by extension, file signatures/parser validation, size (20 MB default), and archive expansion limits. Text extraction is capped at 300 PDF pages or slides. Original filenames never determine storage paths. Deleting a document removes the original and its vectors. Saved chat source excerpts remain until the session is deleted or expires after 30 days. Saved quiz explanations remain; whole-account and quiz erasure are not implemented yet.

Quiz scoring is deterministic for generated multiple-choice questions. AI grading of short answers, streaming responses, gTTS/server audio, direct image embeddings, video frame extraction, and analytics are not implemented. MP4 is accepted for audio transcription only. Native document previews and highlighting can be added to the current source excerpt/download panel.

Build a 50-question evaluation set from your course materials (direct facts, cross-section, diagrams, and unavailable answers). Measure retrieval relevance, groundedness, citation accuracy, latency, transcription quality, and quiz correctness before making reliability claims.

## API references used

- [Groq chat completions](https://console.groq.com/docs/text-chat)
- [Groq speech-to-text](https://console.groq.com/docs/speech-to-text)
- [Groq vision](https://console.groq.com/docs/vision)
- [Chroma metadata filtering](https://docs.trychroma.com/docs/querying-collections/metadata-filtering)
- [FastAPI authentication](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)
