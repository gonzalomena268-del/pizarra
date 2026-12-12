from __future__ import annotations

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request, Response

from .db import Session as Sess, User, now, session

PH = PasswordHasher()
COOKIE = "pizarra"
DAYS = 60
_fails = defaultdict(deque)
_DUMMY = PH.hash("x" * 16)


def throttle(key, limit=8, window=600):
    q = _fails[key]
    while q and q[0] < time.time() - window:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Demasiados intentos. Espera diez minutos.")


def fail(key):
    _fails[key].append(time.time())


def verify(user, pw):
    try:
        return PH.verify(user.pw if user else _DUMMY, pw) and user is not None
    except VerificationError:
        return False


def login(s, user, req: Request, res: Response):
    tok = secrets.token_urlsafe(32)
    s.add(Sess(id=hashlib.sha256(tok.encode()).hexdigest(), user_id=user.id, expires=now() + timedelta(days=DAYS)))
    res.set_cookie(COOKIE, tok, max_age=DAYS * 86400, httponly=True, samesite="lax", secure=req.url.scheme == "https", path="/")


def logout(req, res):
    tok = req.cookies.get(COOKIE)
    if tok:
        with session() as s:
            x = s.get(Sess, hashlib.sha256(tok.encode()).hexdigest())
            if x:
                s.delete(x)
    res.delete_cookie(COOKIE, path="/")


def current(req: Request) -> User:
    tok = req.cookies.get(COOKIE)
    if tok:
        with session() as s:
            x = s.get(Sess, hashlib.sha256(tok.encode()).hexdigest())
            if x and x.expires > now():
                return s.get(User, x.user_id)
    raise HTTPException(401, "Inicia sesión para continuar.")


def owner(req: Request) -> User:
    u = current(req)
    if not u.is_owner:
        raise HTTPException(403, "Solo la cuenta principal puede cambiar esto.")
    return u
