from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pwdlib import PasswordHash
from sqlalchemy.orm import Session
from .database import User, db_session
from .config import settings

passwords = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)


def token_for(user):
    return jwt.encode({'sub': user.id, 'exp': datetime.now(timezone.utc) + timedelta(hours=12)}, settings.secret_key, algorithm='HS256')


def current_user(auth: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(db_session)):
    try:
        if not auth:
            raise ValueError()
        payload = jwt.decode(auth.credentials, settings.secret_key, algorithms=['HS256'])
        user = db.get(User, payload['sub'])
        if not user:
            raise ValueError()
        return user
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, 'Please sign in to continue')
