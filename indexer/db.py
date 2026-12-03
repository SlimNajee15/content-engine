"""SQLite schema and connection."""
from __future__ import annotations

import sqlite3

from .config import DB_PATH, safe_output

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id              INTEGER PRIMARY KEY,
    fingerprint     TEXT UNIQUE NOT NULL,
    path            TEXT NOT NULL,
    filename        TEXT NOT NULL,
    size_bytes      INTEGER,
    capture_time    TEXT,          -- local time, ISO 8601
    capture_source  TEXT,          -- filename | metadata | mtime
    duration        REAL,
    width           INTEGER,
    height          INTEGER,
    fps             REAL,
    video_codec     TEXT,
    has_audio       INTEGER,
    session_id      INTEGER REFERENCES sessions(id),
    proxy_path      TEXT,
    audio_path      TEXT,
    transcribed_at  TEXT,
    segmented_at    TEXT,
    status          TEXT DEFAULT 'registered',
    registered_at   TEXT DEFAULT (datetime('now','localtime')),
    processed_at    TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY,
    label       TEXT,
    proposed_label TEXT,
    project     TEXT,
    privacy     TEXT NOT NULL DEFAULT 'local_only' CHECK (privacy IN ('cloud_ok','local_only')),
    start_time  TEXT,
    end_time    TEXT,
    notes       TEXT,
    confirmed   INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS transcript_segments (
    id       INTEGER PRIMARY KEY,
    file_id  INTEGER NOT NULL REFERENCES files(id),
    start    REAL NOT NULL,
    end      REAL NOT NULL,
    text     TEXT
);

CREATE TABLE IF NOT EXISTS words (
    id          INTEGER PRIMARY KEY,
    file_id     INTEGER NOT NULL REFERENCES files(id),
    segment_id  INTEGER REFERENCES transcript_segments(id),
    start       REAL NOT NULL,
    end         REAL NOT NULL,
    word        TEXT,
    probability REAL
);

CREATE TABLE IF NOT EXISTS moments (
    id             INTEGER PRIMARY KEY,
    file_id        INTEGER NOT NULL REFERENCES files(id),
    session_id     INTEGER REFERENCES sessions(id),
    start          REAL NOT NULL,
    end            REAL NOT NULL,
    boundary       TEXT,
    transcript     TEXT,
    type           TEXT,
    description    TEXT,
    subjects       TEXT,
    tags           TEXT,
    camera         TEXT,
    tier           TEXT,
    special_moment INTEGER,
    retake_note    TEXT,
    retake_status  TEXT,
    frame_paths    TEXT,
    described_by   TEXT
);

CREATE TABLE IF NOT EXISTS concepts (
    id          INTEGER PRIMARY KEY,
    title       TEXT,
    hook        TEXT,
    pillar      TEXT,
    moment_ids  TEXT,
    voiceover   TEXT,
    status      TEXT DEFAULT 'proposed',
    created_at  TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS feedback (
    id        INTEGER PRIMARY KEY,
    who_name  TEXT,
    who_role  TEXT,
    target    TEXT,          -- e.g. moment:123 or concept:4
    decision  TEXT,
    reason    TEXT,
    date      TEXT DEFAULT (datetime('now','localtime'))
);

CREATE INDEX IF NOT EXISTS idx_words_file ON words(file_id);
CREATE INDEX IF NOT EXISTS idx_segments_file ON transcript_segments(file_id);
CREATE INDEX IF NOT EXISTS idx_moments_file ON moments(file_id);
"""


def connect() -> sqlite3.Connection:
    safe_output(DB_PATH)
    con = sqlite3.connect(DB_PATH, timeout=60)
    con.execute("PRAGMA journal_mode = WAL")  # lets a long batch run and other steps share the db
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(moments)")}
    if "sensitive" not in cols:  # privacy flags from describe (see indexer/privacy.py)
        con.execute("ALTER TABLE moments ADD COLUMN sensitive TEXT")
    return con
