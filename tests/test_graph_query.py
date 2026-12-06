"""Tests for core.graph_query against a small generic fixture with a cycle."""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from core.graph_query import EvidenceGraph
from core.graph_query import main as query_main


def fixture_graph():
    return {
        "metadata": {"title": "Fixture graph", "domain": "evidence", "phases": []},
        "claims": [
            {"id": "h-alpha", "label": "H: alpha holds", "type": "hypothesis",
             "status": "qualified", "description": "Alpha holds under conditions.",
             "asserted": "2025-01-02", "doc_ref": "docs/notes.md#alpha"},
            {"id": "f-alpha", "label": "F: alpha narrowed", "type": "finding",
             "status": "supported", "description": "Alpha holds in the narrow band.",
             "asserted": "2025-02-01", "doc_ref": "docs/notes.md#alpha"},
            {"id": "q-open", "label": "Q: beta open?", "type": "question", "status": "open",
             "description": "The record leaves beta open.", "asserted": "2025-02-02"},
            {"id": "c-loop", "label": "Concept loop", "type": "concept", "status": "open",
             "description": "A concept that closes a cycle.", "asserted": "2025-01-01"},
        ],
        "runs": [{"id": "run-1", "label": "Run 1", "type": "run",
                  "description": "Measured alpha.", "date": "2025-01-20"}],
        "sources": [{"id": "doc-notes", "title": "Notes", "type": "doc",
                     "path": "docs/notes.md"}],
        "relationships": [
            {"from": "run-1", "to": "h-alpha", "type": "tests",
             "description": "Run 1 measures alpha.", "asserted": "2025-01-20"},
            {"from": "f-alpha", "to": "h-alpha", "type": "corrects",
             "description": "The finding narrows the claim.", "asserted": "2025-02-01"},
            {"from": "f-alpha", "to": "run-1", "type": "produced-by",
             "description": "Read off run 1 traces.", "asserted": "2025-02-01"},
            {"from": "q-open", "to": "run-1", "type": "blocked-by",
             "description": "Beta waits on a rerun slot.", "asserted": "2025-02-02"},
            {"from": "h-alpha", "to": "c-loop", "type": "builds-on",
             "description": "Alpha is stated in loop terms.", "asserted": "2025-01-02"},
            {"from": "c-loop", "to": "h-alpha", "type": "relates-to",
             "description": "The concept points back, closing a cycle.", "asserted": "2025-01-03"},
        ],
    }


def fixture_threads():
    return {
        "open_threads": [{"claim": "q-open", "verdict": "still-blocked"}],
        "blockers": [{"key": "run-1", "gates": [{"claim": "q-open"}]}],
    }


def write(tmp_path, data, name):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_summary_counts():
    result = EvidenceGraph(fixture_graph()).summary()
    assert result["counts"] == {"claims": 4, "runs": 1, "sources": 1, "nodes": 6, "relationships": 6}
    assert result["claims_by_status"] == {"open": 2, "qualified": 1, "supported": 1}
    assert result["edges_by_family"]["epistemic"] == 2
    assert result["edges_by_family"]["structural"] == 1


def test_node_detail_includes_both_directions():
    detail = EvidenceGraph(fixture_graph()).node_detail("h-alpha")
    incoming = {(e["from"], e["type"]) for e in detail["incoming"]}
    outgoing = {(e["type"], e["to"]) for e in detail["outgoing"]}
    assert ("f-alpha", "corrects") in incoming
    assert ("run-1", "tests") in incoming
    assert ("builds-on", "c-loop") in outgoing
    assert EvidenceGraph(fixture_graph()).node_detail("ghost") is None


def test_search_matches_label_id_description_and_path():
    graph = EvidenceGraph(fixture_graph())
    assert {h["id"] for h in graph.search("alpha")} == {"h-alpha", "f-alpha", "run-1"}
    assert {h["id"] for h in graph.search("notes.md")} == {"h-alpha", "f-alpha", "doc-notes"}
    assert graph.search("nothing-matches-this") == []


def test_trail_is_cycle_safe_and_carries_descriptions():
    result = EvidenceGraph(fixture_graph()).trail("h-alpha", depth=5)
    node_ids = [n["id"] for n in result["nodes"]]
    assert len(node_ids) == len(set(node_ids))
    assert "c-loop" in node_ids
    assert all(e["description"] for e in result["edges"])
    assert "absence of an edge is not proof" in result["note"]


def test_trail_direction_and_family_filters():
    graph = EvidenceGraph(fixture_graph())
    out_only = graph.trail("h-alpha", depth=1, direction="out")
    assert {n["id"] for n in out_only["nodes"]} == {"h-alpha", "c-loop"}
    epistemic = graph.trail("h-alpha", depth=1, direction="in", family="epistemic")
    assert {e["type"] for e in epistemic["edges"]} == {"tests", "corrects"}
    structural = graph.trail("f-alpha", depth=1, direction="out", family="structural")
    assert {e["type"] for e in structural["edges"]} == {"produced-by"}
    assert graph.trail("ghost") is None


def test_slices_match_the_viewer_entry_points():
    graph = EvidenceGraph(fixture_graph(), threads_data=fixture_threads())
    assert graph.slice_ids("claims") == ["c-loop", "f-alpha", "h-alpha", "q-open"]
    assert graph.slice_ids("questions") == ["q-open"]
    assert graph.slice_ids("open") == ["q-open"]
    assert graph.slice_ids("changed") == ["f-alpha", "h-alpha"]
    assert graph.slice_ids("blocked") == ["q-open", "run-1"]
    bare = EvidenceGraph(fixture_graph())
    assert bare.slice_ids("open") == ["q-open"]
    assert bare.slice_ids("blocked") == ["q-open", "run-1"]


def test_cli_text_json_and_error_exit_codes(tmp_path, capsys):
    ep = write(tmp_path, fixture_graph(), "entities.json")
    assert query_main([str(ep), "summary"]) == 0
    assert "Nodes: 6 total" in capsys.readouterr().out
    assert query_main([str(ep), "--json", "summary"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["counts"]["nodes"] == 6
    assert query_main([str(ep), "trail", "h-alpha", "--json"]) == 0
    trail = json.loads(capsys.readouterr().out)
    assert trail["start"] == "h-alpha"
    assert query_main([str(ep), "node", "ghost"]) == 1
    assert query_main([str(tmp_path / "missing.json"), "summary"]) == 2
