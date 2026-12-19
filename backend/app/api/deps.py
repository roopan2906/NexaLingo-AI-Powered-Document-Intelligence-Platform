from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import RevokedToken, User
from app.utils.security import decode_access_token

bearer = HTTPBearer(auto_error=False)
_UNAUTH = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired credentials.", headers={"WWW-Authenticate": "Bearer"})


def get_token_payload(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if creds is None:
        raise _UNAUTH
    try:
        return decode_access_token(creds.credentials)
    except PyJWTError:
        raise _UNAUTH


def get_current_user(payload: dict = Depends(get_token_payload), db: Session = Depends(get_db)) -> User:
    if db.get(RevokedToken, payload["jti"]) is not None:
        raise _UNAUTH
    try:
        user = db.get(User, int(payload["sub"]))
    except (ValueError, TypeError):
        raise _UNAUTH
    if user is None or not user.is_active:
        raise _UNAUTH
    return user
