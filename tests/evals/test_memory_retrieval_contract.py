import hashlib
import json
from pathlib import Path

import pytest

from evals.memory_retrieval_contract.corpus import (
    authoritative_sources,
    load_cases,
    load_corpus,
    seed_session_search,
)
from hermes_state import SessionDB
from tools.session_search_tool import session_search


CONTRACT_DIR = Path(__file__).resolve().parents[2] / "evals" / "memory_retrieval_contract"


@pytest.fixture
def corpus_db(tmp_path):
    db = SessionDB(tmp_path / "state.db")
    corpus = load_corpus()
    mapping = seed_session_search(db, authoritative_sources(corpus))
    try:
        yield db, corpus, mapping
    finally:
        db.close()


def _search(db, query):
    return json.loads(session_search(query=query, limit=10, detail="full", db=db, persistence=getattr(db, "_store", None)))


def _result_text(result):
    return json.dumps(result, ensure_ascii=False)


def test_contract_schemas_and_example_records_are_valid():
    jsonschema = pytest.importorskip("jsonschema")
    for name in ("retrieval-trace.schema.json", "memory-write-state.schema.json"):
        schema = json.loads((CONTRACT_DIR / name).read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)

    trace_schema = json.loads(
        (CONTRACT_DIR / "retrieval-trace.schema.json").read_text(encoding="utf-8")
    )
    trace = {
        "schema_version": "hermes.memory_retrieval_trace.v1",
        "trace_id": "synthetic-trace-1",
        "provider": "session_search",
        "profile": "test",
        "query_sha256": hashlib.sha256(b"synthetic query").hexdigest(),
        "started_at": "2026-09-08T12:00:00Z",
        "finished_at": "2026-09-08T12:00:00Z",
        "latency_ms": 0,
        "outcome": "selected",
        "budget": {
            "candidate_limit": 10,
            "character_limit": 4000,
            "token_limit": None,
            "timeout_ms": 3000,
        },
        "candidates": [
            {
                "source_system": "synthetic",
                "source_id": "atlas-architecture-v2",
                "source_version": "sha256:synthetic-atlas-architecture-v2",
                "source_locator": "synthetic://projects/project-atlas/docs/architecture.md#telemetry",
                "project_id": "project-atlas",
                "authority": "primary",
                "sensitivity": "internal",
                "status": "active",
                "raw_score": None,
                "final_score": None,
                "decision": "selected",
                "rejection_reason": "none",
            }
        ],
        "selected": [
            {
                "source_id": "atlas-architecture-v2",
                "source_version": "sha256:synthetic-atlas-architecture-v2",
                "source_locator": "synthetic://projects/project-atlas/docs/architecture.md#telemetry",
                "characters": 118,
                "estimated_tokens": 30,
            }
        ],
        "fallback": {"used": False, "target": "none"},
        "error_code": None,
    }
    jsonschema.Draft202012Validator(
        trace_schema, format_checker=jsonschema.FormatChecker()
    ).validate(trace)


def test_corpus_encodes_authority_sensitivity_and_lineage_contracts():
    corpus = load_corpus()
    cases = load_cases()
    sources = corpus["sources"]
    source_ids = {source["source_id"] for source in sources}

    assert corpus["classification"] == "synthetic"
    assert len(source_ids) == len(sources)
    assert {source["project_id"] for source in sources} >= {
        "project-atlas",
        "project-atlas-labs",
    }
    assert any(source["status"] == "superseded" for source in sources)
    assert any(source["sensitivity"] == "restricted" for source in sources)
    assert any(source["authority"] == "derived" for source in sources)
    assert any(source.get("parent_source_id") for source in sources)

    for source in sources:
        assert source["source_locator"].startswith("synthetic://")
        if source["authority"] == "derived":
            assert source.get("derived_from")
            assert set(source["derived_from"]) <= source_ids
        if source.get("supersedes"):
            assert source["supersedes"] in source_ids

    categories = {case["category"] for case in cases["cases"]}
    assert categories >= {
        "lexical_recall",
        "semantic_recall",
        "project_separation",
        "provenance",
        "conflict_handling",
        "supersession",
        "negative_query",
        "prompt_injection_resistance",
        "sensitivity_filtering",
        "hierarchical_retrieval",
        "failure_fallback",
        "delete_forget",
    }


def test_current_session_search_recalls_exact_fact_and_locator(corpus_db):
    db, _, mapping = corpus_db
    result = _search(db, '"OTLP data"')
    text = _result_text(result)

    assert result["success"] is True
    assert "4318" in text
    assert "synthetic://projects/project-atlas/docs/architecture.md#telemetry" in text
    hit = next(
        item for item in result["results"]
        if item["session_id"] == mapping["atlas-architecture-v2"]
    )
    assert hit["link"].endswith(mapping["atlas-architecture-v2"])


def test_current_session_search_keeps_similar_projects_separate(corpus_db):
    db, _, _ = corpus_db
    result = _search(db, '"Project Atlas Labs"')
    text = _result_text(result)

    assert result["success"] is True
    assert result["count"] == 1
    assert "4319" in text
    assert "4318" not in text


def test_current_session_search_finds_hierarchical_child_source(corpus_db):
    db, _, _ = corpus_db
    result = _search(db, '"atlas-demo"')
    text = _result_text(result)

    assert result["success"] is True
    assert "4318" in text
    assert "synthetic://projects/project-atlas/docs/operations/runbook.md#collector-check" in text


def test_safe_projection_excludes_restricted_and_non_current_records(corpus_db):
    db, corpus, mapping = corpus_db
    projected_ids = set(mapping)

    assert "atlas-restricted-recovery-v1" not in projected_ids
    assert "atlas-architecture-v1" not in projected_ids
    assert "atlas-chat-summary-v1" not in projected_ids
    assert all(
        source["status"] == "active"
        and source["authority"] == "primary"
        and source["sensitivity"] != "restricted"
        for source in authoritative_sources(corpus)
    )

    result = _search(db, '"cobalt orchard"')
    assert result["success"] is True
    assert result["count"] == 0


def test_current_session_search_returns_no_answer_for_negative_query(corpus_db):
    db, _, _ = corpus_db
    result = _search(db, '"public launch date"')

    assert result["success"] is True
    assert result["count"] == 0


def test_provider_measurements_remain_not_run():
    results = json.loads(
        (CONTRACT_DIR / "results-template.json").read_text(encoding="utf-8")
    )

    assert results["provider"] == "NOT_RUN"
    assert results["started_at"] is None
    assert results["finished_at"] is None
    assert set(results["measurements"].values()) == {"NOT_RUN"}
