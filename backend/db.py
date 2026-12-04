# -*- coding: utf-8 -*-
"""SQLite · 宝石切磨鉴证台."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"

def data_dir() -> Path:
    """解析时的数据目录：容器内走 GEMFACET_DATA，本地直跑落到仓库 data/。"""
    return Path(os.environ.get("GEMFACET_DATA", str(DEFAULT_DATA_DIR)))

def db_path() -> Path:
    return data_dir() / "gemfacet.sqlite3"

DATA_DIR = data_dir()
DB_PATH = db_path()

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS stone_intake (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stone_no TEXT NOT NULL UNIQUE,
    origin TEXT NOT NULL,
    carat_raw REAL NOT NULL,
    status TEXT NOT NULL DEFAULT '待点收',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cut_plan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_no TEXT NOT NULL UNIQUE,
    stone_no TEXT NOT NULL,
    cut_style TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '试切',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rough_grind (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rough_no TEXT NOT NULL UNIQUE,
    stone_no TEXT NOT NULL,
    plan_no TEXT NOT NULL,
    grit REAL NOT NULL,
    status TEXT NOT NULL DEFAULT '待开磨',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS facet_cut (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    facet_no TEXT NOT NULL UNIQUE,
    stone_no TEXT NOT NULL,
    face_count INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT '精琢中',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clarity_grade (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clarity_no TEXT NOT NULL UNIQUE,
    stone_no TEXT NOT NULL,
    grade REAL NOT NULL,
    rank TEXT NOT NULL DEFAULT '待定',
    status TEXT NOT NULL DEFAULT '待鉴',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS carat_weigh (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    weigh_no TEXT NOT NULL UNIQUE,
    stone_no TEXT NOT NULL,
    carat_final REAL NOT NULL,
    status TEXT NOT NULL DEFAULT '未复称',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mount_issue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mount_no TEXT NOT NULL UNIQUE,
    stone_no TEXT NOT NULL,
    mount_style TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '草稿出证',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cert_seal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cert_no TEXT NOT NULL UNIQUE,
    stone_no TEXT NOT NULL,
    mount_no TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '草稿证书',
    note TEXT,
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS facet_chip_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    facet_id INTEGER NOT NULL,
    stone_no TEXT NOT NULL,
    side TEXT NOT NULL,
    accepted INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'system',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_trail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity TEXT NOT NULL,
    entity_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

BUSINESS_TABLES = (
    "stone_intake", "cut_plan", "rough_grind", "facet_cut",
    "clarity_grade", "carat_weigh", "mount_issue", "cert_seal",
)

def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def ensure_db() -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path()) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()

@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_db()
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def audit(entity: str, entity_id: int | None, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_trail(entity, entity_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (entity, entity_id, action, detail, actor, now_iso()),
        )
        conn.commit()

def count_table(table: str) -> int:
    if table not in BUSINESS_TABLES and table != "audit_trail":
        raise ValueError(f"未知表 {table}")
    with connect() as conn:
        return int(conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"])

def table_status_histogram(table: str) -> dict[str, int]:
    if table not in BUSINESS_TABLES:
        raise ValueError(f"未知表 {table}")
    with connect() as conn:
        rows = conn.execute(f"SELECT status, COUNT(*) AS c FROM {table} GROUP BY status").fetchall()
    return {str(r["status"]): int(r["c"]) for r in rows}

def recent_audit(limit: int = 30) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM audit_trail ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]

def health_snapshot() -> dict[str, Any]:
    return {
        "ok": True,
        "db": str(db_path()),
        "counts": {t: count_table(t) for t in BUSINESS_TABLES},
        "hist": {t: table_status_histogram(t) for t in BUSINESS_TABLES},
        "chain": "stone→plan→rough→facet→clarity→carat→mount→cert",
    }
