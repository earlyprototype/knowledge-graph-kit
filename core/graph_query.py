"""Query an evidence graph JSON file from the command line.

Usage as a module:

    python -m core.graph_query ENTITIES_JSON [--threads THREADS_JSON] [--json] COMMAND

Commands are summary, node, search, trail and slice. Only the Python
standard library is used. Human output is plain text. Machine output with
the json flag uses the same facts in a stable structure.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any, Mapping

EPISTEMIC_EDGES = (
    "supports",
    "refutes",
    "qualifies",
    "corrects",
    "retires",
    "supersedes",
    "tests",
)
STRUCTURAL_EDGES = ("produced-by", "run-on", "evidenced-by", "documented-in")
ASSOCIATIVE_EDGES = (
    "analogous-to",
    "breaks-down-at",
    "builds-on",
    "cites",
    "relates-to",
    "blocks",
    "blocked-by",
)
EDGE_FAMILIES = {
    "epistemic": set(EPISTEMIC_EDGES),
    "structural": set(STRUCTURAL_EDGES),
    "all": set(EPISTEMIC_EDGES) | set(STRUCTURAL_EDGES) | set(ASSOCIATIVE_EDGES),
}
CHANGED_EDGES = ("corrects", "retires", "supersedes")
GATE_EDGES = ("blocks", "blocked-by")
COLLECTIONS = ("claims", "runs", "sources")
TRAIL_NOTE = (
    "This trail lists only recorded edges. "
    "The absence of an edge is not proof that no dependency exists outside the graph."
)


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _node_label(record: Mapping[str, Any]) -> str:
    for key in ("label", "title", "id"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return str(record.get("id") or "")


def _node_doc_ref(record: Mapping[str, Any]) -> str | None:
    for key in ("doc_ref", "path"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


class EvidenceGraph:
    def __init__(self, data: Any, threads_data: Any = None) -> None:
        self.data: dict[str, Any] = data if isinstance(data, dict) else {}
        self.threads: dict[str, Any] = threads_data if isinstance(threads_data, dict) else {}
        self.nodes: dict[str, dict[str, Any]] = {}
        self.collection_of: dict[str, str] = {}
        for collection in COLLECTIONS:
            for record in _as_list(self.data.get(collection)):
                if not isinstance(record, dict):
                    continue
                node_id = record.get("id")
                if not isinstance(node_id, str) or not node_id.strip():
                    continue
                if node_id in self.nodes:
                    continue
                self.nodes[node_id] = record
                self.collection_of[node_id] = collection
        self.relationships: list[dict[str, Any]] = [
            rel
            for rel in _as_list(self.data.get("relationships"))
            if isinstance(rel, dict)
            and isinstance(rel.get("from"), str)
            and isinstance(rel.get("to"), str)
        ]
        self._outgoing: dict[str, list[dict[str, Any]]] = {}
        self._incoming: dict[str, list[dict[str, Any]]] = {}
        for node_id in self.nodes:
            self._outgoing[node_id] = []
            self._incoming[node_id] = []
        for rel in self.relationships:
            source = rel["from"]
            target = rel["to"]
            if source in self._outgoing:
                self._outgoing[source].append(rel)
            if target in self._incoming:
                self._incoming[target].append(rel)
        for bucket in (self._outgoing, self._incoming):
            for edges in bucket.values():
                edges.sort(key=lambda e: (str(e.get("type") or ""), str(e.get("from") or ""), str(e.get("to") or "")))

    def node_view(self, node_id: str) -> dict[str, Any] | None:
        record = self.nodes.get(node_id)
        if record is None:
            return None
        return {
            "id": node_id,
            "collection": self.collection_of.get(node_id),
            "label": _node_label(record),
            "type": record.get("type"),
            "status": record.get("status"),
            "description": record.get("description"),
            "doc_ref": _node_doc_ref(record),
            "record": record,
        }

    def edge_view(self, rel: Mapping[str, Any]) -> dict[str, Any]:
        source = str(rel.get("from") or "")
        target = str(rel.get("to") or "")
        source_record = self.nodes.get(source, {})
        target_record = self.nodes.get(target, {})
        return {
            "from": source,
            "from_label": _node_label(source_record) if source_record else source,
            "from_doc_ref": _node_doc_ref(source_record) if source_record else None,
            "type": rel.get("type"),
            "to": target,
            "to_label": _node_label(target_record) if target_record else target,
            "to_doc_ref": _node_doc_ref(target_record) if target_record else None,
            "description": rel.get("description"),
            "asserted": rel.get("asserted"),
        }

    def summary(self) -> dict[str, Any]:
        claims = [r for r in _as_list(self.data.get("claims")) if isinstance(r, dict)]
        runs = [r for r in _as_list(self.data.get("runs")) if isinstance(r, dict)]
        sources = [r for r in _as_list(self.data.get("sources")) if isinstance(r, dict)]

        def counts(records: list[dict[str, Any]], key: str) -> dict[str, int]:
            counter = Counter(
                str(r.get(key)) for r in records if isinstance(r.get(key), str) and r.get(key)
            )
            return dict(sorted(counter.items()))

        edge_by_type = Counter(
            str(r.get("type")) for r in self.relationships if isinstance(r.get("type"), str)
        )
        edge_by_family = Counter()
        for rel in self.relationships:
            edge_type = rel.get("type")
            if edge_type in EPISTEMIC_EDGES:
                edge_by_family["epistemic"] += 1
            elif edge_type in STRUCTURAL_EDGES:
                edge_by_family["structural"] += 1
            elif edge_type in ASSOCIATIVE_EDGES:
                edge_by_family["associative"] += 1
            else:
                edge_by_family["other"] += 1

        dates: list[str] = []
        for record in claims:
            for key in ("asserted", "retired"):
                value = record.get(key)
                if isinstance(value, str) and value.strip():
                    dates.append(value)
        for record in runs:
            value = record.get("date")
            if isinstance(value, str) and value.strip():
                dates.append(value)
        for rel in self.relationships:
            value = rel.get("asserted")
            if isinstance(value, str) and value.strip():
                dates.append(value)
        dates.sort()

        metadata = self.data.get("metadata") if isinstance(self.data.get("metadata"), dict) else {}
        phases = []
        for phase in _as_list(metadata.get("phases")):
            if isinstance(phase, dict):
                phases.append(
                    {
                        "id": phase.get("id"),
                        "label": phase.get("label"),
                        "start": phase.get("start"),
                    }
                )

        result: dict[str, Any] = {
            "title": metadata.get("title"),
            "domain": metadata.get("domain"),
            "counts": {
                "claims": len(claims),
                "runs": len(runs),
                "sources": len(sources),
                "nodes": len(self.nodes),
                "relationships": len(self.relationships),
            },
            "claims_by_type": counts(claims, "type"),
            "claims_by_status": counts(claims, "status"),
            "runs_by_type": counts(runs, "type"),
            "sources_by_type": counts(sources, "type"),
            "edges_by_type": dict(sorted(edge_by_type.items())),
            "edges_by_family": dict(sorted(edge_by_family.items())),
            "date_range": (
                {"min": dates[0], "max": dates[-1]} if dates else {"min": None, "max": None}
            ),
            "phases": phases,
        }
        if self.threads:
            result["threads"] = {
                "open_threads": len(_as_list(self.threads.get("open_threads"))),
                "blockers": len(_as_list(self.threads.get("blockers"))),
                "low_hanging_fruit": len(_as_list(self.threads.get("low_hanging_fruit"))),
            }
        return result

    def node_detail(self, node_id: str) -> dict[str, Any] | None:
        view = self.node_view(node_id)
        if view is None:
            return None
        return {
            "node": view,
            "incoming": [self.edge_view(rel) for rel in self._incoming.get(node_id, [])],
            "outgoing": [self.edge_view(rel) for rel in self._outgoing.get(node_id, [])],
        }

    def search(self, text: str) -> list[dict[str, Any]]:
        needle = text.strip().lower()
        if not needle:
            return []
        hits: list[dict[str, Any]] = []
        for node_id in sorted(self.nodes):
            record = self.nodes[node_id]
            parts: list[str] = [
                node_id,
                _node_label(record),
                str(record.get("description") or ""),
                str(record.get("doc_ref") or ""),
                str(record.get("path") or ""),
                str(record.get("script") or ""),
                str(record.get("output_dir") or ""),
                str(record.get("title") or ""),
                str(record.get("type") or ""),
                str(record.get("status") or ""),
            ]
            if needle in " ".join(parts).lower():
                hits.append(
                    {
                        "id": node_id,
                        "label": _node_label(record),
                        "collection": self.collection_of.get(node_id),
                        "type": record.get("type"),
                        "status": record.get("status"),
                        "doc_ref": _node_doc_ref(record),
                    }
                )
        return hits

    def trail(
        self,
        start_id: str,
        depth: int = 3,
        direction: str = "both",
        family: str = "all",
    ) -> dict[str, Any] | None:
        if start_id not in self.nodes:
            return None
        if depth < 0:
            depth = 0
        allowed = EDGE_FAMILIES.get(family, EDGE_FAMILIES["all"])
        want_out = direction in ("out", "both")
        want_in = direction in ("in", "both")

        visited: dict[str, int] = {start_id: 0}
        queue: deque[str] = deque([start_id])
        found_edges: list[tuple[int, dict[str, Any]]] = []
        seen_edges: set[tuple[str, str, str]] = set()

        while queue:
            current = queue.popleft()
            current_depth = visited[current]
            if current_depth >= depth:
                continue
            candidates: list[dict[str, Any]] = []
            if want_out:
                candidates.extend(self._outgoing.get(current, []))
            if want_in:
                candidates.extend(self._incoming.get(current, []))
            candidates.sort(
                key=lambda e: (
                    str(e.get("type") or ""),
                    str(e.get("from") or ""),
                    str(e.get("to") or ""),
                )
            )
            for rel in candidates:
                if rel.get("type") not in allowed:
                    continue
                key = (str(rel.get("from")), str(rel.get("to")), str(rel.get("type")))
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                found_edges.append((current_depth + 1, rel))
                other = str(rel.get("to")) if str(rel.get("from")) == current else str(rel.get("from"))
                if other not in visited and other in self.nodes:
                    visited[other] = current_depth + 1
                    queue.append(other)

        found_edges.sort(
            key=lambda item: (
                item[0],
                str(item[1].get("from") or ""),
                str(item[1].get("type") or ""),
                str(item[1].get("to") or ""),
            )
        )
        node_views = []
        for node_id in sorted(visited, key=lambda n: (visited[n], n)):
            view = self.node_view(node_id)
            if view is not None:
                view = dict(view)
                view["depth"] = visited[node_id]
                node_views.append(view)

        return {
            "start": start_id,
            "depth": depth,
            "direction": direction,
            "family": family,
            "nodes": node_views,
            "edges": [self.edge_view(rel) for _, rel in found_edges],
            "note": TRAIL_NOTE,
        }

    def _threads_claim_ids(self, section: str) -> set[str]:
        ids: set[str] = set()
        for entry in _as_list(self.threads.get(section)):
            if isinstance(entry, str) and entry in self.nodes:
                ids.add(entry)
            elif isinstance(entry, dict):
                for key in ("claim", "claim_id", "node", "node_id", "id"):
                    value = entry.get(key)
                    if isinstance(value, str) and value in self.nodes:
                        ids.add(value)
                        break
        return ids

    def _threads_blocked_ids(self) -> set[str]:
        ids: set[str] = set()
        for blocker in _as_list(self.threads.get("blockers")):
            if not isinstance(blocker, dict):
                continue
            for key_value in (blocker.get("key"), blocker.get("id")):
                if isinstance(key_value, str) and key_value in self.nodes:
                    ids.add(key_value)
                if isinstance(key_value, str) and key_value.startswith("node-"):
                    stripped = key_value[len("node-"):]
                    if stripped in self.nodes:
                        ids.add(stripped)
            gates = blocker.get("gates")
            if gates is None:
                gates = blocker.get("claims") or blocker.get("gated") or []
            for gate in _as_list(gates):
                if isinstance(gate, str) and gate in self.nodes:
                    ids.add(gate)
                elif isinstance(gate, dict):
                    for key in ("claim", "claim_id", "node", "node_id", "id"):
                        value = gate.get(key)
                        if isinstance(value, str) and value in self.nodes:
                            ids.add(value)
                            break
        return ids

    def slice_ids(self, name: str) -> list[str]:
        if name == "claims":
            return sorted(
                node_id
                for node_id, collection in self.collection_of.items()
                if collection == "claims"
            )
        if name == "questions":
            return sorted(
                node_id
                for node_id, record in self.nodes.items()
                if self.collection_of.get(node_id) == "claims" and record.get("type") == "question"
            )
        if name == "open":
            from_threads = self._threads_claim_ids("open_threads")
            if from_threads:
                return sorted(from_threads)
            return sorted(
                node_id
                for node_id, record in self.nodes.items()
                if self.collection_of.get(node_id) == "claims"
                and record.get("type") == "question"
                and record.get("status") in ("open", "untested")
            )
        if name == "changed":
            ids: set[str] = set()
            for rel in self.relationships:
                if rel.get("type") in CHANGED_EDGES:
                    for endpoint in (str(rel.get("from")), str(rel.get("to"))):
                        if endpoint in self.nodes:
                            ids.add(endpoint)
            return sorted(ids)
        if name == "blocked":
            ids = self._threads_blocked_ids()
            for rel in self.relationships:
                if rel.get("type") in GATE_EDGES:
                    for endpoint in (str(rel.get("from")), str(rel.get("to"))):
                        if endpoint in self.nodes:
                            ids.add(endpoint)
            return sorted(ids)
        return []

    def slice_view(self, name: str) -> dict[str, Any]:
        ids = self.slice_ids(name)
        return {
            "slice": name,
            "count": len(ids),
            "nodes": [self.node_view(node_id) for node_id in ids],
        }


def _format_counts(counts: Mapping[str, Any]) -> str:
    if not counts:
        return "none"
    return ", ".join(f"{key} {value}" for key, value in counts.items())


def format_summary(result: Mapping[str, Any]) -> str:
    lines: list[str] = []
    title = result.get("title") or "Evidence graph"
    domain = result.get("domain") or ""
    lines.append(f"{title} ({domain})" if domain else str(title))
    counts = result.get("counts") or {}
    lines.append(
        f"Nodes: {counts.get('nodes', 0)} total "
        f"({counts.get('claims', 0)} claims, {counts.get('runs', 0)} runs, "
        f"{counts.get('sources', 0)} sources)"
    )
    lines.append(f"Relationships: {counts.get('relationships', 0)}")
    lines.append(f"Claims by type: {_format_counts(result.get('claims_by_type') or {})}")
    lines.append(f"Claims by status: {_format_counts(result.get('claims_by_status') or {})}")
    lines.append(f"Runs by type: {_format_counts(result.get('runs_by_type') or {})}")
    lines.append(f"Sources by type: {_format_counts(result.get('sources_by_type') or {})}")
    lines.append(f"Edges by family: {_format_counts(result.get('edges_by_family') or {})}")
    lines.append(f"Edges by type: {_format_counts(result.get('edges_by_type') or {})}")
    date_range = result.get("date_range") or {}
    if date_range.get("min"):
        lines.append(f"Dates: {date_range.get('min')} to {date_range.get('max')}")
    else:
        lines.append("Dates: none recorded")
    phases = result.get("phases") or []
    if phases:
        lines.append("Phases:")
        for phase in phases:
            lines.append(f"  {phase.get('id')}: {phase.get('label') or ''} ({phase.get('start') or 'no start date'})")
    threads = result.get("threads")
    if threads:
        lines.append(
            f"Threads: {threads.get('open_threads', 0)} open threads, "
            f"{threads.get('blockers', 0)} blockers, "
            f"{threads.get('low_hanging_fruit', 0)} ranked items"
        )
    return "\n".join(lines)


def _format_edge_line(edge: Mapping[str, Any]) -> str:
    line = (
        f"{edge.get('from')} [{edge.get('type')}] {edge.get('to')}: "
        f"{edge.get('description') or 'no description recorded'}"
    )
    if edge.get("asserted"):
        line += f" (asserted {edge.get('asserted')})"
    return line


def format_node_detail(result: Mapping[str, Any]) -> str:
    node = result.get("node") or {}
    record = node.get("record") or {}
    lines: list[str] = [f"{node.get('label')} ({node.get('id')})"]
    lines.append(f"Collection: {node.get('collection') or 'unknown'}")
    lines.append(f"Type: {node.get('type') or 'unknown'}")
    if node.get("status"):
        lines.append(f"Status: {node.get('status')}")
    if node.get("description"):
        lines.append(f"Description: {node.get('description')}")
    if node.get("doc_ref"):
        lines.append(f"Doc ref: {node.get('doc_ref')}")
    for key in ("phase", "asserted", "retired", "date", "path", "script", "output_dir"):
        if key in record and record.get(key) is not None:
            lines.append(f"{key}: {record.get(key)}")
    evidence = record.get("evidence")
    if isinstance(evidence, list) and evidence:
        lines.append(f"Evidence: {', '.join(str(item) for item in evidence)}")
    incoming = result.get("incoming") or []
    outgoing = result.get("outgoing") or []
    lines.append(f"Incoming edges ({len(incoming)}):")
    for edge in incoming:
        lines.append(f"  {_format_edge_line(edge)}")
        if edge.get("from_doc_ref"):
            lines.append(f"    source doc ref: {edge.get('from_doc_ref')}")
    lines.append(f"Outgoing edges ({len(outgoing)}):")
    for edge in outgoing:
        lines.append(f"  {_format_edge_line(edge)}")
        if edge.get("to_doc_ref"):
            lines.append(f"    target doc ref: {edge.get('to_doc_ref')}")
    return "\n".join(lines)


def format_search(query: str, hits: list[Mapping[str, Any]]) -> str:
    lines = [f"{len(hits)} match(es) for \"{query}\":"]
    for hit in hits:
        status = f", status {hit.get('status')}" if hit.get("status") else ""
        lines.append(
            f"{hit.get('id')}: {hit.get('label')} "
            f"({hit.get('collection')}, type {hit.get('type') or 'unknown'}{status})"
        )
        if hit.get("doc_ref"):
            lines.append(f"  doc ref: {hit.get('doc_ref')}")
    return "\n".join(lines)


def format_trail(result: Mapping[str, Any]) -> str:
    lines = [
        f"Trail from {result.get('start')} "
        f"(depth {result.get('depth')}, direction {result.get('direction')}, "
        f"family {result.get('family')})"
    ]
    lines.append(f"Nodes ({len(result.get('nodes') or [])}):")
    for node in result.get("nodes") or []:
        status = f", status {node.get('status')}" if node.get("status") else ""
        lines.append(
            f"  depth {node.get('depth')}: {node.get('id')}: {node.get('label')} "
            f"(type {node.get('type') or 'unknown'}{status})"
        )
        if node.get("doc_ref"):
            lines.append(f"    doc ref: {node.get('doc_ref')}")
    lines.append(f"Edges ({len(result.get('edges') or [])}):")
    for edge in result.get("edges") or []:
        lines.append(f"  {_format_edge_line(edge)}")
        if edge.get("from_doc_ref"):
            lines.append(f"    source doc ref: {edge.get('from_doc_ref')}")
        if edge.get("to_doc_ref"):
            lines.append(f"    target doc ref: {edge.get('to_doc_ref')}")
    lines.append(f"Note: {result.get('note')}")
    return "\n".join(lines)


def format_slice(result: Mapping[str, Any]) -> str:
    lines = [f"Slice {result.get('slice')}: {result.get('count')} node(s)"]
    for node in result.get("nodes") or []:
        if node is None:
            continue
        status = f", status {node.get('status')}" if node.get("status") else ""
        lines.append(
            f"{node.get('id')}: {node.get('label')} "
            f"(type {node.get('type') or 'unknown'}{status})"
        )
        if node.get("doc_ref"):
            lines.append(f"  doc ref: {node.get('doc_ref')}")
    return "\n".join(lines)


def _read_json(path: Path, label: str) -> tuple[Any, str | None]:
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream), None
    except FileNotFoundError:
        return None, f"{label}: file does not exist: {path}"
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"{label}: invalid JSON: {exc}"


def _emit(payload: Any, as_json: bool, human_text: str) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(human_text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Query an evidence graph JSON file."
    )
    parser.add_argument("entities", help="Path to entities.json")
    parser.add_argument(
        "--threads",
        default=None,
        help="Path to threads.json for open and blocked slices",
    )
    # Accepted in any position. main() strips the flag before parsing, so
    # it also works after the subcommand, where argparse would not see it.
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON instead of plain text",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("summary", help="Counts by type, status and edge family")

    node_parser = sub.add_parser("node", help="Show one node and its edges")
    node_parser.add_argument("node_id", help="Node id to show")

    search_parser = sub.add_parser("search", help="Search labels, ids, descriptions and paths")
    search_parser.add_argument("text", nargs="+", help="Text to search for")

    trail_parser = sub.add_parser("trail", help="Walk recorded edges from one node")
    trail_parser.add_argument("node_id", help="Start node id")
    trail_parser.add_argument("--depth", type=int, default=3, help="Maximum hops (default 3)")
    trail_parser.add_argument(
        "--direction",
        choices=("in", "out", "both"),
        default="both",
        help="Follow incoming, outgoing or both directions (default both)",
    )
    trail_parser.add_argument(
        "--family",
        choices=("epistemic", "structural", "all"),
        default="all",
        help="Edge family to follow (default all)",
    )

    slice_parser = sub.add_parser("slice", help="List a named subset of nodes")
    slice_parser.add_argument(
        "name",
        choices=("claims", "questions", "open", "changed", "blocked"),
        help="Subset name",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in raw_argv
    filtered = [item for item in raw_argv if item != "--json"]

    parser = build_parser()
    args = parser.parse_args(filtered)

    data, read_error = _read_json(Path(args.entities), "entities")
    if read_error is not None:
        print(read_error)
        return 2
    if not isinstance(data, dict):
        print("entities: expected JSON object")
        return 2

    threads_data = None
    if args.threads:
        threads_data, thread_error = _read_json(Path(args.threads), "threads")
        if thread_error is not None:
            print(thread_error)
            return 2

    graph = EvidenceGraph(data, threads_data=threads_data)

    if args.command == "summary":
        result = graph.summary()
        _emit(result, as_json, format_summary(result))
        return 0

    if args.command == "node":
        result = graph.node_detail(args.node_id)
        if result is None:
            message = f"node: unknown id {args.node_id!r}"
            if as_json:
                print(json.dumps({"error": message}, indent=2, ensure_ascii=False))
            else:
                print(message)
            return 1
        _emit(result, as_json, format_node_detail(result))
        return 0

    if args.command == "search":
        query = " ".join(args.text)
        hits = graph.search(query)
        payload = {"query": query, "count": len(hits), "results": hits}
        _emit(payload, as_json, format_search(query, hits))
        return 0

    if args.command == "trail":
        result = graph.trail(
            args.node_id,
            depth=args.depth,
            direction=args.direction,
            family=args.family,
        )
        if result is None:
            message = f"trail: unknown id {args.node_id!r}"
            if as_json:
                print(json.dumps({"error": message}, indent=2, ensure_ascii=False))
            else:
                print(message)
            return 1
        _emit(result, as_json, format_trail(result))
        return 0

    if args.command == "slice":
        result = graph.slice_view(args.name)
        _emit(result, as_json, format_slice(result))
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
