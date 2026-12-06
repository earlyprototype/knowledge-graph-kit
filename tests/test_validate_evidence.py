"""Tests for core.validate_evidence against small generic fixtures.

One valid graph that must pass clean, and deliberately broken variants that
must each produce a readable problem line and a non-zero exit.
"""

import copy
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from core.validate_evidence import main as validate_main
from core.validate_evidence import validate_graph


def valid_graph(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    note = docs / "notes.md"
    note.write_text("# Notes\n\nFinding text.\n", encoding="utf-8")
    digest = hashlib.sha256(note.read_bytes()).hexdigest()
    return {
        "metadata": {
            "title": "Fixture graph",
            "domain": "evidence",
            "phases": [{"id": "phase-0", "label": "Phase 0", "start": "2025-01-01"}],
        },
        "claims": [
            {"id": "h-alpha", "label": "H: alpha holds", "type": "hypothesis",
             "status": "qualified", "description": "Alpha holds under stated conditions.",
             "phase": "phase-0", "asserted": "2025-01-02", "retired": None,
             "doc_ref": "docs/notes.md#notes", "evidence": ["run-1"]},
            {"id": "f-alpha", "label": "F: alpha narrowed", "type": "finding",
             "status": "supported", "description": "Alpha holds only in the narrow band.",
             "phase": "phase-0", "asserted": "2025-02-01", "retired": None,
             "doc_ref": "docs/notes.md#notes", "evidence": ["run-1"]},
            {"id": "q-open", "label": "Q: beta open?", "type": "question", "status": "open",
             "description": "The record leaves beta open.", "phase": "phase-0",
             "asserted": "2025-02-02", "retired": None},
        ],
        "runs": [{"id": "run-1", "label": "Run 1", "type": "run",
                  "description": "Measured alpha.", "date": "2025-01-20"}],
        "sources": [{"id": "doc-notes", "title": "Notes", "type": "doc",
                     "path": "docs/notes.md", "description": "Working notes.",
                     "sha256": digest}],
        "relationships": [
            {"from": "run-1", "to": "h-alpha", "type": "tests",
             "description": "Run 1 measures alpha directly.", "asserted": "2025-01-20"},
            {"from": "f-alpha", "to": "h-alpha", "type": "corrects",
             "description": "The finding narrows the original claim.", "asserted": "2025-02-01"},
            {"from": "q-open", "to": "run-1", "type": "blocked-by",
             "description": "Beta waits on a rerun slot.", "asserted": "2025-02-02"},
        ],
    }


def valid_threads():
    return {
        "open_threads": [{"claim": "q-open", "verdict": "still-blocked"}],
        "blockers": [{"key": "run-1", "label": "Run 1", "gates": [{"claim": "q-open"}]}],
        "low_hanging_fruit": [{"claim": "q-open", "rank": 1}],
    }


def write(tmp_path, data, name="entities.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_valid_graph_passes_with_root_and_threads(tmp_path, capsys):
    ep = write(tmp_path, valid_graph(tmp_path))
    tp = write(tmp_path, valid_threads(), "threads.json")
    assert validate_main([str(ep), "--root", str(tmp_path), "--threads", str(tp)]) == 0
    assert "VALID:" in capsys.readouterr().out


def test_valid_graph_passes_without_root(tmp_path):
    errors = validate_graph(valid_graph(tmp_path))
    assert errors == []


def test_duplicate_id_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["claims"].append(copy.deepcopy(data["claims"][0]))
    errors = validate_graph(data)
    assert any("duplicate id 'h-alpha'" in e for e in errors)


def test_dangling_edge_endpoint_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["relationships"][0]["to"] = "ghost-node"
    errors = validate_graph(data)
    assert any("unknown node 'ghost-node'" in e for e in errors)


def test_status_not_allowed_for_type_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["claims"][0]["status"] = "open"
    errors = validate_graph(data)
    assert any("not allowed for type 'hypothesis'" in e for e in errors)


def test_unknown_status_and_edge_type_are_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["claims"][0]["status"] = "proven-forever"
    data["relationships"][0]["type"] = "magically-proves"
    errors = validate_graph(data)
    assert any("claims[0].status" in e for e in errors)
    assert any("relationships[0].type" in e for e in errors)


def test_empty_edge_description_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["relationships"][1]["description"] = "  "
    errors = validate_graph(data)
    assert any("relationships[1].description" in e for e in errors)


def test_non_iso_date_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["claims"][1]["asserted"] = "01/02/2025"
    errors = validate_graph(data)
    assert any("claims[1].asserted" in e for e in errors)


def test_missing_doc_ref_file_under_root_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["sources"][0]["path"] = "docs/missing.md"
    errors = validate_graph(data, root=tmp_path)
    assert any("file does not exist under root" in e for e in errors)


def test_unsafe_path_under_root_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["claims"][0]["doc_ref"] = "../outside.md"
    errors = validate_graph(data, root=tmp_path)
    assert any("unsafe path" in e for e in errors)


def test_sha256_mismatch_is_reported(tmp_path):
    data = valid_graph(tmp_path)
    data["sources"][0]["sha256"] = "0" * 64
    errors = validate_graph(data, root=tmp_path)
    assert any("SHA-256 does not match" in e for e in errors)


def test_threads_reference_must_resolve(tmp_path):
    data = valid_graph(tmp_path)
    bad = {"open_threads": [{"claim": "ghost-claim", "verdict": "bogus"}]}
    errors = validate_graph(data, threads_data=bad)
    assert any("unknown node 'ghost-claim'" in e for e in errors)
    assert any("verdict" in e for e in errors)


def test_cli_exit_codes_for_missing_and_broken_files(tmp_path, capsys):
    assert validate_main([str(tmp_path / "nope.json")]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{ not json", encoding="utf-8")
    assert validate_main([str(bad)]) == 2
    data = valid_graph(tmp_path)
    data["claims"][0]["type"] = "hunch"
    ep = write(tmp_path, data)
    assert validate_main([str(ep)]) == 1
    out = capsys.readouterr().out
    assert "ERROR claims[0].type" in out
