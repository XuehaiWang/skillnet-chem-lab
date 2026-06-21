#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_RUNS_ROOT = WORKSPACE_ROOT / "runs"

INDEX_TEMPLATE: Dict[str, Any] = {
    "version": 1,
    "updated_at": None,
    "experiments": [],
}

EXPERIMENT_TEMPLATE: Dict[str, Any] = {
    "version": 1,
    "experiment_id": "",
    "experiment_name": "",
    "slug": "",
    "created_at": "",
    "updated_at": "",
    "status": "initialized",
    "current_round": None,
    "reaction_type": None,
    "source": "new",
    "notes": "",
    "artifacts": {},
}

STATUS_TEMPLATE: Dict[str, Any] = {
    "version": 1,
    "experiment_id": "",
    "status": "initialized",
    "current_round": None,
    "awaiting_confirmation": None,
    "last_artifact": None,
    "last_task_id": None,
    "updated_at": "",
}

ROUND_TEMPLATE: Dict[str, Any] = {
    "version": 1,
    "round_id": 0,
    "round_key": "",
    "created_at": "",
    "updated_at": "",
    "status": "initialized",
    "awaiting_confirmation": None,
    "task_id": None,
    "notes": "",
    "artifacts": {},
}

ARTIFACT_RULES: Dict[str, Dict[str, str]] = {
    "constraints_json": {"scope": "experiment", "path": "context/constraints/parsed_constraints.json"},
    "user_request_md": {"scope": "experiment", "path": "context/user_request.md"},
    "literature_pdf": {"scope": "experiment", "path": "context/literature/pdf/"},
    "literature_fact_json": {"scope": "experiment", "path": "context/literature/process/facts_literature.json"},
    "literature_fact_csv": {"scope": "experiment", "path": "context/literature/process/facts_literature.csv"},
    "bo_seed_csv": {"scope": "experiment", "path": "context/bo_seed/manual_conditions_round0.csv"},
    "descriptor_dir": {"scope": "experiment", "path": "context/bo_seed/descriptors/"},
    "recommendations_csv": {"scope": "round", "path": "planning/recommendations.csv"},
    "amounts_csv": {"scope": "round", "path": "planning/amounts.csv"},
    "experiment_steps_md": {"scope": "round", "path": "planning/experiment_steps.md"},
    "experiment_plan_md": {"scope": "round", "path": "planning/experiment_plans/"},
    "single_step_json": {"scope": "round", "path": "execution/step_json/single_plan_step_json/"},
    "multi_step_json": {"scope": "round", "path": "execution/step_json/multi_step.json"},
    "resource_snapshot_json": {"scope": "round", "path": "execution/resources/resource_snapshot.json"},
    "verification_result_json": {"scope": "round", "path": "execution/resources/verification_result.json"},
    "verified_step_json": {"scope": "round", "path": "execution/resources/verified_step_json.json"},
    "protocol_json": {"scope": "round", "path": "execution/protocol/protocol.json"},
    "submit_json": {"scope": "round", "path": "execution/submission/submit.json"},
    "round_manifest_json": {"scope": "round", "path": "execution/submission/round_manifest.json"},
    "analysis_report_pdf": {"scope": "round", "path": "results/analysis_report.pdf"},
    "report_parsed_json": {"scope": "round", "path": "results/report_parsed.json"},
    "results_raw_csv": {"scope": "round", "path": "results/results_raw.csv"},
    "results_normalized_csv": {"scope": "round", "path": "results/results_normalized.csv"},
    "round_summary_json": {"scope": "round", "path": "results/round_summary.json"},
    "bo_history_csv": {"scope": "round", "path": "bo/bo_history.csv"},
    "next_recommendations_csv": {"scope": "round", "path": "bo/next_recommendations.csv"},
    "optimizer_summary_json": {"scope": "round", "path": "bo/optimization_summary.json"},
}

VALID_STATUSES = {
    "initialized",
    "constraints_ready",
    "recommendations_ready",
    "amounts_ready",
    "steps_ready",
    "plans_ready",
    "protocol_ready",
    "submitted",
    "results_pending",
    "results_ingested",
    "bo_updated",
    "completed",
    "failed",
}

VALID_CONFIRMATION_POINTS = {
    "recommendations",
    "amounts",
    "steps",
    "plans",
    "submission",
    "result_feedback",
}


def utc_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def folder_timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def slugify(name: str) -> str:
    normalized = name.strip().lower()
    normalized = re.sub(r"[^a-z0-9]+", "_", normalized)
    normalized = normalized.strip("_")
    return normalized or "experiment"


def deep_copy(template: Dict[str, Any]) -> Dict[str, Any]:
    return deepcopy(template)


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: Path, data: Dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def append_event(experiment_dir: Path, event_type: str, payload: Dict[str, Any]) -> None:
    event_path = experiment_dir / "event_log.jsonl"
    record = {
        "timestamp": utc_now(),
        "event_type": event_type,
        "payload": payload,
    }
    with event_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def runs_root_from_args(args: argparse.Namespace) -> Path:
    return Path(args.runs_root).resolve()


def ensure_index(runs_root: Path) -> Path:
    ensure_dir(runs_root)
    index_path = runs_root / "index.json"
    if not index_path.exists():
        data = deep_copy(INDEX_TEMPLATE)
        data["updated_at"] = utc_now()
        write_json(index_path, data)
    return index_path


def load_index(runs_root: Path) -> Dict[str, Any]:
    return load_json(ensure_index(runs_root))


def save_index(runs_root: Path, index_data: Dict[str, Any]) -> None:
    index_data["updated_at"] = utc_now()
    write_json(runs_root / "index.json", index_data)


def experiment_dir(runs_root: Path, experiment_id: str) -> Path:
    return runs_root / experiment_id


def experiment_paths(base: Path) -> List[Path]:
    return [
        base / "context" / "user_inputs",
        base / "context" / "constraints",
        base / "context" / "literature",
        base / "context" / "chemical_space",
        base / "context" / "bo_seed",
        base / "rounds",
    ]


def round_dir(base: Path, round_id: int) -> Path:
    return base / "rounds" / f"round_{round_id:03d}"


def round_paths(base: Path, round_id: int) -> List[Path]:
    rd = round_dir(base, round_id)
    return [
        rd / "planning" / "experiment_plans",
        rd / "execution" / "step_json" / "single_plan_step_json",
        rd / "execution" / "resources",
        rd / "execution" / "protocol",
        rd / "execution" / "submission",
        rd / "results",
        rd / "bo",
    ]


def load_experiment(runs_root: Path, experiment_id: str) -> Tuple[Path, Dict[str, Any], Dict[str, Any]]:
    exp_dir = experiment_dir(runs_root, experiment_id)
    if not exp_dir.exists():
        raise FileNotFoundError(f"Experiment not found: {experiment_id}")
    experiment_data = load_json(exp_dir / "experiment.json")
    status_data = load_json(exp_dir / "status.json")
    return exp_dir, experiment_data, status_data


def save_experiment(exp_dir: Path, experiment_data: Dict[str, Any], status_data: Dict[str, Any]) -> None:
    experiment_data["updated_at"] = utc_now()
    status_data["updated_at"] = utc_now()
    write_json(exp_dir / "experiment.json", experiment_data)
    write_json(exp_dir / "status.json", status_data)


def list_round_ids(exp_dir: Path) -> List[int]:
    rounds_path = exp_dir / "rounds"
    if not rounds_path.exists():
        return []
    result: List[int] = []
    for item in rounds_path.iterdir():
        if not item.is_dir():
            continue
        match = re.fullmatch(r"round_(\d{3})", item.name)
        if match:
            result.append(int(match.group(1)))
    return sorted(result)


def next_round_id(exp_dir: Path) -> int:
    round_ids = list_round_ids(exp_dir)
    return (round_ids[-1] + 1) if round_ids else 1


def load_round(exp_dir: Path, round_id: int) -> Tuple[Path, Dict[str, Any]]:
    rd = round_dir(exp_dir, round_id)
    round_json = rd / "round.json"
    if not round_json.exists():
        raise FileNotFoundError(f"Round not found: round_{round_id:03d}")
    return rd, load_json(round_json)


def save_round(rd: Path, round_data: Dict[str, Any]) -> None:
    round_data["updated_at"] = utc_now()
    write_json(rd / "round.json", round_data)


def update_index_summary(
    runs_root: Path,
    experiment_data: Dict[str, Any],
    status_data: Dict[str, Any],
) -> None:
    index_data = load_index(runs_root)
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

    experiments.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    save_index(runs_root, index_data)


def cmd_new(args: argparse.Namespace) -> int:
    runs_root = runs_root_from_args(args)
    ensure_index(runs_root)

    experiment_name = args.name.strip()
    if not experiment_name:
        raise ValueError("Experiment name cannot be empty.")

    slug = slugify(experiment_name)
    experiment_id = f"{slug}__{folder_timestamp()}"
    exp_dir = experiment_dir(runs_root, experiment_id)
    ensure_dir(exp_dir)
    for path in experiment_paths(exp_dir):
        ensure_dir(path)

    experiment_data = deep_copy(EXPERIMENT_TEMPLATE)
    experiment_data.update(
        {
            "experiment_id": experiment_id,
            "experiment_name": experiment_name,
            "slug": slug,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "reaction_type": args.reaction_type or None,
            "notes": args.notes or "",
        }
    )

    status_data = deep_copy(STATUS_TEMPLATE)
    status_data.update(
        {
            "experiment_id": experiment_id,
            "updated_at": utc_now(),
        }
    )

    save_experiment(exp_dir, experiment_data, status_data)
    append_event(
        exp_dir,
        "experiment_created",
        {
            "experiment_id": experiment_id,
            "experiment_name": experiment_name,
            "reaction_type": experiment_data["reaction_type"],
        },
    )
    update_index_summary(runs_root, experiment_data, status_data)
    print(json.dumps({"experiment_id": experiment_id, "path": str(exp_dir)}, ensure_ascii=False, indent=2))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    runs_root = runs_root_from_args(args)
    index_data = load_index(runs_root)
    print(json.dumps(index_data, ensure_ascii=False, indent=2))
    return 0


def build_status_view(exp_dir: Path, experiment_data: Dict[str, Any], status_data: Dict[str, Any]) -> Dict[str, Any]:
    round_data = None
    current_round = status_data.get("current_round")
    if isinstance(current_round, int):
        rd, round_data = load_round(exp_dir, current_round)
        round_data["path"] = str(rd)

    return {
        "experiment": experiment_data,
        "status": status_data,
        "current_round": round_data,
        "path": str(exp_dir),
    }


def cmd_resume(args: argparse.Namespace) -> int:
    runs_root = runs_root_from_args(args)
    exp_dir, experiment_data, status_data = load_experiment(runs_root, args.experiment_id)
    append_event(exp_dir, "experiment_resumed", {"experiment_id": args.experiment_id})
    save_experiment(exp_dir, experiment_data, status_data)
    update_index_summary(runs_root, experiment_data, status_data)
    print(json.dumps(build_status_view(exp_dir, experiment_data, status_data), ensure_ascii=False, indent=2))
    return 0


def cmd_show_status(args: argparse.Namespace) -> int:
    runs_root = runs_root_from_args(args)
    exp_dir, experiment_data, status_data = load_experiment(runs_root, args.experiment_id)
    print(json.dumps(build_status_view(exp_dir, experiment_data, status_data), ensure_ascii=False, indent=2))
    return 0


def cmd_create_round(args: argparse.Namespace) -> int:
    runs_root = runs_root_from_args(args)
    exp_dir, experiment_data, status_data = load_experiment(runs_root, args.experiment_id)
    round_id = args.round_id if args.round_id is not None else next_round_id(exp_dir)

    rd = round_dir(exp_dir, round_id)
    if rd.exists() and not args.allow_existing:
        raise FileExistsError(f"Round already exists: round_{round_id:03d}")

    for path in round_paths(exp_dir, round_id):
        ensure_dir(path)

    round_data = deep_copy(ROUND_TEMPLATE)
    round_data.update(
        {
            "round_id": round_id,
            "round_key": f"round_{round_id:03d}",
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
    )
    save_round(rd, round_data)

    experiment_data["current_round"] = round_id
    experiment_data["status"] = "initialized"
    status_data["current_round"] = round_id
    status_data["status"] = "initialized"
    status_data["awaiting_confirmation"] = None
    save_experiment(exp_dir, experiment_data, status_data)

    append_event(
        exp_dir,
        "round_created",
        {"round_id": round_id, "round_path": str(rd)},
    )
    update_index_summary(runs_root, experiment_data, status_data)
    print(json.dumps({"round_id": round_id, "path": str(rd)}, ensure_ascii=False, indent=2))
    return 0


def resolve_round_for_artifact(
    exp_dir: Path,
    experiment_data: Dict[str, Any],
    status_data: Dict[str, Any],
    round_id_arg: Optional[int],
    required: bool,
) -> Optional[int]:
    if round_id_arg is not None:
        return round_id_arg
    current_round = status_data.get("current_round") or experiment_data.get("current_round")
    if current_round is not None:
        return int(current_round)
    if required:
        raise ValueError("This artifact kind requires a round_id, and no current_round is active.")
    return None


def resolve_artifact_destination(
    exp_dir: Path,
    round_id: Optional[int],
    kind: str,
    src_path: Path,
    dest_relpath: str,
) -> Tuple[Path, str, str]:
    if dest_relpath:
        scope = "round" if round_id is not None else "experiment"
        base = round_dir(exp_dir, round_id) if round_id is not None else exp_dir
        rel = dest_relpath.strip().lstrip("/")
        return base / rel, rel, scope

    rule = ARTIFACT_RULES.get(kind)
    if rule is None:
        raise ValueError(f"Unknown artifact kind: {kind}. Use --dest-relpath for custom paths.")

    scope = rule["scope"]
    if scope == "round":
        if round_id is None:
            raise ValueError(f"Artifact kind {kind} requires round_id.")
        base = round_dir(exp_dir, round_id)
    else:
        base = exp_dir

    rel = rule["path"]
    if rel.endswith("/"):
        destination = base / rel / src_path.name
        stored_rel = str(Path(rel) / src_path.name)
    else:
        destination = base / rel
        stored_rel = rel
    return destination, stored_rel, scope


def materialize_artifact(src: Path, dst: Path, mode: str) -> None:
    ensure_dir(dst.parent)
    if mode == "record":
        return
    if dst.exists():
        if dst.is_dir():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    if mode == "copy":
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    elif mode == "move":
        shutil.move(str(src), str(dst))
    elif mode == "symlink":
        target = src.resolve()
        os.symlink(target, dst)
    else:
        raise ValueError(f"Unsupported mode: {mode}")


def add_artifact_record(container: Dict[str, Any], kind: str, relpath: str) -> None:
    artifacts = container.setdefault("artifacts", {})
    values = artifacts.setdefault(kind, [])
    if relpath not in values:
        values.append(relpath)


def cmd_register_artifact(args: argparse.Namespace) -> int:
    runs_root = runs_root_from_args(args)
    exp_dir, experiment_data, status_data = load_experiment(runs_root, args.experiment_id)

    src_path = Path(args.src).resolve()
    if not src_path.exists():
        raise FileNotFoundError(f"Source artifact not found: {src_path}")

    known_rule = ARTIFACT_RULES.get(args.kind)
    needs_round = bool(known_rule and known_rule["scope"] == "round")
    round_id = resolve_round_for_artifact(exp_dir, experiment_data, status_data, args.round_id, needs_round)
    destination, stored_rel, scope = resolve_artifact_destination(
        exp_dir,
        round_id,
        args.kind,
        src_path,
        args.dest_relpath or "",
    )

    materialize_artifact(src_path, destination, args.mode)

    if scope == "round":
        assert round_id is not None
        rd, round_data = load_round(exp_dir, round_id)
        add_artifact_record(round_data, args.kind, stored_rel)
        save_round(rd, round_data)
    else:
        add_artifact_record(experiment_data, args.kind, stored_rel)

    status_data["last_artifact"] = {
        "kind": args.kind,
        "path": stored_rel,
        "scope": scope,
        "round_id": round_id,
    }
    save_experiment(exp_dir, experiment_data, status_data)
    append_event(
        exp_dir,
        "artifact_registered",
        {
            "kind": args.kind,
            "source": str(src_path),
            "destination": str(destination),
            "scope": scope,
            "round_id": round_id,
            "mode": args.mode,
        },
    )
    update_index_summary(runs_root, experiment_data, status_data)
    print(
        json.dumps(
            {
                "kind": args.kind,
                "destination": str(destination),
                "scope": scope,
                "round_id": round_id,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_set_status(args: argparse.Namespace) -> int:
    runs_root = runs_root_from_args(args)
    exp_dir, experiment_data, status_data = load_experiment(runs_root, args.experiment_id)

    if args.status not in VALID_STATUSES:
        raise ValueError(f"Unsupported status: {args.status}")
    if args.awaiting_confirmation and args.awaiting_confirmation not in VALID_CONFIRMATION_POINTS:
        raise ValueError(f"Unsupported awaiting_confirmation: {args.awaiting_confirmation}")

    status_data["status"] = args.status
    status_data["awaiting_confirmation"] = args.awaiting_confirmation or None
    if args.task_id is not None:
        status_data["last_task_id"] = args.task_id
    if args.round_id is not None:
        status_data["current_round"] = args.round_id
        experiment_data["current_round"] = args.round_id

    experiment_data["status"] = args.status
    experiment_data["notes"] = args.notes if args.notes is not None else experiment_data.get("notes", "")

    if status_data.get("current_round") is not None:
        rd, round_data = load_round(exp_dir, int(status_data["current_round"]))
        round_data["status"] = args.status
        round_data["awaiting_confirmation"] = args.awaiting_confirmation or None
        if args.task_id is not None:
            round_data["task_id"] = args.task_id
        if args.notes is not None:
            round_data["notes"] = args.notes
        save_round(rd, round_data)

    save_experiment(exp_dir, experiment_data, status_data)
    append_event(
        exp_dir,
        "status_updated",
        {
            "status": args.status,
            "awaiting_confirmation": status_data["awaiting_confirmation"],
            "task_id": args.task_id,
            "round_id": status_data["current_round"],
        },
    )
    update_index_summary(runs_root, experiment_data, status_data)
    print(json.dumps(status_data, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage canonical experiment runs under runs/.")
    parser.add_argument(
        "--runs-root",
        default=str(DEFAULT_RUNS_ROOT),
        help="Runs root directory. Defaults to <workspace>/runs.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    new_parser = subparsers.add_parser("new", help="Create a new experiment run.")
    new_parser.add_argument("--name", required=True, help="Human-readable experiment name.")
    new_parser.add_argument("--reaction-type", default="", help="Optional reaction type label.")
    new_parser.add_argument("--notes", default="", help="Optional notes stored in experiment.json.")
    new_parser.set_defaults(func=cmd_new)

    list_parser = subparsers.add_parser("list", help="List all experiments from runs/index.json.")
    list_parser.set_defaults(func=cmd_list)

    resume_parser = subparsers.add_parser("resume", help="Load an existing experiment and mark it resumed.")
    resume_parser.add_argument("--experiment-id", required=True, help="Existing experiment_id.")
    resume_parser.set_defaults(func=cmd_resume)

    show_parser = subparsers.add_parser("show-status", help="Show current experiment and round status.")
    show_parser.add_argument("--experiment-id", required=True, help="Existing experiment_id.")
    show_parser.set_defaults(func=cmd_show_status)

    round_parser = subparsers.add_parser("create-round", help="Create a round directory under an experiment.")
    round_parser.add_argument("--experiment-id", required=True, help="Existing experiment_id.")
    round_parser.add_argument("--round-id", type=int, default=None, help="Explicit round id. Defaults to next round.")
    round_parser.add_argument("--allow-existing", action="store_true", help="Allow existing round directory.")
    round_parser.set_defaults(func=cmd_create_round)

    register_parser = subparsers.add_parser("register-artifact", help="Archive or register an artifact into a run.")
    register_parser.add_argument("--experiment-id", required=True, help="Existing experiment_id.")
    register_parser.add_argument("--round-id", type=int, default=None, help="Round id for round-scoped artifacts.")
    register_parser.add_argument("--kind", required=True, help="Artifact kind.")
    register_parser.add_argument("--src", required=True, help="Source file or directory path.")
    register_parser.add_argument(
        "--dest-relpath",
        default="",
        help="Custom relative destination path under experiment root or round root.",
    )
    register_parser.add_argument(
        "--mode",
        default="copy",
        choices=["copy", "move", "symlink", "record"],
        help="How to materialize the artifact into the run directory.",
    )
    register_parser.set_defaults(func=cmd_register_artifact)

    status_parser = subparsers.add_parser("set-status", help="Update experiment and round status.")
    status_parser.add_argument("--experiment-id", required=True, help="Existing experiment_id.")
    status_parser.add_argument("--status", required=True, help="Status value.")
    status_parser.add_argument("--round-id", type=int, default=None, help="Optional round id.")
    status_parser.add_argument(
        "--awaiting-confirmation",
        default="",
        help="Optional confirmation gate: recommendations/amounts/steps/plans/submission/result_feedback",
    )
    status_parser.add_argument("--task-id", type=int, default=None, help="Optional device task id.")
    status_parser.add_argument("--notes", default=None, help="Optional notes to store on experiment/round.")
    status_parser.set_defaults(func=cmd_set_status)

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
