#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
SKILLS_ROOT = WORKSPACE_ROOT / "skills"
RUNS_ROOT_DEFAULT = WORKSPACE_ROOT / "runs"

BO_OPTIMIZER_SCRIPTS = SKILLS_ROOT / "bo-optimizer" / "scripts"
BO_OPTIMIZER_KB = SKILLS_ROOT / "bo-optimizer" / "KB"

if str(BO_OPTIMIZER_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BO_OPTIMIZER_SCRIPTS))

from result_feedback_core import append_history, write_json as write_feedback_json

ATA_REACTION_COLUMNS = [
    "metal_salt_1",
    "metal_salt_2",
    "chiral_amine",
    "molecular_sieve",
    "solvent",
]
TARGET_PEAKS_DEFAULT = ["C8Allene1", "C8Alene2"]

VALID_SELECTION_MODES = {"max", "prefer-first", "sum"}
ROUND_SUBDIRS = [
    "planning/experiment_plans",
    "execution/step_json/single_plan_step_json",
    "execution/resources",
    "execution/protocol",
    "execution/submission",
    "results",
    "bo",
]


class NextRoundOptimizerError(Exception):
    """Raised when ATA next-round optimization fails."""


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def parse_float_or_none(value: Any) -> Optional[float]:
    text = clean_text(value)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def experiment_dir(runs_root: Path, experiment_id: str) -> Path:
    return runs_root / experiment_id


def round_dir(exp_dir: Path, round_id: int) -> Path:
    return exp_dir / "rounds" / f"round_{round_id:03d}"


def round_key(round_id: int) -> str:
    return f"round_{round_id:03d}"


def default_manifest_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "execution" / "submission" / "round_manifest.json"


def canonical_report_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "results" / "analysis_report.pdf"


def default_parsed_report_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "results" / "report_parsed.json"


def default_raw_results_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "results" / "results_raw.csv"


def default_normalized_results_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "results" / "results_normalized.csv"


def default_round_summary_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "results" / "round_summary.json"


def default_bo_history_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "bo" / "bo_history.csv"


def default_next_recommendations_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "bo" / "next_recommendations.csv"


def default_optimizer_summary_path(exp_dir: Path, round_id: int) -> Path:
    return round_dir(exp_dir, round_id) / "bo" / "optimization_summary.json"


def next_round_planning_recommendations_path(exp_dir: Path, next_round_id: int) -> Path:
    return round_dir(exp_dir, next_round_id) / "planning" / "recommendations.csv"


def default_history_path(exp_dir: Path, round_id: int) -> Path:
    if round_id > 1:
        previous = default_bo_history_path(exp_dir, round_id - 1)
        if previous.exists():
            return previous
    seed = exp_dir / "context" / "bo_seed" / "manual_conditions_round0.csv"
    if seed.exists():
        return seed
    raise NextRoundOptimizerError(
        "Could not resolve previous BO history. Expected either the previous round bo_history.csv "
        "or context/bo_seed/manual_conditions_round0.csv."
    )


def default_descriptors_dir(exp_dir: Path) -> Path:
    desc = exp_dir / "context" / "bo_seed" / "descriptors"
    if desc.exists():
        return desc
    kb_desc = BO_OPTIMIZER_KB / "descriptors"
    if kb_desc.exists():
        return kb_desc
    raise NextRoundOptimizerError("Could not resolve ATA descriptors directory.")


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv_rows(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: "" if row.get(key) is None else row.get(key) for key in fieldnames})


def append_event(exp_dir: Path, event_type: str, payload: Dict[str, Any]) -> None:
    event_path = exp_dir / "event_log.jsonl"
    with event_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"timestamp": now_iso(), "event_type": event_type, "payload": payload}, ensure_ascii=False) + "\n")


def add_artifact(container: Dict[str, Any], kind: str, relpath: str) -> None:
    artifacts = container.setdefault("artifacts", {})
    values = artifacts.setdefault(kind, [])
    if relpath not in values:
        values.append(relpath)


def update_index(runs_root: Path, experiment_data: Dict[str, Any], status_data: Dict[str, Any]) -> None:
    index_path = runs_root / "index.json"
    if not index_path.exists():
        return
    index_data = load_json(index_path)
    summary = {
        "experiment_id": experiment_data["experiment_id"],
        "experiment_name": experiment_data["experiment_name"],
        "created_at": experiment_data["created_at"],
        "updated_at": experiment_data["updated_at"],
        "status": status_data["status"],
        "current_round": status_data["current_round"],
        "reaction_type": experiment_data.get("reaction_type"),
    }
    experiments = index_data.setdefault("experiments", [])
    for idx, item in enumerate(experiments):
        if item.get("experiment_id") == experiment_data["experiment_id"]:
            experiments[idx] = summary
            break
    else:
        experiments.append(summary)
    index_data["updated_at"] = now_iso()
    index_data["experiments"] = sorted(
        experiments,
        key=lambda item: item.get("created_at", ""),
        reverse=True,
    )
    write_json(index_path, index_data)


def ensure_experiment_context(runs_root: Path, experiment_id: str, round_id: int) -> Tuple[Path, Path, Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    exp_dir = experiment_dir(runs_root, experiment_id)
    if not exp_dir.exists():
        raise NextRoundOptimizerError(f"Experiment not found: {experiment_id}")
    current_round_dir = round_dir(exp_dir, round_id)
    if not current_round_dir.exists():
        raise NextRoundOptimizerError(f"Round not found: {round_key(round_id)}")

    experiment_data = load_json(exp_dir / "experiment.json")
    status_data = load_json(exp_dir / "status.json")
    round_json_path = current_round_dir / "round.json"
    if not round_json_path.exists():
        raise NextRoundOptimizerError(f"Missing round.json for {round_key(round_id)}")
    round_data = load_json(round_json_path)
    return exp_dir, current_round_dir, experiment_data, status_data, round_data


def create_round_if_missing(exp_dir: Path, round_id: int) -> Dict[str, Any]:
    rd = round_dir(exp_dir, round_id)
    for rel in ROUND_SUBDIRS:
        ensure_dir(rd / rel)
    round_json_path = rd / "round.json"
    if round_json_path.exists():
        return load_json(round_json_path)

    round_data = {
        "version": 1,
        "round_id": round_id,
        "round_key": round_key(round_id),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "status": "initialized",
        "awaiting_confirmation": None,
        "task_id": None,
        "notes": "",
        "artifacts": {},
    }
    write_json(round_json_path, round_data)
    return round_data


def save_round(exp_dir: Path, round_id: int, round_data: Dict[str, Any]) -> None:
    round_data["updated_at"] = now_iso()
    write_json(round_dir(exp_dir, round_id) / "round.json", round_data)


def save_experiment_state(
    runs_root: Path,
    exp_dir: Path,
    experiment_data: Dict[str, Any],
    status_data: Dict[str, Any],
) -> None:
    experiment_data["updated_at"] = now_iso()
    status_data["updated_at"] = now_iso()
    write_json(exp_dir / "experiment.json", experiment_data)
    write_json(exp_dir / "status.json", status_data)
    update_index(runs_root, experiment_data, status_data)


def stage_report_file(exp_dir: Path, round_id: int, report_file: Optional[str]) -> Path:
    canonical = canonical_report_path(exp_dir, round_id)
    ensure_dir(canonical.parent)
    if report_file:
        src = Path(report_file).resolve()
        if not src.exists():
            raise NextRoundOptimizerError(f"Report file not found: {src}")
        shutil.copy2(src, canonical)
        return canonical

    if canonical.exists():
        return canonical

    pdfs = sorted((round_dir(exp_dir, round_id) / "results").glob("*.pdf"))
    if len(pdfs) == 1:
        shutil.copy2(pdfs[0], canonical)
        return canonical
    if not pdfs:
        raise NextRoundOptimizerError(
            f"No report PDF found for {round_key(round_id)}. Upload the file to {canonical} "
            "or pass --report-file."
        )
    raise NextRoundOptimizerError(
        f"Multiple PDF files found in {canonical.parent}. Please choose one explicitly with --report-file."
    )


def parse_pdf_text(pdf_path: Path) -> str:
    cmd = shutil.which("pdftotext")
    if not cmd:
        raise NextRoundOptimizerError("pdftotext is required to parse ATA report PDFs.")
    try:
        return subprocess.check_output([cmd, "-layout", str(pdf_path), "-"], text=True)
    except subprocess.CalledProcessError as exc:
        raise NextRoundOptimizerError(f"Failed to extract text from PDF: {pdf_path}") from exc


def parse_peak_row(line: str) -> Optional[Dict[str, Any]]:
    tokens = line.split()
    if len(tokens) < 3:
        return None
    if not tokens[0].isdigit():
        return None
    peak_name = tokens[1]
    if peak_name not in {"STD", "C8Allene1", "C8Alene2"}:
        return None

    rt = parse_float_or_none(tokens[2])
    values = tokens[3:]
    units = ""
    if values and values[-1].lower() == "yield":
        units = "yield"
        values = values[:-1]

    parsed: Dict[str, Any] = {
        "peak_name": peak_name,
        "rt": rt,
        "area": parse_float_or_none(values[0]) if len(values) >= 1 else None,
        "percent_area": parse_float_or_none(values[1]) if len(values) >= 2 else None,
        "height": parse_float_or_none(values[2]) if len(values) >= 3 else None,
        "amount": parse_float_or_none(values[3]) if len(values) >= 4 else None,
        "units": units,
    }
    return parsed


def parse_sample_name(page_text: str) -> str:
    match = re.search(r"Sample Name:\s*(.*?)\s{2,}Acquired By:", page_text, flags=re.S)
    if not match:
        raise NextRoundOptimizerError("Failed to parse Sample Name from report page.")
    return clean_text(match.group(1))


def parse_vial(page_text: str) -> str:
    match = re.search(r"Vial:\s*(.*?)\s{2,}Acq\.", page_text, flags=re.S)
    if not match:
        raise NextRoundOptimizerError("Failed to parse Vial from report page.")
    return clean_text(match.group(1))


def sample_sort_key(sample_name: str) -> Tuple[int, str]:
    match = re.search(r"(\d+)\s*$", sample_name)
    if match:
        return int(match.group(1)), sample_name
    return 10**9, sample_name


def build_peak_summary(peaks: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {peak["peak_name"]: peak for peak in peaks}


def select_yield_from_peaks(
    peak_map: Dict[str, Dict[str, Any]],
    target_peaks: List[str],
    selection_mode: str,
) -> Tuple[str, Optional[float], str, str]:
    measured: List[Tuple[str, float]] = []
    for peak_name in target_peaks:
        peak = peak_map.get(peak_name)
        if not peak:
            continue
        amount = peak.get("amount")
        if amount is not None:
            measured.append((peak_name, float(amount)))

    if not measured:
        return "invalid", None, "", "no quantified product peak"

    if selection_mode == "prefer-first":
        selected_peak, selected_yield = measured[0]
    elif selection_mode == "sum":
        selected_peak = "+".join(name for name, _ in measured)
        selected_yield = sum(value for _, value in measured)
    else:
        selected_peak, selected_yield = max(measured, key=lambda item: item[1])

    details = ", ".join(f"{name}={value:.3f}" for name, value in measured)
    return "success", selected_yield, selected_peak, f"selected_peak={selected_peak}; peaks: {details}"


def parse_report(
    pdf_path: Path,
    target_peaks: List[str],
    selection_mode: str,
) -> List[Dict[str, Any]]:
    text = parse_pdf_text(pdf_path)
    pages = [chunk for chunk in re.split(r"\f", text) if "Sample Name:" in chunk]
    if not pages:
        raise NextRoundOptimizerError("No sample pages found in report PDF.")

    parsed_samples: List[Dict[str, Any]] = []
    for page_index, page_text in enumerate(pages, start=1):
        sample_name = parse_sample_name(page_text)
        vial = parse_vial(page_text)
        peaks: List[Dict[str, Any]] = []
        for line in page_text.splitlines():
            peak = parse_peak_row(line)
            if peak is not None:
                peaks.append(peak)
        peak_map = build_peak_summary(peaks)
        status, selected_yield, selected_peak, comment = select_yield_from_peaks(
            peak_map,
            target_peaks=target_peaks,
            selection_mode=selection_mode,
        )
        parsed_samples.append(
            {
                "page_index": page_index,
                "sample_name": sample_name,
                "sample_order": sample_sort_key(sample_name)[0],
                "vial": vial,
                "peaks": peak_map,
                "status": status,
                "yield": selected_yield,
                "selected_peak": selected_peak,
                "comment": comment,
            }
        )

    parsed_samples.sort(key=lambda item: (item["sample_order"], item["sample_name"]))
    return parsed_samples


def parse_manifest_payload(path: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]], int]:
    payload = load_json(path)
    if not isinstance(payload, dict):
        raise NextRoundOptimizerError("round_manifest.json must be a JSON object.")
    records = payload.get("records")
    if not isinstance(records, list) or not records:
        raise NextRoundOptimizerError("round_manifest.json must contain a non-empty records list.")
    round_id = int(payload.get("round_id") or 1)
    return payload, records, round_id


def match_report_to_manifest(
    manifest_records: List[Dict[str, Any]],
    parsed_samples: List[Dict[str, Any]],
    *,
    allow_order_match: bool,
) -> Tuple[List[Tuple[Dict[str, Any], Dict[str, Any]]], str]:
    manifest_has_explicit = any(clean_text(rec.get("sample_name")) or clean_text(rec.get("vial")) for rec in manifest_records)

    if manifest_has_explicit:
        by_sample = {}
        by_vial = {}
        for record in manifest_records:
            sample_name = clean_text(record.get("sample_name"))
            vial = clean_text(record.get("vial"))
            if sample_name:
                by_sample[sample_name] = record
            if vial:
                by_vial[vial] = record

        matches: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for sample in parsed_samples:
            sample_name = clean_text(sample["sample_name"])
            vial = clean_text(sample["vial"])
            record = by_sample.get(sample_name) or by_vial.get(vial)
            if record is None:
                raise NextRoundOptimizerError(
                    f"Failed to match sample {sample_name!r} / vial {vial!r} to round manifest."
                )
            matches.append((record, sample))
        return matches, "explicit"

    if not allow_order_match:
        raise NextRoundOptimizerError(
            "round_manifest.json does not contain sample_name or vial, and order matching is disabled."
        )
    if len(manifest_records) != len(parsed_samples):
        raise NextRoundOptimizerError(
            "Cannot order-match report to manifest because the record counts differ: "
            f"manifest={len(manifest_records)} report={len(parsed_samples)}."
        )

    matches = list(zip(manifest_records, parsed_samples))
    for record, sample in matches:
        record["sample_name"] = sample["sample_name"]
        record["vial"] = sample["vial"]
    return matches, "order"


def build_results_raw_rows(matches: List[Tuple[Dict[str, Any], Dict[str, Any]]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for manifest_record, sample in matches:
        peaks = sample.get("peaks", {})
        std_peak = peaks.get("STD") or {}
        peak1 = peaks.get("C8Allene1") or {}
        peak2 = peaks.get("C8Alene2") or {}
        rows.append(
            {
                "sample_name": sample["sample_name"],
                "vial": sample["vial"],
                "layout_code": manifest_record.get("layout_code", ""),
                "condition_id": manifest_record.get("condition_id", ""),
                "status": sample["status"],
                "yield": sample["yield"],
                "selected_peak": sample["selected_peak"],
                "peak_std_amount": std_peak.get("amount"),
                "peak_c8allene1_amount": peak1.get("amount"),
                "peak_c8alene2_amount": peak2.get("amount"),
                "comment": sample["comment"],
            }
        )
    return rows


def write_report_outputs(
    parsed_report_path: Path,
    raw_results_path: Path,
    parsed_samples: List[Dict[str, Any]],
    raw_rows: List[Dict[str, Any]],
    mapping_mode: str,
) -> None:
    report_payload = {
        "sample_count": len(parsed_samples),
        "mapping_mode": mapping_mode,
        "generated_at": now_iso(),
        "samples": parsed_samples,
    }
    write_json(parsed_report_path, report_payload)
    write_csv_rows(
        raw_results_path,
        [
            "sample_name",
            "vial",
            "layout_code",
            "condition_id",
            "status",
            "yield",
            "selected_peak",
            "peak_std_amount",
            "peak_c8allene1_amount",
            "peak_c8alene2_amount",
            "comment",
        ],
        raw_rows,
    )


def append_bo_history(
    manifest_path: Path,
    raw_results_path: Path,
    history_csv_path: Path,
    normalized_output_path: Path,
    bo_history_output_path: Path,
    round_summary_output_path: Path,
    round_id: int,
    batch_id: Optional[int] = None,
) -> Dict[str, Any]:
    try:
        return append_history(
            manifest_path=manifest_path,
            results_path=raw_results_path,
            history_path=history_csv_path,
            normalized_output_path=normalized_output_path,
            bo_history_output_path=bo_history_output_path,
            round_summary_output_path=round_summary_output_path,
            round_id=round_id,
            batch_id=batch_id,
            required_reaction_columns=ATA_REACTION_COLUMNS,
            extra_normalized_columns=[
                "selected_peak",
                "peak_std_amount",
                "peak_c8allene1_amount",
                "peak_c8alene2_amount",
            ],
        )
    except Exception as exc:
        raise NextRoundOptimizerError(str(exc)) from exc


def run_next_round_bo(
    bo_history_path: Path,
    descriptors_dir: Path,
    current_round_dir: Path,
    next_recommendations_path: Path,
    reaction_columns: List[str],
) -> Path:
    try:
        import run_bo_next_round_custom as ata_bo
    except ModuleNotFoundError as exc:
        raise NextRoundOptimizerError(
            "ATA BO optimizer dependencies are missing. Ensure summit and related BO dependencies are installed."
        ) from exc

    return ata_bo.run_bo_from_table(
        bo_table_path=bo_history_path,
        round_dir=current_round_dir / "bo",
        descriptors_dir=descriptors_dir,
        output_path=next_recommendations_path,
        batch_size=10,
        seed=1216,
        init_sampling_method="LHS",
        reaction_columns=reaction_columns,
    )


def update_manifest_if_needed(manifest_path: Path, manifest_payload: Dict[str, Any], mapping_mode: str) -> None:
    if mapping_mode == "order":
        manifest_payload["updated_at"] = now_iso()
        write_json(manifest_path, manifest_payload)


def update_run_state(
    runs_root: Path,
    exp_dir: Path,
    experiment_data: Dict[str, Any],
    status_data: Dict[str, Any],
    current_round_id: int,
    current_round_data: Dict[str, Any],
    next_round_id: int,
    next_round_data: Dict[str, Any],
    report_relpath: str,
) -> None:
    add_artifact(current_round_data, "analysis_report_pdf", report_relpath)
    add_artifact(current_round_data, "report_parsed_json", "results/report_parsed.json")
    add_artifact(current_round_data, "results_raw_csv", "results/results_raw.csv")
    add_artifact(current_round_data, "results_normalized_csv", "results/results_normalized.csv")
    add_artifact(current_round_data, "round_summary_json", "results/round_summary.json")
    add_artifact(current_round_data, "bo_history_csv", "bo/bo_history.csv")
    add_artifact(current_round_data, "next_recommendations_csv", "bo/next_recommendations.csv")
    add_artifact(current_round_data, "optimizer_summary_json", "bo/optimization_summary.json")

    current_round_data["status"] = "bo_updated"
    current_round_data["awaiting_confirmation"] = None
    save_round(exp_dir, current_round_id, current_round_data)

    add_artifact(next_round_data, "recommendations_csv", "planning/recommendations.csv")
    next_round_data["status"] = "recommendations_ready"
    next_round_data["awaiting_confirmation"] = "recommendations"
    save_round(exp_dir, next_round_id, next_round_data)

    experiment_data["current_round"] = next_round_id
    experiment_data["status"] = "recommendations_ready"
    status_data["current_round"] = next_round_id
    status_data["status"] = "recommendations_ready"
    status_data["awaiting_confirmation"] = "recommendations"
    status_data["last_artifact"] = {
        "kind": "recommendations_csv",
        "path": f"rounds/{round_key(next_round_id)}/planning/recommendations.csv",
        "scope": "round",
        "round_id": next_round_id,
    }
    save_experiment_state(runs_root, exp_dir, experiment_data, status_data)


def prepare_report_path_command(args: argparse.Namespace) -> int:
    runs_root = Path(args.runs_root).resolve()
    exp_dir = experiment_dir(runs_root, args.experiment_id)
    if not exp_dir.exists():
        raise NextRoundOptimizerError(f"Experiment not found: {args.experiment_id}")
    target = canonical_report_path(exp_dir, args.round_id)
    ensure_dir(target.parent)
    if args.report_file:
        staged = stage_report_file(exp_dir, args.round_id, args.report_file)
        print(json.dumps({"report_path": str(staged)}, ensure_ascii=False, indent=2))
        return 0
    print(json.dumps({"report_path": str(target)}, ensure_ascii=False, indent=2))
    return 0


def parse_report_command(args: argparse.Namespace) -> int:
    if args.selection_mode not in VALID_SELECTION_MODES:
        raise NextRoundOptimizerError(f"Unsupported selection mode: {args.selection_mode}")
    report_path = Path(args.report_file).resolve()
    if not report_path.exists():
        raise NextRoundOptimizerError(f"Report file not found: {report_path}")
    output_dir = Path(args.output_dir).resolve() if args.output_dir else report_path.parent
    parsed_report_path = output_dir / "report_parsed.json"
    raw_results_path = output_dir / "results_raw.csv"
    parsed_samples = parse_report(report_path, args.target_peaks, args.selection_mode)
    raw_rows = [
        {
            "sample_name": sample["sample_name"],
            "vial": sample["vial"],
            "layout_code": "",
            "condition_id": "",
            "status": sample["status"],
            "yield": sample["yield"],
            "selected_peak": sample["selected_peak"],
            "peak_std_amount": (sample["peaks"].get("STD") or {}).get("amount"),
            "peak_c8allene1_amount": (sample["peaks"].get("C8Allene1") or {}).get("amount"),
            "peak_c8alene2_amount": (sample["peaks"].get("C8Alene2") or {}).get("amount"),
            "comment": sample["comment"],
        }
        for sample in parsed_samples
    ]
    write_report_outputs(parsed_report_path, raw_results_path, parsed_samples, raw_rows, mapping_mode="report-only")
    print(
        json.dumps(
            {
                "parsed_report": str(parsed_report_path),
                "results_raw": str(raw_results_path),
                "sample_count": len(parsed_samples),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def run_command(args: argparse.Namespace) -> int:
    if args.selection_mode not in VALID_SELECTION_MODES:
        raise NextRoundOptimizerError(f"Unsupported selection mode: {args.selection_mode}")

    runs_root = Path(args.runs_root).resolve()
    exp_dir, current_round_dir, experiment_data, status_data, current_round_data = ensure_experiment_context(
        runs_root,
        args.experiment_id,
        args.round_id,
    )
    report_path = stage_report_file(exp_dir, args.round_id, args.report_file)
    manifest_path = Path(args.manifest).resolve() if args.manifest else default_manifest_path(exp_dir, args.round_id)
    if not manifest_path.exists():
        raise NextRoundOptimizerError(f"Round manifest not found: {manifest_path}")

    history_csv_path = Path(args.history_csv).resolve() if args.history_csv else default_history_path(exp_dir, args.round_id)
    descriptors_dir = Path(args.descriptors_dir).resolve() if args.descriptors_dir else default_descriptors_dir(exp_dir)
    reaction_columns = list(args.reaction_columns)

    manifest_payload, manifest_records, manifest_round_id = parse_manifest_payload(manifest_path)
    parsed_samples = parse_report(report_path, args.target_peaks, args.selection_mode)
    matches, mapping_mode = match_report_to_manifest(
        manifest_records,
        parsed_samples,
        allow_order_match=not args.disable_order_match,
    )
    update_manifest_if_needed(manifest_path, manifest_payload, mapping_mode)

    parsed_report_path = default_parsed_report_path(exp_dir, args.round_id)
    raw_results_path = default_raw_results_path(exp_dir, args.round_id)
    raw_rows = build_results_raw_rows(matches)
    write_report_outputs(parsed_report_path, raw_results_path, parsed_samples, raw_rows, mapping_mode)

    normalized_output_path = default_normalized_results_path(exp_dir, args.round_id)
    bo_history_output_path = default_bo_history_path(exp_dir, args.round_id)
    round_summary_output_path = default_round_summary_path(exp_dir, args.round_id)
    bo_feedback = append_bo_history(
        manifest_path=manifest_path,
        raw_results_path=raw_results_path,
        history_csv_path=history_csv_path,
        normalized_output_path=normalized_output_path,
        bo_history_output_path=bo_history_output_path,
        round_summary_output_path=round_summary_output_path,
        round_id=args.round_id or manifest_round_id,
        batch_id=args.batch_id,
    )

    next_recommendations_path = default_next_recommendations_path(exp_dir, args.round_id)
    run_next_round_bo(
        bo_history_path=bo_history_output_path,
        descriptors_dir=descriptors_dir,
        current_round_dir=current_round_dir,
        next_recommendations_path=next_recommendations_path,
        reaction_columns=reaction_columns,
    )

    next_round_id = args.next_round_id if args.next_round_id is not None else args.round_id + 1
    next_round_data = create_round_if_missing(exp_dir, next_round_id)
    next_round_recommendations_path = next_round_planning_recommendations_path(exp_dir, next_round_id)
    ensure_dir(next_round_recommendations_path.parent)
    shutil.copy2(next_recommendations_path, next_round_recommendations_path)

    optimization_summary = {
        "experiment_id": args.experiment_id,
        "current_round_id": args.round_id,
        "next_round_id": next_round_id,
        "mapping_mode": mapping_mode,
        "report_path": str(report_path),
        "manifest_path": str(manifest_path),
        "history_csv": str(history_csv_path),
        "descriptors_dir": str(descriptors_dir),
        "reaction_columns": reaction_columns,
        "results_raw": str(raw_results_path),
        "normalized_results": str(normalized_output_path),
        "bo_history": str(bo_history_output_path),
        "next_recommendations_current_round": str(next_recommendations_path),
        "next_recommendations_next_round": str(next_round_recommendations_path),
        "bo_feedback_summary": bo_feedback["summary"],
        "generated_at": now_iso(),
    }
    write_json(default_optimizer_summary_path(exp_dir, args.round_id), optimization_summary)

    update_run_state(
        runs_root,
        exp_dir,
        experiment_data,
        status_data,
        args.round_id,
        current_round_data,
        next_round_id,
        next_round_data,
        report_relpath="results/analysis_report.pdf",
    )
    append_event(
        exp_dir,
        "next_round_optimizer_completed",
        {
            "current_round_id": args.round_id,
            "next_round_id": next_round_id,
            "report_path": str(report_path),
            "results_raw": str(raw_results_path),
            "bo_history": str(bo_history_output_path),
            "next_recommendations": str(next_round_recommendations_path),
        },
    )
    print(json.dumps(optimization_summary, ensure_ascii=False, indent=2))
    return 0


def feedback_from_csv_command(args: argparse.Namespace) -> int:
    runs_root = Path(args.runs_root).resolve()
    exp_dir, _current_round_dir, experiment_data, status_data, current_round_data = ensure_experiment_context(
        runs_root,
        args.experiment_id,
        args.round_id,
    )
    manifest_path = Path(args.manifest).resolve() if args.manifest else default_manifest_path(exp_dir, args.round_id)
    if not manifest_path.exists():
        raise NextRoundOptimizerError(f"Round manifest not found: {manifest_path}")

    results_csv_path = Path(args.results_csv).resolve()
    if not results_csv_path.exists():
        raise NextRoundOptimizerError(f"Results CSV not found: {results_csv_path}")

    history_csv_path = Path(args.history_csv).resolve() if args.history_csv else default_history_path(exp_dir, args.round_id)
    normalized_output_path = default_normalized_results_path(exp_dir, args.round_id)
    bo_history_output_path = default_bo_history_path(exp_dir, args.round_id)
    round_summary_output_path = default_round_summary_path(exp_dir, args.round_id)
    feedback = append_bo_history(
        manifest_path=manifest_path,
        raw_results_path=results_csv_path,
        history_csv_path=history_csv_path,
        normalized_output_path=normalized_output_path,
        bo_history_output_path=bo_history_output_path,
        round_summary_output_path=round_summary_output_path,
        round_id=args.round_id,
        batch_id=args.batch_id,
    )

    add_artifact(current_round_data, "results_raw_csv", "results/results_raw.csv")
    add_artifact(current_round_data, "results_normalized_csv", "results/results_normalized.csv")
    add_artifact(current_round_data, "round_summary_json", "results/round_summary.json")
    add_artifact(current_round_data, "bo_history_csv", "bo/bo_history.csv")
    current_round_data["status"] = "results_ingested"
    save_round(exp_dir, args.round_id, current_round_data)

    experiment_data["status"] = "results_ingested"
    status_data["status"] = "results_ingested"
    save_experiment_state(runs_root, exp_dir, experiment_data, status_data)
    append_event(
        exp_dir,
        "feedback_from_csv_completed",
        {
            "round_id": args.round_id,
            "results_csv": str(results_csv_path),
            "bo_history": str(bo_history_output_path),
        },
    )
    print(json.dumps(feedback["summary"], ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Parse ATA result reports and optimize the next round.")
    parser.add_argument("--runs-root", default=str(RUNS_ROOT_DEFAULT), help="Runs root directory.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare_parser = subparsers.add_parser("prepare-report-path", help="Print or populate the canonical report path.")
    prepare_parser.add_argument("--experiment-id", required=True, help="Experiment id under runs/.")
    prepare_parser.add_argument("--round-id", type=int, required=True, help="Round number, e.g. 1 for round_001.")
    prepare_parser.add_argument("--report-file", default="", help="Optional PDF path to copy into the canonical location.")
    prepare_parser.set_defaults(func=prepare_report_path_command)

    parse_parser = subparsers.add_parser("parse-report", help="Parse an ATA PDF report without touching runs/.")
    parse_parser.add_argument("--report-file", required=True, help="ATA HPLC summary PDF.")
    parse_parser.add_argument("--output-dir", default="", help="Output directory for report_parsed.json and results_raw.csv.")
    parse_parser.add_argument("--selection-mode", default="max", choices=sorted(VALID_SELECTION_MODES))
    parse_parser.add_argument("--target-peaks", nargs="+", default=list(TARGET_PEAKS_DEFAULT))
    parse_parser.set_defaults(func=parse_report_command)

    run_parser = subparsers.add_parser("run", help="Run ATA report parsing, BO feedback, and next-round optimization.")
    run_parser.add_argument("--experiment-id", required=True, help="Experiment id under runs/.")
    run_parser.add_argument("--round-id", type=int, required=True, help="Current round number, e.g. 1 for round_001.")
    run_parser.add_argument("--report-file", default="", help="Optional ATA PDF report path to stage into the round directory.")
    run_parser.add_argument("--manifest", default="", help="Optional override for round_manifest.json.")
    run_parser.add_argument("--history-csv", default="", help="Optional override for previous BO history CSV.")
    run_parser.add_argument("--descriptors-dir", default="", help="Optional override for ATA descriptor directory.")
    run_parser.add_argument("--next-round-id", type=int, default=None, help="Explicit next round id. Defaults to current round + 1.")
    run_parser.add_argument("--batch-id", type=int, default=None, help="Optional BO batch id override.")
    run_parser.add_argument("--selection-mode", default="max", choices=sorted(VALID_SELECTION_MODES))
    run_parser.add_argument("--target-peaks", nargs="+", default=list(TARGET_PEAKS_DEFAULT))
    run_parser.add_argument(
        "--reaction-columns",
        nargs="+",
        default=list(ATA_REACTION_COLUMNS),
        help="ATA categorical columns used by the custom BO optimizer.",
    )
    run_parser.add_argument(
        "--disable-order-match",
        action="store_true",
        help="Disable fallback order matching when the manifest does not contain sample_name or vial.",
    )
    run_parser.set_defaults(func=run_command)

    csv_parser = subparsers.add_parser("feedback-from-csv", help="Append BO history from a prepared results CSV.")
    csv_parser.add_argument("--experiment-id", required=True, help="Experiment id under runs/.")
    csv_parser.add_argument("--round-id", type=int, required=True, help="Current round number, e.g. 1 for round_001.")
    csv_parser.add_argument("--results-csv", required=True, help="Prepared results CSV to ingest.")
    csv_parser.add_argument("--manifest", default="", help="Optional override for round_manifest.json.")
    csv_parser.add_argument("--history-csv", default="", help="Optional override for previous BO history CSV.")
    csv_parser.add_argument("--batch-id", type=int, default=None, help="Optional BO batch id override.")
    csv_parser.set_defaults(func=feedback_from_csv_command)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
