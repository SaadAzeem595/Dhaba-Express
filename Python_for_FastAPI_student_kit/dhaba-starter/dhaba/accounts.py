"""Register and log in. Passwords are stored only as Argon2 hashes."""
import logging

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from dhaba.database import connect
from dhaba.errors import DhabaError, LoginFailed, UsernameTaken
from dhaba.models import User

logger = logging.getLogger(__name__)
hasher = PasswordHasher()


def register(username: str, password: str) -> User:
    if len(password) < 8:
        raise DhabaError("Password must be at least 8 characters long")

    password_hash = hasher.hash(password)
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?) "
            "ON CONFLICT(username) DO NOTHING",
            (username, password_hash),
        )
        if cursor.rowcount == 0:
            raise UsernameTaken(username)
        return User(id=cursor.lastrowid, username=username)


def login(username: str, password: str) -> User:
    with connect() as db:
        row = db.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if row is None:
        raise LoginFailed()
    try:
        hasher.verify(row["password_hash"], password)
    except (VerificationError, InvalidHashError) as error:
        raise LoginFailed() from error
    return User(id=row["id"], username=row["username"])
