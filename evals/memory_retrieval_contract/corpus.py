"""Load and project the synthetic memory contract corpus.

This module is an evaluation helper, not a production retrieval layer. Its
session projection intentionally excludes restricted, superseded, and derived
records so baseline tests cannot accidentally normalize unsafe fixture data as
current authoritative context.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent
CORPUS_PATH = ROOT / "corpus.json"
CASES_PATH = ROOT / "cases.json"


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_corpus() -> dict[str, Any]:
    return _load(CORPUS_PATH)


def load_cases() -> dict[str, Any]:
    return _load(CASES_PATH)


def authoritative_sources(corpus: dict[str, Any]) -> list[dict[str, Any]]:
    """Return active, non-restricted primary records for safe local baselines."""
    return [
        source
        for source in corpus["sources"]
        if source["status"] == "active"
        and source["authority"] == "primary"
        and source["sensitivity"] != "restricted"
    ]


def seed_session_search(db: Any, sources: Iterable[dict[str, Any]]) -> dict[str, str]:
    """Project source records into synthetic sessions and return source-to-session IDs."""
    mapping: dict[str, str] = {}
    for index, source in enumerate(sources, start=1):
        session_id = f"memory_contract_{index:02d}"
        mapping[source["source_id"]] = session_id
        db.create_session(session_id, source="cli")
        db.set_session_title(session_id, source["title"])
        db.append_message(
            session_id,
            role="user",
            content=f"Record the authoritative source for {source['project_id']}.",
        )
        db.append_message(
            session_id,
            role="assistant",
            content=f"{source['content']} Source: {source['source_locator']}",
        )
    return mapping
