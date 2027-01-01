"""Local accounts, expiring cookie sessions and offline store administration."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import getpass
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import uuid

from deployment import production
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException
from pydantic import BaseModel, SecretStr, field_validator

STORE = Path(os.environ.get("STORE", Path(__file__).parent / "projects")).resolve()
COOKIE = "__Host-studio_session" if production else "studio_session"
COOKIE_PATH = "/" if production else "/api"
SESSION_SECONDS = 12 * 3600
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY = HASHER.hash(secrets.token_urlsafe(32))


def setting(name, default):
    value = int(os.getenv("STUDIO_" + name, default))
    if value <= 0:
        raise ValueError(f"STUDIO_{name} must be a positive integer")
    return value


@contextmanager
def exclusive_store(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    private = root / ".studio"
    private.mkdir(mode=0o700, exist_ok=True)
    with (private / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(
                "This STORE is already open. Use one API process per store."
            ) from None
        yield


class Credentials(BaseModel):
    username: str
    password: SecretStr

    @field_validator("username")
    @classmethod
    def normalize(cls, value):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{2,31}", value):
            raise ValueError("Use 3–32 letters, digits, underscores or hyphens")
        return value.lower()


@dataclass(frozen=True)
class User:
    id: str
    username: str
    admin: bool


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def csrf(token):
    return hmac.digest(token.encode(), b"studio-csrf", "sha256").hex()


class Accounts:
    def __init__(self, root):
        self.db = root / ".studio" / "accounts.sqlite3"
        self.hash_slots = threading.BoundedSemaphore(2)
        self.max_users = setting("MAX_USERS", 32)
        self.signup = not production and os.getenv("STUDIO_SIGNUP", "1") == "1"
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users(
                    id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL, admin INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS sessions(
                    digest BLOB PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id),
                    expires REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS session_owner ON sessions(owner);
                CREATE TABLE IF NOT EXISTS attempts(username TEXT, at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS submissions(owner TEXT, at REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS submission_owner ON submissions(owner, at);
            """)

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.db, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def current(self, token):
        if token and len(token) <= 100:
            with self.connection() as db:
                row = db.execute(
                    """SELECT users.id, username, admin FROM sessions JOIN users
                       ON owner=users.id WHERE digest=? AND expires>?""",
                    (digest(token), time.time()),
                ).fetchone()
                if row:
                    return User(row["id"], row["username"], bool(row["admin"]))
        raise HTTPException(401, "Sign in to continue")

    def revoke(self, token):
        with self.connection(write=True) as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (digest(token),))

    def authenticate(self, credentials, register, previous="", *, offline=False):
        name = credentials.username
        password = credentials.password.get_secret_value()
        if register and not (self.signup or offline):
            raise HTTPException(
                403, "Registration is closed. Ask the operator for an account."
            )
        if not 12 <= len(password) <= 256 or not password.strip():
            raise HTTPException(400, "Use a password of 12 to 256 characters")
        if not self.hash_slots.acquire(timeout=3):
            raise HTTPException(429, "Sign-in service busy. Try again shortly.")
        try:
            with self.connection(write=True) as db:
                now = time.time()
                db.execute("DELETE FROM attempts WHERE at < ?", (now - 300,))
                total, count = db.execute(
                    "SELECT COUNT(*), COUNT(CASE WHEN username=? THEN 1 END) FROM attempts",
                    (name,),
                ).fetchone()
                if not offline and (total >= 60 or count >= 8):
                    raise HTTPException(
                        429, "Too many attempts. Try again in five minutes."
                    )
                attempt = db.execute(
                    "INSERT INTO attempts VALUES (?,?)", (name, now)
                ).lastrowid
                row = db.execute(
                    "SELECT * FROM users WHERE username=?", (name,)
                ).fetchone()

            if register:
                encoded = HASHER.hash(password)
            else:
                try:
                    HASHER.verify(row["password"] if row else DUMMY, password)
                except VerificationError:
                    raise HTTPException(401, "Invalid username or password") from None
                if not row:
                    raise HTTPException(401, "Invalid username or password")

            with self.connection(write=True) as db:
                if register:
                    if (
                        db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                        >= self.max_users
                    ):
                        raise HTTPException(429, "Account limit reached")
                    try:
                        db.execute(
                            "INSERT INTO users(id,username,password) VALUES (?,?,?)",
                            (uuid.uuid4().hex, name, encoded),
                        )
                    except sqlite3.IntegrityError:
                        raise HTTPException(409, "Username unavailable") from None
                    row = db.execute(
                        "SELECT * FROM users WHERE username=?", (name,)
                    ).fetchone()
                db.execute("DELETE FROM attempts WHERE rowid=?", (attempt,))
                if offline:
                    return
                token = secrets.token_urlsafe(32)
                db.execute(
                    "DELETE FROM sessions WHERE expires<=? OR digest=?",
                    (time.time(), digest(previous)),
                )
                db.execute(
                    "DELETE FROM sessions WHERE digest IN (SELECT digest FROM sessions WHERE owner=? ORDER BY expires DESC LIMIT -1 OFFSET 7)",
                    (row["id"],),
                )
                db.execute(
                    "INSERT INTO sessions VALUES(?,?,?)",
                    (digest(token), row["id"], time.time() + SESSION_SECONDS),
                )
                return token
        finally:
            self.hash_slots.release()

    def submissions(self, uid, charge=False, limit=0):
        with self.connection(write=charge) as db:
            now = time.time()
            count = db.execute(
                "SELECT COUNT(*) FROM submissions WHERE owner=? AND at>?",
                (uid, now - 3600),
            ).fetchone()[0]
            if charge:
                if count >= limit:
                    raise HTTPException(
                        429, "Hourly job quota reached. Try again later."
                    )
                db.execute("DELETE FROM submissions WHERE at<=?", (now - 3600,))
                db.execute("INSERT INTO submissions VALUES (?,?)", (uid, now))
            return count


def administer():
    parser = argparse.ArgumentParser(
        description="Stop Studio before managing its local accounts."
    )
    parser.add_argument("command", choices=["create", "admin", "adopt"])
    parser.add_argument("username")
    parser.add_argument(
        "project", nargs="?", help="Existing unowned project ID for adopt"
    )
    args = parser.parse_args()
    with exclusive_store(STORE):
        accounts = Accounts(STORE)
        if args.command == "create":
            password = getpass.getpass("New password: ")
            if password != getpass.getpass("Confirm password: "):
                raise SystemExit("Passwords differ")
            accounts.authenticate(
                Credentials(username=args.username, password=password),
                True,
                offline=True,
            )
            return
        with accounts.connection(write=True) as db:
            row = db.execute(
                "SELECT id FROM users WHERE username=?", (args.username.lower(),)
            ).fetchone()
            if not row:
                raise SystemExit("Unknown account")
            uid = row["id"]
            if args.command == "admin":
                db.execute("UPDATE users SET admin=1 WHERE id=?", (uid,))
                db.execute("DELETE FROM sessions WHERE owner=?", (uid,))
            else:
                if not re.fullmatch("[a-f0-9]{32}", args.project or ""):
                    raise SystemExit("Specify one original project ID")
                source = STORE / args.project
                dest = STORE / "users" / uid / args.project
                if (
                    source.is_symlink()
                    or not (source / "project.json").is_file()
                    or dest.exists()
                ):
                    raise SystemExit(
                        "Expected an unassigned project with no destination conflict"
                    )
                if any(p.is_symlink() for p in source.rglob("*")):
                    raise SystemExit("Project contains a symbolic link")
                dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                source.rename(dest)
                print(f"Assigned {args.project} to {args.username}")


if __name__ == "__main__":
    try:
        administer()
    except HTTPException as error:
        raise SystemExit(error.detail) from None
