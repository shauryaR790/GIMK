from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .config import settings

TABLES = """
CREATE TABLE IF NOT EXISTS source_pages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  page_number INTEGER NOT NULL UNIQUE,
  width_px INTEGER,
  height_px INTEGER,
  rotation_applied INTEGER NOT NULL DEFAULT 0,
  original_path TEXT,
  preprocessed_path TEXT,
  preprocess_status TEXT NOT NULL DEFAULT 'pending',
  extract_status TEXT NOT NULL DEFAULT 'pending',
  error TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS extraction_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  mode TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  start_page INTEGER NOT NULL,
  end_page INTEGER NOT NULL,
  current_page INTEGER,
  completed_pages INTEGER NOT NULL DEFAULT 0,
  failed_pages INTEGER NOT NULL DEFAULT 0,
  paused INTEGER NOT NULL DEFAULT 0,
  estimated_cost_usd REAL,
  actual_cost_usd REAL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS extraction_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER,
  page_number INTEGER NOT NULL,
  raw_json TEXT NOT NULL,
  model TEXT,
  prompt_tokens INTEGER,
  completion_tokens INTEGER,
  cost_usd REAL,
  confidence REAL,
  needs_review INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'extracted',
  created_at TEXT NOT NULL,
  UNIQUE(job_id, page_number),
  FOREIGN KEY(job_id) REFERENCES extraction_jobs(id)
);

CREATE TABLE IF NOT EXISTS members (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  member_no TEXT UNIQUE,
  full_name TEXT,
  address TEXT,
  landline TEXT,
  mobile TEXT,
  phone TEXT,
  membership_start_month INTEGER,
  membership_start_year INTEGER,
  due_month INTEGER,
  next_due_year INTEGER,
  notes TEXT,
  source_page INTEGER,
  confidence REAL,
  verified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  member_id INTEGER,
  amount REAL,
  paid INTEGER NOT NULL DEFAULT 0,
  payment_date TEXT,
  month INTEGER,
  year INTEGER,
  notes TEXT,
  source_page INTEGER,
  confidence REAL,
  verified INTEGER NOT NULL DEFAULT 0,
  raw_result_id INTEGER,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(member_id, year, source_page),
  FOREIGN KEY(member_id) REFERENCES members(id),
  FOREIGN KEY(raw_result_id) REFERENCES extraction_results(id)
);

CREATE TABLE IF NOT EXISTS review_queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  page_number INTEGER NOT NULL,
  result_id INTEGER,
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  corrected_json TEXT,
  reviewer_note TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(result_id) REFERENCES extraction_results(id)
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_members_no ON members(member_no);
CREATE INDEX IF NOT EXISTS idx_members_name ON members(full_name);
CREATE INDEX IF NOT EXISTS idx_members_mobile ON members(mobile);
CREATE INDEX IF NOT EXISTS idx_payments_year_month ON payments(year, month);
CREATE INDEX IF NOT EXISTS idx_payments_member ON payments(member_id);
CREATE INDEX IF NOT EXISTS idx_payments_paid ON payments(paid);
CREATE INDEX IF NOT EXISTS idx_review_status ON review_queue(status);
"""

V2_TABLES = """
CREATE TABLE IF NOT EXISTS transcription_cache (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  image_sha256 TEXT NOT NULL,
  field_type TEXT NOT NULL,
  response_json TEXT NOT NULL,
  cost_usd REAL NOT NULL DEFAULT 0,
  model TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(image_sha256, field_type)
);

CREATE TABLE IF NOT EXISTS field_extractions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  page_number INTEGER NOT NULL,
  card_index INTEGER NOT NULL DEFAULT 0,
  field_type TEXT NOT NULL,
  month INTEGER,
  year INTEGER,
  crop_path TEXT NOT NULL,
  image_sha256 TEXT,
  ink_ratio REAL,
  exact_visible_text TEXT,
  transcribed_value TEXT,
  corrected_value TEXT,
  uncertain_characters TEXT,
  confidence REAL,
  is_blank INTEGER NOT NULL DEFAULT 0,
  is_unreadable INTEGER NOT NULL DEFAULT 0,
  review_status TEXT NOT NULL DEFAULT 'pending',
  reviewer_note TEXT,
  cost_usd REAL DEFAULT 0,
  cached INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(page_number, card_index, field_type, month, year)
);

CREATE INDEX IF NOT EXISTS idx_field_review ON field_extractions(review_status);
CREATE INDEX IF NOT EXISTS idx_field_page ON field_extractions(page_number);

CREATE TABLE IF NOT EXISTS payment_scans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  member_no TEXT NOT NULL,
  page_number INTEGER NOT NULL,
  card_index INTEGER NOT NULL DEFAULT 0,
  raw_json TEXT NOT NULL,
  start_year_note INTEGER,
  due_month INTEGER,
  cost_usd REAL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'scanned',
  created_at TEXT NOT NULL,
  UNIQUE(member_no, page_number, card_index)
);
CREATE INDEX IF NOT EXISTS idx_payment_scans_member ON payment_scans(member_no);
"""


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(r["name"]) for r in rows}


def migrate_schema(conn: sqlite3.Connection) -> None:
    """Rebuild members/payments if they still use the old phone-only schema."""
    members_cols = _table_columns(conn, "members")
    if not members_cols:
        return
    needs_rebuild = "mobile" not in members_cols or "due_month" not in members_cols
    payments_cols = _table_columns(conn, "payments")
    if payments_cols and "paid" not in payments_cols:
        needs_rebuild = True
    if not needs_rebuild:
        return
    conn.executescript(
        """
        DROP TABLE IF EXISTS payments;
        DROP TABLE IF EXISTS members;
        """
    )
    conn.executescript(TABLES)


def init_db(db_path: Path | None = None) -> None:
    with connect(db_path) as conn:
        conn.executescript(TABLES)
        migrate_schema(conn)
        conn.executescript(INDEXES)
        conn.executescript(V2_TABLES)
        conn.commit()


@contextmanager
def db_session(db_path: Path | None = None):
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
