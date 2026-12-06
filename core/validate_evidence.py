"""Validate an evidence graph file using only the Python standard library.

Usage as a module:

    python -m core.validate_evidence ENTITIES_JSON [--root DIR] [--threads THREADS_JSON]

The checks follow the vocabulary documented in the evidence template readme.
File existence and hash checks run only when a root directory is supplied.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Mapping

CLAIM_TYPES = ("hypothesis", "finding", "concept", "question")
RUN_TYPES = ("run", "model", "null-model")
SOURCE_TYPES = ("doc", "artefact", "prior-work")

STATUSES = (
    "supported",
    "refuted",
    "not-supported",
    "qualified",
    "retired",
    "corrected",
    "open",
    "untested",
)

STATUSES_BY_TYPE = {
    "hypothesis": (
        "untested",
        "supported",
        "refuted",
        "not-supported",
        "qualified",
        "corrected",
        "retired",
    ),
    "finding": ("supported", "qualified", "corrected", "retired", "refuted"),
    "concept": ("open", "corrected", "retired", "untested"),
    "question": ("open", "untested", "retired"),
}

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
EDGE_TYPES = EPISTEMIC_EDGES + STRUCTURAL_EDGES + ASSOCIATIVE_EDGES

READINESS_CLASSES = (
    "answered-unrecorded",
    "unblocked",
    "answerable-from-disk",
    "needs-compute",
    "blocked",
    "frontier",
    "undeveloped",
    "neutral",
)
VERDICT_VALUES = (
    "answered-on-disk",
    "newly-unblocked",
    "answerable-from-disk",
    "needs-compute",
    "still-blocked",
    "cannot-determine",
)

PATH_FIELDS = ("doc_ref", "path", "script", "output_dir")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
ISO_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
READ_CHUNK_SIZE = 64 * 1024


def _non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _plain_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    if any(char in value for char in "<>\x00"):
        return False
    return not any(ord(char) < 32 and char not in "\r\n\t" for char in value)


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not ISO_DATE_RE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_date_field(errors: list[str], path: str, value: Any) -> None:
    if value is None:
        return
    if not _is_iso_date(value):
        errors.append(f"{path}: expected ISO date YYYY-MM-DD, got {value!r}")


def _looks_like_local_path(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if text.startswith(("http://", "https://", "mailto:", "#", "data:")):
        return False
    base = text.split("#", 1)[0].strip()
    return bool(base)


def _local_base(value: str) -> str:
    return value.strip().split("#", 1)[0].strip()


def _resolve_under_root(root: Path, base: str) -> Path | None:
    if "\x00" in base:
        return None
    normalized = base.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:/", normalized):
        return None
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    if any(":" in part for part in parts):
        return None
    candidate = root.joinpath(*parts)
    try:
        root_resolved = root.resolve()
        candidate_resolved = candidate.resolve()
    except OSError:
        return candidate
    if candidate_resolved != root_resolved and root_resolved not in candidate_resolved.parents:
        return None
    return candidate


def _file_sha256(path: Path) -> str | None:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(READ_CHUNK_SIZE)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _check_paths_and_hash(
    errors: list[str],
    owner_path: str,
    record: Mapping[str, Any],
    root: Path | None,
) -> None:
    resolved_files: list[Path] = []
    for field in PATH_FIELDS:
        if field not in record:
            continue
        value = record.get(field)
        field_path = f"{owner_path}.{field}"
        if value is None:
            continue
        if not isinstance(value, str):
            errors.append(f"{field_path}: expected string path")
            continue
        if not value.strip():
            continue
        if root is None or not _looks_like_local_path(value):
            continue
        base = _local_base(value)
        candidate = _resolve_under_root(root, base)
        if candidate is None:
            errors.append(f"{field_path}: unsafe path {value!r}")
            continue
        if not candidate.exists():
            errors.append(f"{field_path}: file does not exist under root: {base}")
            continue
        if candidate.is_file():
            resolved_files.append(candidate)

    if "sha256" not in record:
        return
    declared = record.get("sha256")
    sha_path = f"{owner_path}.sha256"
    if not isinstance(declared, str) or not HASH_RE.fullmatch(declared):
        errors.append(f"{sha_path}: expected lowercase SHA-256 hex digest")
        return
    if root is None or not resolved_files:
        return
    actual = _file_sha256(resolved_files[0])
    if actual is None:
        errors.append(f"{sha_path}: cannot read referenced file to verify hash")
    elif actual != declared:
        errors.append(f"{sha_path}: SHA-256 does not match file bytes")


def _phase_ids(data: Mapping[str, Any], errors: list[str]) -> set[str] | None:
    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        return None
    phases = metadata.get("phases")
    if phases is None:
        return None
    if not isinstance(phases, list):
        errors.append("metadata.phases: expected array")
        return None
    ids: set[str] = set()
    for index, phase in enumerate(phases):
        path = f"metadata.phases[{index}]"
        if not isinstance(phase, dict):
            errors.append(f"{path}: expected object")
            continue
        phase_id = phase.get("id")
        if not _non_empty_string(phase_id):
            errors.append(f"{path}.id: required non-empty string")
        elif phase_id in ids:
            errors.append(f"{path}.id: duplicate phase id {phase_id!r}")
        else:
            ids.add(phase_id)
        if "start" in phase:
            _check_date_field(errors, f"{path}.start", phase.get("start"))
        if "end" in phase:
            _check_date_field(errors, f"{path}.end", phase.get("end"))
    return ids


def _validate_nodes(
    data: Mapping[str, Any],
    root: Path | None,
    errors: list[str],
    phase_ids: set[str] | None,
) -> dict[str, tuple[str, Mapping[str, Any]]]:
    nodes: dict[str, tuple[str, Mapping[str, Any]]] = {}
    type_vocab = {
        "claims": CLAIM_TYPES,
        "runs": RUN_TYPES,
        "sources": SOURCE_TYPES,
    }
    for collection in ("claims", "runs", "sources"):
        items = data.get(collection)
        if not isinstance(items, list):
            continue
        allowed_types = type_vocab[collection]
        for index, record in enumerate(items):
            path = f"{collection}[{index}]"
            if not isinstance(record, dict):
                errors.append(f"{path}: expected object")
                continue
            node_id = record.get("id")
            if not _non_empty_string(node_id):
                errors.append(f"{path}.id: required non-empty string")
            elif node_id in nodes:
                errors.append(f"{path}.id: duplicate id {node_id!r}")
            else:
                nodes[node_id] = (collection, record)

            if collection == "sources":
                title = record.get("title") if _non_empty_string(record.get("title")) else record.get("label")
                if not _non_empty_string(title):
                    errors.append(f"{path}.title: required non-empty string")
            elif not _non_empty_string(record.get("label")):
                errors.append(f"{path}.label: required non-empty string")

            node_type = record.get("type")
            if not isinstance(node_type, str) or node_type not in allowed_types:
                errors.append(
                    f"{path}.type: invalid value {node_type!r}; expected one of {', '.join(allowed_types)}"
                )

            if collection in ("claims", "runs"):
                description = record.get("description")
                if not _non_empty_string(description):
                    errors.append(f"{path}.description: required non-empty string")
                elif not _plain_text(description):
                    errors.append(f"{path}.description: must be plain text")
            elif "description" in record and record.get("description") is not None:
                if not isinstance(record.get("description"), str):
                    errors.append(f"{path}.description: expected string")
                elif not _plain_text(record["description"]):
                    errors.append(f"{path}.description: must be plain text")

            if collection == "claims":
                status = record.get("status")
                if not isinstance(status, str) or status not in STATUSES:
                    errors.append(
                        f"{path}.status: invalid value {status!r}; expected one of {', '.join(STATUSES)}"
                    )
                elif isinstance(node_type, str) and node_type in STATUSES_BY_TYPE:
                    allowed = STATUSES_BY_TYPE[node_type]
                    if status not in allowed:
                        errors.append(
                            f"{path}.status: status {status!r} is not allowed for type "
                            f"{node_type!r}; expected one of {', '.join(allowed)}"
                        )
                if "asserted" in record:
                    _check_date_field(errors, f"{path}.asserted", record.get("asserted"))
                if "retired" in record:
                    _check_date_field(errors, f"{path}.retired", record.get("retired"))
                phase = record.get("phase")
                if phase is not None and phase != "":
                    if not _non_empty_string(phase):
                        errors.append(f"{path}.phase: expected non-empty string")
                    elif phase_ids is None:
                        errors.append(f"{path}.phase: references undeclared phase {phase!r}")
                    elif phase not in phase_ids:
                        errors.append(f"{path}.phase: references undeclared phase {phase!r}")
                evidence = record.get("evidence")
                if evidence is not None and not isinstance(evidence, list):
                    errors.append(f"{path}.evidence: expected array of run ids")

            if collection == "runs":
                if "date" in record:
                    _check_date_field(errors, f"{path}.date", record.get("date"))
                if "asserted" in record:
                    _check_date_field(errors, f"{path}.asserted", record.get("asserted"))

            if collection == "sources":
                if "date" in record:
                    _check_date_field(errors, f"{path}.date", record.get("date"))
                if "path" not in record or record.get("path") is None:
                    errors.append(f"{path}.path: required string")
                elif not isinstance(record.get("path"), str) or not record["path"].strip():
                    errors.append(f"{path}.path: required non-empty string")

            _check_paths_and_hash(errors, path, record, root)

    for collection in ("claims",):
        items = data.get(collection)
        if not isinstance(items, list):
            continue
        for index, record in enumerate(items):
            if not isinstance(record, dict):
                continue
            evidence = record.get("evidence")
            if not isinstance(evidence, list):
                continue
            for pos, run_id in enumerate(evidence):
                ev_path = f"{collection}[{index}].evidence[{pos}]"
                if not isinstance(run_id, str) or run_id not in nodes:
                    errors.append(f"{ev_path}: unknown node {run_id!r}")
    return nodes


def _validate_relationships(
    data: Mapping[str, Any],
    nodes: Mapping[str, tuple[str, Mapping[str, Any]]],
    errors: list[str],
) -> None:
    relationships = data.get("relationships")
    if not isinstance(relationships, list):
        return
    seen: dict[tuple[str, str, str], int] = {}
    for index, rel in enumerate(relationships):
        path = f"relationships[{index}]"
        if not isinstance(rel, dict):
            errors.append(f"{path}: expected object")
            continue
        from_id = rel.get("from")
        to_id = rel.get("to")
        edge_type = rel.get("type")
        description = rel.get("description")

        if not _non_empty_string(from_id):
            errors.append(f"{path}.from: required non-empty string")
        elif from_id not in nodes:
            errors.append(f"{path}.from: unknown node {from_id!r}")

        if not _non_empty_string(to_id):
            errors.append(f"{path}.to: required non-empty string")
        elif to_id not in nodes:
            errors.append(f"{path}.to: unknown node {to_id!r}")

        if not isinstance(edge_type, str) or edge_type not in EDGE_TYPES:
            errors.append(
                f"{path}.type: invalid value {edge_type!r}; expected one of {', '.join(EDGE_TYPES)}"
            )

        if not _non_empty_string(description):
            errors.append(f"{path}.description: required non-empty plain text")
        elif not _plain_text(description):
            errors.append(f"{path}.description: required non-empty plain text")

        if "asserted" in rel:
            _check_date_field(errors, f"{path}.asserted", rel.get("asserted"))
        if "date" in rel:
            _check_date_field(errors, f"{path}.date", rel.get("date"))

        if "weight" in rel and rel.get("weight") is not None:
            weight = rel.get("weight")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                errors.append(f"{path}.weight: expected number from 1 to 10")
            elif not 1 <= float(weight) <= 10:
                errors.append(f"{path}.weight: expected number from 1 to 10")

        if _non_empty_string(from_id) and _non_empty_string(to_id):
            if from_id == to_id:
                errors.append(f"{path}: self-referential edge on {from_id!r}")
            if isinstance(edge_type, str):
                key = (from_id, to_id, edge_type)
                if key in seen:
                    errors.append(
                        f"{path}: duplicate edge {from_id!r} {edge_type!r} {to_id!r} "
                        f"first seen at relationships[{seen[key]}]"
                    )
                else:
                    seen[key] = index


def _ref_value(entry: Mapping[str, Any]) -> Any:
    for key in ("claim", "claim_id", "node", "node_id", "id"):
        if key in entry and entry.get(key) is not None:
            return entry.get(key)
    return None


def _require_ref(
    errors: list[str],
    path: str,
    value: Any,
    node_ids: set[str],
) -> None:
    if not _non_empty_string(value):
        errors.append(f"{path}: required node reference")
    elif value not in node_ids:
        errors.append(f"{path}: unknown node {value!r}")


def validate_threads(threads_data: Any, node_ids: set[str]) -> list[str]:
    errors: list[str] = []
    if threads_data is None:
        return errors
    if not isinstance(threads_data, dict):
        return ["threads: expected object"]
    data = threads_data

    def claim_list(section: str) -> None:
        items = data.get(section)
        if items is None:
            return
        if not isinstance(items, list):
            errors.append(f"threads.{section}: expected array")
            return
        for index, entry in enumerate(items):
            path = f"threads.{section}[{index}]"
            if isinstance(entry, str):
                _require_ref(errors, path, entry, node_ids)
                continue
            if not isinstance(entry, dict):
                errors.append(f"{path}: expected object")
                continue
            _require_ref(errors, f"{path}.claim", _ref_value(entry), node_ids)
            verdict = entry.get("verdict")
            if verdict is not None and verdict not in VERDICT_VALUES and verdict not in READINESS_CLASSES:
                errors.append(f"{path}.verdict: invalid value {verdict!r}")
            readiness = entry.get("readiness")
            if readiness is not None and readiness not in READINESS_CLASSES:
                errors.append(f"{path}.readiness: invalid value {readiness!r}")

    claim_list("open_threads")
    claim_list("answered_but_unrecorded")
    claim_list("frontier")
    claim_list("threads")

    fruit = data.get("low_hanging_fruit")
    if fruit is not None:
        if not isinstance(fruit, list):
            errors.append("threads.low_hanging_fruit: expected array")
        else:
            for index, entry in enumerate(fruit):
                path = f"threads.low_hanging_fruit[{index}]"
                if isinstance(entry, str):
                    _require_ref(errors, path, entry, node_ids)
                    continue
                if not isinstance(entry, dict):
                    errors.append(f"{path}: expected object")
                    continue
                _require_ref(errors, f"{path}.claim", _ref_value(entry), node_ids)
                if "rank" in entry and isinstance(entry.get("rank"), bool):
                    errors.append(f"{path}.rank: expected number")
                elif "rank" in entry and entry.get("rank") is not None:
                    rank = entry.get("rank")
                    if not isinstance(rank, (int, float)) and not (
                        isinstance(rank, str) and rank.strip().lstrip("-").isdigit()
                    ):
                        errors.append(f"{path}.rank: expected number")

    blockers = data.get("blockers")
    if blockers is not None:
        if not isinstance(blockers, list):
            errors.append("threads.blockers: expected array")
        else:
            for index, entry in enumerate(blockers):
                path = f"threads.blockers[{index}]"
                if not isinstance(entry, dict):
                    errors.append(f"{path}: expected object")
                    continue
                key = entry.get("key") if entry.get("key") is not None else entry.get("id")
                if not _non_empty_string(key):
                    errors.append(f"{path}.key: required non-empty string")
                gates = entry.get("gates")
                if gates is None:
                    gates = entry.get("claims") or entry.get("gated") or []
                if not isinstance(gates, list):
                    errors.append(f"{path}.gates: expected array")
                    continue
                for pos, gate in enumerate(gates):
                    gate_path = f"{path}.gates[{pos}]"
                    if isinstance(gate, str):
                        _require_ref(errors, gate_path, gate, node_ids)
                    elif isinstance(gate, dict):
                        _require_ref(errors, f"{gate_path}.claim", _ref_value(gate), node_ids)
                    else:
                        errors.append(f"{gate_path}: expected object or string")

    undeveloped = data.get("undeveloped")
    if isinstance(undeveloped, dict):
        for sub in ("thin_concepts", "silent_claims", "claims"):
            items = undeveloped.get(sub)
            if items is None:
                continue
            if not isinstance(items, list):
                errors.append(f"threads.undeveloped.{sub}: expected array")
                continue
            for index, entry in enumerate(items):
                path = f"threads.undeveloped.{sub}[{index}]"
                if isinstance(entry, str):
                    _require_ref(errors, path, entry, node_ids)
                elif isinstance(entry, dict):
                    _require_ref(errors, f"{path}.claim", _ref_value(entry), node_ids)
                else:
                    errors.append(f"{path}: expected object")
    elif isinstance(undeveloped, list):
        for index, entry in enumerate(undeveloped):
            path = f"threads.undeveloped[{index}]"
            if isinstance(entry, str):
                _require_ref(errors, path, entry, node_ids)
            elif isinstance(entry, dict):
                _require_ref(errors, f"{path}.claim", _ref_value(entry), node_ids)

    ledger = data.get("execution_ledger")
    if ledger is not None:
        if not isinstance(ledger, list):
            errors.append("threads.execution_ledger: expected array")
        else:
            for index, entry in enumerate(ledger):
                path = f"threads.execution_ledger[{index}]"
                if not isinstance(entry, dict):
                    errors.append(f"{path}: expected object")
                    continue
                run_ref = entry.get("run") or entry.get("run_id") or entry.get("id")
                _require_ref(errors, f"{path}.run", run_ref, node_ids)

    readiness_map = data.get("readiness")
    if isinstance(readiness_map, dict):
        for node_id, value in readiness_map.items():
            if node_id not in node_ids:
                errors.append(f"threads.readiness: unknown node {node_id!r}")
            if value not in READINESS_CLASSES:
                errors.append(f"threads.readiness[{node_id!r}]: invalid value {value!r}")

    nodes_map = data.get("nodes")
    if isinstance(nodes_map, dict):
        for node_id, value in nodes_map.items():
            if node_id not in node_ids:
                errors.append(f"threads.nodes: unknown node {node_id!r}")
            if isinstance(value, str) and value not in READINESS_CLASSES and value not in VERDICT_VALUES:
                errors.append(f"threads.nodes[{node_id!r}]: invalid value {value!r}")
            if isinstance(value, dict):
                readiness = value.get("readiness") or value.get("verdict")
                if readiness is not None and readiness not in READINESS_CLASSES and readiness not in VERDICT_VALUES:
                    errors.append(f"threads.nodes[{node_id!r}]: invalid value {readiness!r}")

    return sorted(errors)


def validate_graph(
    data: Any,
    root: str | Path | None = None,
    threads_data: Any = None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["graph: expected object"]
    root_path = Path(root) if root is not None else None
    if root_path is not None and not root_path.is_dir():
        errors.append(f"root: directory does not exist: {root_path}")
        root_path = None

    if not isinstance(data.get("metadata"), dict):
        errors.append("metadata: required object")
    for collection in ("claims", "runs", "sources", "relationships"):
        if collection not in data:
            errors.append(f"{collection}: required array")
        elif not isinstance(data[collection], list):
            errors.append(f"{collection}: expected array")

    phase_ids = _phase_ids(data, errors)
    nodes = _validate_nodes(data, root_path, errors, phase_ids)
    _validate_relationships(data, nodes, errors)
    if threads_data is not None:
        errors.extend(validate_threads(threads_data, set(nodes)))
    return sorted(errors)


def _read_json(path: Path, label: str) -> tuple[Any, str | None]:
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream), None
    except FileNotFoundError:
        return None, f"{label}: file does not exist: {path}"
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"{label}: invalid JSON: {exc}"


def _summary_line(data: Any) -> str:
    if not isinstance(data, dict):
        return "0 claims, 0 runs, 0 sources, 0 relationships"
    counts = {}
    for key in ("claims", "runs", "sources", "relationships"):
        value = data.get(key)
        counts[key] = len(value) if isinstance(value, list) else 0
    return (
        f"{counts['claims']} claims, {counts['runs']} runs, "
        f"{counts['sources']} sources, {counts['relationships']} relationships"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate an evidence graph JSON file."
    )
    parser.add_argument("entities", help="Path to entities.json")
    parser.add_argument(
        "--root",
        default=None,
        help="Root directory for checking local doc_ref and path values",
    )
    parser.add_argument(
        "--threads",
        default=None,
        help="Path to threads.json whose references must resolve",
    )
    args = parser.parse_args(argv)

    entities_path = Path(args.entities)
    data, read_error = _read_json(entities_path, "entities")
    if read_error is not None:
        print(read_error)
        return 2

    threads_data = None
    if args.threads:
        threads_data, thread_error = _read_json(Path(args.threads), "threads")
        if thread_error is not None:
            print(thread_error)
            return 2

    root_path = Path(args.root) if args.root else None
    errors = validate_graph(data, root=root_path, threads_data=threads_data)
    if errors:
        for error in errors:
            print(f"ERROR {error}")
        return 1
    print(f"VALID: {_summary_line(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
