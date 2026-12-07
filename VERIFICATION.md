# StudyBuddy verification

## Sidebar, panda logo, and session retention — 7 December 2026

- Removed the Settings & connections navigation and page, and the “A little curiosity, every day” sidebar card.
- Added the supplied panda as a transparent RGBA logo; inspected its appearance in the sidebar and chat. The same asset is used for authentication and the favicon.
- Added owner-scoped session deletion, deleting messages before their parent conversation without requiring a schema migration.
- Added 30-day retention from session creation, with startup cleanup, a periodic job, and expiry checks on reads and chat writes. A conversation deleted or expired during generation cannot be recreated by the late answer.
- Backend regression suite: **36 passed**, using an isolated SQLite database. Coverage includes unauthorized deletion, preservation of other sessions/materials/quizzes, exact expiry boundary, recent messages not extending retention, expired-session access, background cleanup retry/shutdown, and deletion/expiry during generation. PostgreSQL-specific concurrent locking was not integration-tested.
- TypeScript and Vite production build passed.
- Browser checks on a separate local SQLite workspace: removed sections absent; panda visible; test session saved; dustbin opened the confirmation; cancellation preserved the session; confirmation removed the session and cleared the active chat. A 390-pixel viewport displayed mobile session history with its dustbin control. The user's database was not used for these checks.

## Chat 503 fix — 7 December 2026

- Reproduced the reported provider error with a minimal request: Groq returned HTTP 404 and `model_not_found` for `llama-3.3-70b-versatile`. Model discovery authenticated successfully, so the configured API key was valid.
- Changed the current `.env`, sample configuration, and application default to `openai/gpt-oss-120b`, which was returned by the account's model-discovery endpoint. Other `.env` settings were preserved.
- Verified a live cited answer and a one-question multiple-choice quiz using synthetic LSTM notes through the actual application generation functions. JSON, inline citation, source ID, answer index, and quiz shape validation passed.
- Added one bounded formatting retry for invalid generated answer/citation JSON, while retaining validation of every source ID.
- Provider 404/model-not-found, 401, and 429 errors now explain the specific corrective action. Provider error text is not echoed, preventing accidental exposure of sensitive request details.
- These live checks cover answer and quiz generation only; they do not claim successful microphone/OCR verification or factual accuracy across arbitrary study materials.

## PostgreSQL configuration update — 7 December 2026

Port correction: after Docker reported that host port 5432 could not be bound, the host mapping and backend URL were changed to **15432**. A local socket bind on `127.0.0.1:15432` passed, and Docker Compose configuration validation passed. Container startup still requires the user's terminal because this session is denied access to Docker's engine pipe. Only the database URL was changed in the existing `.env`; other settings were preserved.

- Changed the default application database and the current workspace's `backend/.env` to PostgreSQL at `127.0.0.1:15432/studybuddy`.
- Docker Compose uses PostgreSQL 17, a persistent named volume, a health check, and restart-on-failure/daemon-restart behavior (`unless-stopped`).
- Standardized the backend and frontend proxy on port 8001.
- Checked the previous SQLite database: users, documents, conversations, messages, and quizzes all contained zero rows. No migration was necessary; the original SQLite file was preserved.
- Added `backend/scripts/check_database.py`, a read-only check that verifies the configured PostgreSQL connection without printing its password.
- Docker Compose configuration validation and the frontend production build passed after this update.
- Live container startup is **not verified**: Docker's Windows engine pipe initially returned “Access is denied” and was unavailable on the resumed check. The permission mechanism cannot represent that pipe path. The PostgreSQL connection check could not connect. Run the documented Docker startup command in your own PowerShell terminal before starting FastAPI.
- The backend regression rerun was blocked before the first request by the session's local socket restrictions (Python's Windows `socketpair` timed out). The earlier **21 passing tests** remain the last completed backend test result. Tests still explicitly select an isolated SQLite database; the new PostgreSQL default does not override that test setting.

The following is the original MVP verification record, performed with SQLite; it does not imply that PostgreSQL has been tested live.

Verified on 6 December 2026 using Windows, Python 3.13, and Node.js 20.

## Passed

- React production build: TypeScript check and Vite bundle completed successfully.
- Python dependencies: `pip check` reported no broken requirements. `requirements-lock.txt` records the installed environment; `package-lock.json` records frontend dependencies.
- Backend automated suite: **21 passed**, including authentication, expired JWT rejection, account isolation, upload validation, duplicate detection, file-size limits, safe storage paths, deletion, empty-library abstention, history persistence, citation validation, quiz answer hiding/scoring/resubmission prevention, temporary voice-file cleanup, chunk overlap, PDF page extraction, PPTX text/tables/notes, audio timestamp mapping, and combined image OCR/caption processing.
- Real Chroma test: owner-filtered vector queries and deletion with actual Chroma storage and controlled embeddings.
- Separate real retrieval smoke test: generated PDF → PyMuPDF extraction → MiniLM embedding download/inference → persistent Chroma → semantic query. The question “Which gate retains old memory?” retrieved the forget-gate passage from **Page 1**, with cosine distance **0.3758**. Another owner received no matches. Deletion removed the original and vectors. Missing Groq configuration produced an actionable 503 response.
- Browser checks: desktop (1440 px) and phone (390 px) layouts; navigation; suggested question populating the composer; account gate; quiz setup; connected service status. The final browser connection check displayed **Connected** and **SQLite · local development**.
- Frontend proxy health request succeeded at `http://127.0.0.1:5173/api/health`.

The automated API tests substitute controlled provider outputs and a deterministic retriever where appropriate. They do not measure LLM answer quality. Image OCR/caption composition and audio timestamp tests use mocked provider outputs; text PDF and slide extraction are real.

## Original local runtime (6 December)

- Frontend: `http://127.0.0.1:5173`
- Backend: `http://127.0.0.1:8001`
- API documentation: `http://127.0.0.1:8001/docs`
- Database: SQLite development mode; PostgreSQL configuration and Docker Compose are included.
- Embedding model is already cached locally in `backend/data/models`.

Port 8000 was occupied by an unrelated service, so the workspace used port 8001. The 7 December update also sets port 8001 as the default in the source archive. Local processes must be restarted if this desktop session is closed.

## Not verified or not yet configured

- Live Groq generation, quizzes, Whisper transcription, and diagram interpretation: no API key was supplied. Configure `GROQ_API_KEY` and, optionally, `VISION_MODEL` in `backend/.env`, then restart the backend.
- Microphone hardware and actual speech playback were not exercised.
- Real handwriting/OCR accuracy was not evaluated. Tesseract or a configured vision model is required for scanned pages and images.
- PostgreSQL connectivity was not tested because the Docker engine was inaccessible from this session. SQLAlchemy models and the psycopg driver are included; verification used SQLite.
- No hosted deployment, production-load testing, or factual-groundedness benchmark was performed.

See `README.md` for architecture, setup, supported formats, and the explicitly deferred production work.
