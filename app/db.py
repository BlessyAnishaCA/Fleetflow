"""Tiny SQLite helper (standard library only, so nothing extra to install)."""
import hashlib
import os
import secrets
import sqlite3

DB_PATH = os.getenv("FLEETFLOW_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fleetflow_m2.db")


def _legacy(password: str) -> str:
    return hashlib.sha256(("fleetflow$" + password).encode()).hexdigest()


def hash_pw(password: str) -> str:
    """Salted PBKDF2-SHA256 (100,000 rounds)."""
    salt = secrets.token_hex(8)
    return f"pbkdf2${salt}${hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 100_000).hex()}"


def verify_pw(password: str, stored: str) -> bool:
    if stored and stored.startswith("pbkdf2$"):
        _, salt, digest = stored.split("$")
        return secrets.compare_digest(hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex(), digest)
    return secrets.compare_digest(_legacy(password), stored or "")   # accounts created by older versions


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=15)   # wait instead of failing when another process writes
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")      # readers and writers do not block each other
    return c


def query(sql, args=(), one=False):
    c = _conn()
    try:
        rows = [dict(r) for r in c.execute(sql, args).fetchall()]
    finally:
        c.close()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    c = _conn()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, password_hash TEXT,
  full_name TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS vehicles(
  id INTEGER PRIMARY KEY AUTOINCREMENT, reg_no TEXT UNIQUE, type TEXT, capacity_kg INTEGER,
  status TEXT DEFAULT 'Available', lat REAL, lng REAL);
CREATE TABLE IF NOT EXISTS drivers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT, license_no TEXT,
  status TEXT DEFAULT 'Available');
CREATE TABLE IF NOT EXISTS shipments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT, receiver TEXT, origin TEXT, destination TEXT,
  vehicle_id INTEGER, driver_id INTEGER, status TEXT DEFAULT 'Created',
  pickup_time TEXT, eta TEXT, route_choice TEXT DEFAULT 'shortest', traffic TEXT DEFAULT 'normal',
  progress REAL DEFAULT 0, lat REAL, lng REAL, created_at TEXT);
CREATE TABLE IF NOT EXISTS trips(
  id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, shipment_id INTEGER, vehicle_id INTEGER,
  driver_id INTEGER, start_time TEXT, end_time TEXT, status TEXT DEFAULT 'Scheduled');
"""


def init_db():
    c = _conn()
    c.executescript(SCHEMA)
    c.commit()
    c.close()
