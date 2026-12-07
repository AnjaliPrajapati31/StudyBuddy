from pathlib import Path
import secrets
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    database_url: str = 'postgresql+psycopg://studybuddy:studybuddy@127.0.0.1:15432/studybuddy'
    secret_key: str = ''
    groq_api_key: str = ''
    chat_model: str = 'openai/gpt-oss-120b'
    vision_model: str = ''
    transcription_model: str = 'whisper-large-v3-turbo'
    data_dir: Path = Path('data')
    max_upload_mb: int = 20
    retrieval_max_distance: float = 1.25
    cors_origins: list[str] = ['http://localhost:5173', 'http://127.0.0.1:5173']


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
(settings.data_dir / 'uploads').mkdir(exist_ok=True)
if not settings.secret_key:
    secret_path = settings.data_dir / '.secret'
    if not secret_path.exists():
        secret_path.write_text(secrets.token_urlsafe(48))
    settings.secret_key = secret_path.read_text().strip()
