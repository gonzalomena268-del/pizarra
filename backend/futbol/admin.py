"""Restablecer la contraseña: python -m futbol.admin correo@ejemplo.com"""
import getpass
import sys

from sqlalchemy import delete, select

from .auth import PH
from .db import Session as Sess, User, session

if __name__ == "__main__":
    with session() as s:
        u = s.scalars(select(User).where(User.email == sys.argv[1].strip().lower())).first()
        if not u:
            sys.exit("No existe esa cuenta.")
        p = getpass.getpass("Nueva contraseña (mínimo 10 caracteres): ")
        if len(p) < 10:
            sys.exit("Demasiado corta.")
        u.pw = PH.hash(p); s.execute(delete(Sess).where(Sess.user_id == u.id)); print("Contraseña cambiada.")
