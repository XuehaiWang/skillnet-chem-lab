# SkillNet Chem Lab — Usage

This document is the run book. It assumes you have already cloned the
repository, copied `.env.example` to `.env`, and filled in your LLM
credentials. Device credentials are only needed if you plan to submit
tasks to a real automated wet-lab platform.

For the high-level workflow contract see `SKILL.md` in this directory.

## 1. Environment

```bash
export OPENAI_API_KEY="sk-..."
export OPENAI_BASE_URL="https://api.openai.com"   # or your provider
export OPENAI_MODEL="gpt-4.1"                     # or any compatible model

# Only required when submitting to a live device
export CHEMLAB_DEVICE_BASE_URL="http://your-device-host:port"
export CHEMLAB_DEVICE_USERNAME="..."
export CHEMLAB_DEVICE_PASSWORD="..."
```

Install runtime dependencies (the BO optimiser pins more; install only
what you need):

```bash
pip install -r requirements.txt
pip install -r skills/bo-optimizer/scripts/bayesian_optimization/requirements.txt
```

## 2. Phase A — Bind an experiment

Every run is scoped to an `experiment_id`. Create or resume one before
calling any other skill.

```bash
# New experiment
python3 skills/experiment-run-harness/scripts/run_harness.py new \
  --name "ata-test-1"

# List or resume
python3 skills/experiment-run-harness/scripts/run_harness.py list
python3 skills/experiment-run-harness/scripts/run_harness.py resume \
  --experiment-id "<id>"

# Open or confirm the current round
python3 skills/experiment-run-harness/scripts/run_harness.py create-round \
  --experiment-id "<id>"
```

This creates `runs/<experiment_id>/` with `experiment.json`,
`status.json`, `event_log.jsonl`, and `rounds/round_001/`.

## 3. Phase B — Plan generation

Pause for human confirmation after the points marked `[pause]`.

```bash
# B.1 parse user intent into structured constraints
python3 skills/constraint-parser/scripts/parse_constraints.py \
  --text "..."

# B.2 ATA recommendations from literature + candidate space
#     [pause] confirm the recommendation table
python3 skills/literature-experiment-recommender/scripts/...
# (recommendations are produced as a 10-row CSV)

# B.3 actual amounts
#     [pause] confirm the actual-amount table
python3 skills/chemical-amount-calculator/scripts/calculate_amounts.py \
  --constraints <constraints.json> \
  --recommendations <recommendations.csv>

# B.4 numbered experiment steps
#     [pause] confirm the step list
python3 skills/experiment-step-generator/scripts/generate_steps.py \
  --constraints <constraints.json>

# B.5 Chinese plan Markdown
#     [pause] confirm the plan summary
python3 skills/experiment-plan/scripts/generate_plan.py \
  --steps <steps.md> --amounts <amounts.csv>
```

Read each sub-skill's `SKILL.md` for the exact CLI flags; the commands
above are the canonical shapes only.

## 4. Phase C — Protocol execution

```bash
# C.1 consolidate plans into one step JSON
python3 skills/multi-step-json/scripts/generate_multi_step_json.py \
  <plan1.md> <plan2.md> ... --task-name "<task name>"

# C.2 resource snapshot + validation + backfill
python3 skills/resource-verify/scripts/render_step_json.py \
  <step_json_path>

# C.3 step JSON -> device protocol JSON
python3 skills/unit-orchestration-json/scripts/generate_orchestration_json.py \
  <verified_step_json>

# C.4 [pause] show task summary, plan link, target device

# C.5 submit (defaults to "create task only", no auto-start)
python3 skills/device-run/scripts/run_protocol.py \
  --protocol-file <generated_protocol.json>

# Only when the user explicitly asks for auto-start:
python3 skills/device-run/scripts/run_protocol.py \
  --protocol-file <generated_protocol.json> --enable-start
```

## 5. Phase D — Result feedback

After the device run produces `analysis_report.pdf` (HPLC summary) or a
hand-curated `results_raw.csv` under
`runs/<experiment_id>/rounds/round_XXX/`:

```bash
# Preferred ATA path: full result feedback + next-round suggestion
python3 skills/next-round-optimizer/scripts/...

# Manual path: ingest a user-supplied results CSV
python3 skills/next-round-optimizer/scripts/feedback_from_csv.py \
  --experiment-id "<id>" --results-csv <results.csv>
```

The optimiser appends to `bo_history.csv`, calls the BO backend, and
creates `rounds/round_00(N+1)/planning/recommendations.csv`. Show the
success / failure / invalid counts and the new recommendations path,
then pause for user confirmation before generating the next plan.

## 6. Offline / dry-run path

If you do not have a real device, the workflow still runs end-to-end.

```bash
# Reuse an existing step JSON sample (or write a small one by hand)
# Backfill resources from the local KB snapshot, not the live device:
python3 skills/resource-verify/scripts/render_step_json.py \
  <step_json_path> --direct

# Generate the protocol JSON as usual
python3 skills/unit-orchestration-json/scripts/generate_orchestration_json.py \
  <verified_step_json>

# Preview the submission payload without touching the device
python3 skills/device-run/scripts/run_protocol.py \
  --protocol-file <generated_protocol.json> --dry-run

# (Optional) drive a feedback round from a curated CSV
python3 skills/next-round-optimizer/scripts/feedback_from_csv.py ...
```

The KB resource snapshot bundled under
`skills/resource-verify/KB/resource_info.json` is a 12-row example only.
Replace it with your own snapshot if you want dry-run rendering to
match your physical deck layout.

## 7. Working with an agent

Point your agent (Codex, Claude Code, or any `SKILL.md`-aware loader) at
this directory. The agent loads `SKILL.md`, calls `experiment-run-harness`
first, then dispatches Phase B, Phase C, and Phase D in order. It must
pause at every human check listed in `SKILL.md`. The hard rules are:

```text
do not call device-run without explicit user confirmation
do not pass --enable-start unless the user explicitly asks for it
do not invent skill outputs; read the sub-skill SKILL.md first
do not advance past a pause point without explicit confirmation
do not commit live tokens, resource snapshots, or run artifacts
```

## 8. Troubleshooting

- `OPENAI_BASE_URL is not set`: the LLM-backed skills need a chat-completions
  compatible endpoint. Set `OPENAI_BASE_URL` and `OPENAI_MODEL`.
- 401 / 403 on the device API: confirm `CHEMLAB_DEVICE_BASE_URL`,
  `CHEMLAB_DEVICE_USERNAME`, and `CHEMLAB_DEVICE_PASSWORD` and make sure
  the host can reach the device network.
- `parsed_constraints.json` not found by `experiment-step-generator`: the
  default constraints path lives under
  `skills/constraint-parser/output/parsed_constraints.json`. Pass
  `--constraints` to override it.
- Dry-run protocol preview shows wrong layout codes: the KB snapshot is
  smaller than your real deck. Replace
  `skills/resource-verify/KB/resource_info.json` with your own export
  from the device `GetResourceInfo` endpoint.
- BO optimiser dependency errors: install
  `skills/bo-optimizer/scripts/bayesian_optimization/requirements.txt`
  exactly; some pins (e.g. `summit`) require the manual patch noted in
  that sub-package's README.

## 9. Extending the workflow

```text
swap skills/literature-experiment-recommender/KB/chemical_space.csv for a
    different candidate-space vocabulary

swap skills/suzuki-device-json/KB/scene_rules_suzuki.json for another
    reaction-scene rule set, or add new <scene>-device-json variants

provide a fresh skills/resource-verify/KB/resource_info.json snapshot so
    dry-run rendering matches the target deck

drop additional single-step JSON helpers under skills/<unit-name>-json/
    and register them in unit-orchestration-json
```

Each sub-skill is independent: its prompts, KB files, and scripts live
inside its own folder. Read `skills/<skill-name>/SKILL.md` before
modifying anything.
