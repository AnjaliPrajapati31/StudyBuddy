r"""Check the configured PostgreSQL connection without changing any records.

Run from backend: .\.venv\Scripts\python.exe scripts/check_database.py
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from app.config import settings


def main():
    url = make_url(settings.database_url)
    if url.get_backend_name() != 'postgresql':
        print('DATABASE_URL is not configured for PostgreSQL. Check backend/.env.')
        return 1
    engine = create_engine(url, connect_args={'connect_timeout': 5})
    try:
        with engine.connect() as connection:
            database, version = connection.execute(text('SELECT current_database(), version()')).one()
            print(f'PostgreSQL connection OK: {database}')
            print(version)
        return 0
    except SQLAlchemyError:
        print('PostgreSQL connection failed. Run docker compose up -d --wait postgres from the project root, then check DATABASE_URL in backend/.env.')
        return 1
    finally:
        engine.dispose()


if __name__ == '__main__':
    sys.exit(main())
