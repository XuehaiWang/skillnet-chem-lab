#!/usr/bin/env python3

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


DEFAULT_STATUS = "success"
DEFAULT_NONE_TOKEN = "none"
SYSTEM_COLUMNS = {"batch_id", "yield", "select_tag"}


class ResultFeedbackError(Exception):
    """Raised when result normalization or BO history update fails."""


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [dict(row) for row in reader]


def normalize_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value)


def write_csv_rows(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: normalize_cell(row.get(key)) for key in fieldnames})


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def parse_float(value: Any) -> Optional[float]:
    text = clean_text(value)
    if not text:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise ResultFeedbackError(f"Unable to parse float value: {text}") from exc


def parse_manifest(path: Path) -> Tuple[int, List[Dict[str, Any]]]:
    payload = read_json(path)
    if isinstance(payload, dict):
        round_id = payload.get("round_id")
        records = payload.get("records")
    elif isinstance(payload, list):
        round_id = None
        records = payload
    else:
        raise ResultFeedbackError(f"Unsupported manifest format: {path}")

    if not isinstance(records, list) or not records:
        raise ResultFeedbackError(f"Manifest must contain a non-empty records list: {path}")

    validated: List[Dict[str, Any]] = []
    for idx, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise ResultFeedbackError(f"Manifest record #{idx} is not an object.")
        if not clean_text(record.get("layout_code")) and not clean_text(record.get("condition_id")):
            raise ResultFeedbackError(f"Manifest record #{idx} must contain layout_code or condition_id.")
        validated.append(record)

    resolved_round_id = int(round_id) if round_id is not None else 1
    return resolved_round_id, validated


def deduplicate(rows: List[Dict[str, Any]], keys: Iterable[str], row_label: str) -> Dict[Tuple[str, ...], Dict[str, Any]]:
    index: Dict[Tuple[str, ...], Dict[str, Any]] = {}
    for row in rows:
        key = tuple(clean_text(row.get(name)) for name in keys)
        if any(key):
            if key in index:
                raise ResultFeedbackError(f"Duplicate {row_label} key detected: {key}")
            index[key] = row
    return index


def infer_reaction_columns(history_fieldnames: List[str]) -> List[str]:
    columns = [name for name in history_fieldnames if name not in SYSTEM_COLUMNS]
    if not columns:
        raise ResultFeedbackError("Failed to infer reaction columns from history CSV.")
    return columns


def normalize_result_record(manifest_row: Dict[str, Any], result_row: Dict[str, Any]) -> Dict[str, Any]:
    status = clean_text(result_row.get("status")).lower() or DEFAULT_STATUS
    if status not in {"success", "failed", "invalid"}:
        raise ResultFeedbackError(f"Unsupported result status: {status}")

    raw_yield = result_row.get("yield")
    yield_value = parse_float(raw_yield) if clean_text(raw_yield) else None
    if status == "failed" and yield_value is None:
        yield_value = 0.0
    if status == "success" and yield_value is None:
        raise ResultFeedbackError(
            f"Result for {clean_text(manifest_row.get('layout_code')) or clean_text(manifest_row.get('condition_id'))} "
            "is marked success but yield is empty."
        )

    select_tag = status in {"success", "failed"} and yield_value is not None

    merged = dict(manifest_row)
    merged.update(result_row)
    merged["status"] = status
    merged["yield"] = yield_value
    merged["select_tag"] = select_tag
    merged["ee"] = clean_text(result_row.get("ee"))
    merged["comment"] = clean_text(result_row.get("comment"))
    return merged


def join_manifest_and_results(
    manifest_rows: List[Dict[str, Any]],
    result_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    by_layout = deduplicate(manifest_rows, ["layout_code"], "manifest")
    by_condition = deduplicate(manifest_rows, ["condition_id"], "manifest")

    seen_targets: set[Tuple[str, str]] = set()
    normalized: List[Dict[str, Any]] = []

    for result in result_rows:
        layout_code = clean_text(result.get("layout_code"))
        condition_id = clean_text(result.get("condition_id"))
        manifest_row = None
        if layout_code:
            manifest_row = by_layout.get((layout_code,))
        if manifest_row is None and condition_id:
            manifest_row = by_condition.get((condition_id,))
        if manifest_row is None:
            raise ResultFeedbackError(
                f"Could not match result row to manifest: layout_code={layout_code!r}, condition_id={condition_id!r}"
            )

        target_key = (
            clean_text(manifest_row.get("layout_code")),
            clean_text(manifest_row.get("condition_id")),
        )
        if target_key in seen_targets:
            raise ResultFeedbackError(f"Duplicate result for manifest target: {target_key}")
        seen_targets.add(target_key)
        normalized.append(normalize_result_record(manifest_row, result))

    return normalized


def build_bo_rows(
    normalized_rows: List[Dict[str, Any]],
    reaction_columns: List[str],
    batch_id: int,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for record in normalized_rows:
        row: Dict[str, Any] = {"batch_id": batch_id}
        for column in reaction_columns:
            value = clean_text(record.get(column))
            row[column] = value or DEFAULT_NONE_TOKEN

        yield_value = record.get("yield")
        row["yield"] = "" if yield_value is None else float(yield_value)
        row["select_tag"] = bool(record.get("select_tag", False))
        rows.append(row)
    return rows


def infer_batch_id(history_rows: List[Dict[str, str]], round_id: int, explicit_batch_id: Optional[int]) -> int:
    if explicit_batch_id is not None:
        return explicit_batch_id
    max_batch = -1
    for row in history_rows:
        text = clean_text(row.get("batch_id"))
        if not text:
            continue
        try:
            max_batch = max(max_batch, int(float(text)))
        except ValueError:
            continue
    return max(round_id, max_batch + 1)


def summarize(
    normalized_rows: List[Dict[str, Any]],
    output_paths: Dict[str, str],
    batch_id: int,
    round_id: int,
) -> Dict[str, Any]:
    counts = {"success": 0, "failed": 0, "invalid": 0}
    for row in normalized_rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {
        "round_id": round_id,
        "batch_id": batch_id,
        "record_count": len(normalized_rows),
        "status_counts": counts,
        "outputs": output_paths,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def append_history(
    *,
    manifest_path: Path,
    results_path: Path,
    history_path: Path,
    normalized_output_path: Path,
    bo_history_output_path: Path,
    round_summary_output_path: Path,
    round_id: Optional[int] = None,
    batch_id: Optional[int] = None,
    required_reaction_columns: Optional[List[str]] = None,
    extra_normalized_columns: Optional[List[str]] = None,
) -> Dict[str, Any]:
    round_id_from_manifest, manifest_rows = parse_manifest(manifest_path)
    effective_round_id = round_id or round_id_from_manifest
    result_rows = read_csv_rows(results_path)
    if not result_rows:
        raise ResultFeedbackError(f"Raw results CSV is empty: {results_path}")

    history_rows = read_csv_rows(history_path)
    if not history_rows:
        raise ResultFeedbackError(f"History CSV is empty: {history_path}")
    history_fieldnames = list(history_rows[0].keys())
    reaction_columns = infer_reaction_columns(history_fieldnames)

    if required_reaction_columns:
        missing = [col for col in required_reaction_columns if col not in reaction_columns]
        if missing:
            raise ResultFeedbackError(f"History CSV is missing required reaction columns: {missing}")

    missing_in_manifest = [col for col in reaction_columns if col not in manifest_rows[0]]
    if missing_in_manifest:
        raise ResultFeedbackError(f"Manifest is missing reaction columns required by BO history: {missing_in_manifest}")

    normalized_rows = join_manifest_and_results(manifest_rows, result_rows)
    resolved_batch_id = infer_batch_id(history_rows, effective_round_id, batch_id)
    new_bo_rows = build_bo_rows(normalized_rows, reaction_columns, resolved_batch_id)
    history_plus_new = list(history_rows) + new_bo_rows

    normalized_fieldnames = [
        "sample_name",
        "vial",
        "layout_code",
        "condition_id",
        "task_id",
        *reaction_columns,
        "yield",
        "ee",
        "status",
        "select_tag",
        "comment",
    ]
    if extra_normalized_columns:
        for column in extra_normalized_columns:
            if column not in normalized_fieldnames:
                normalized_fieldnames.append(column)

    write_csv_rows(normalized_output_path, normalized_fieldnames, normalized_rows)
    write_csv_rows(bo_history_output_path, history_fieldnames, history_plus_new)

    summary = summarize(
        normalized_rows,
        {
            "normalized_results": str(normalized_output_path),
            "bo_history": str(bo_history_output_path),
        },
        resolved_batch_id,
        effective_round_id,
    )
    write_json(round_summary_output_path, summary)
    return {
        "summary": summary,
        "reaction_columns": reaction_columns,
        "batch_id": resolved_batch_id,
        "normalized_rows": normalized_rows,
    }
