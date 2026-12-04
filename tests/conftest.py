# -*- coding: utf-8 -*-
"""Shared fixtures for the gemfacet lab tests."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture
def gem_env(tmp_path, monkeypatch):
    """Per-test isolated SQLite directory, seeded with the standard lab data."""
    import db

    monkeypatch.setenv("GEMFACET_DATA", str(tmp_path))
    db.ensure_db()
    from seed import seed_data

    seed_data()
    return db
