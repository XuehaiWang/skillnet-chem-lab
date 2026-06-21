---
name: skillnet-chem-lab
description: End-to-end chemistry-lab automation workflow. Use when the user wants to drive an automated wet-lab run from a free-form prompt: parse constraints, generate ATA-style recommendations from literature, compute amounts, expand into experiment steps and a Chinese plan document, compile the plan into device-executable protocol JSON, submit to the device API, and feed yield results back into the next BO round. Dispatches to the sub-skills under `skills/` and pauses at every human-check point.
---

# SkillNet Chem Lab

Top-level skill for running an automated chemistry experiment from intent
to device submission and result feedback. This skill is a dispatcher: it
owns the workflow contract, the run / round state, and the human-check
protocol; the actual work lives in the sub-skills under `skills/`.

## When To Use

```text
user wants to take a chemistry experiment from natural-language intent
   to a device-executable protocol on an automated wet-lab platform
user has access to (or is simulating) the chemistry-lab device API
human review is acceptable at each checkpoint
```

Do not use this skill for ad-hoc reaction questions, single-paper QA, or
domains where neither a candidate-space CSV nor an experiment plan
template is available without first swapping the KB files (see
**Extensibility**).

## Project Root

Every sub-skill resolves files against the project root that contains
this `SKILL.md`. The recommended layout is:

```text
skillnet-chem-lab/
  SKILL.md
  README.md
  USAGE.md
  .env.example                     # copy to .env and fill in LLM / device keys
  .gitignore
  LICENSE
  THIRD_PARTY_NOTICES.md
  requirements.txt
  skills/                          # 21 sub-skills (do not edit unless extending)
  runs/                            # created on first use; per-experiment archive
```

Required environment variables (see `.env.example`):

```text
OPENAI_API_KEY                     # OpenAI-compatible LLM key
OPENAI_BASE_URL                    # OpenAI-compatible LLM endpoint
OPENAI_MODEL                       # model name for the LLM-backed skills
CHEMLAB_DEVICE_BASE_URL            # device API base URL (only for live execution)
CHEMLAB_DEVICE_USERNAME            # device API username
CHEMLAB_DEVICE_PASSWORD            # device API password
```

For LLM-free debugging, every device-side flow supports a dry-run path
(see **Offline Debugging**) and the LLM-backed planning skills can be
skipped if their outputs already exist on disk.

## Phase A: Experiment Context (required before any other skill)

Bind work to a stable `experiment_id` before invoking any other skill.

```text
1. experiment-run-harness   create or resume runs/<experiment_id>/
2. experiment-run-harness   open or confirm rounds/round_XXX/
```

Outputs:

```text
runs/<experiment_id>/experiment.json
runs/<experiment_id>/status.json
runs/<experiment_id>/event_log.jsonl
runs/<experiment_id>/rounds/round_XXX/
```

## Phase B: Plan Generation Chain

When the user starts from intent or constraint text, run in order:

```text
1. constraint-parser                  natural language -> constraints JSON
2. literature-experiment-recommender  constraints + KB literature -> top-10 condition CSV
3. chemical-amount-calculator         constraints + recommendations -> actual-amount CSV
4. experiment-step-generator          constraints + recommendations -> numbered steps Markdown
5. experiment-plan                    steps + amounts -> Chinese plan Markdown
```

Pauses (must be confirmed by the user):

```text
after step 2  show recommendation table
after step 3  show actual-amount table
after step 4  show numbered step list
after step 5  show plan file path and summary
```

## Phase C: Protocol Execution Chain

When the user has plan files or is continuing from Phase B:

```text
1. multi-step-json              plan Markdown -> consolidated step JSON
2. resource-verify              step JSON     -> resource-checked + backfilled step JSON
3. unit-orchestration-json      verified step JSON -> device protocol JSON
4. (human confirmation)         show task summary, plan link, target device
5. device-run                   submit to device API; only with explicit confirm
```

Single-step JSON helpers used internally by Phase C:

```text
add-liquid-json         liquid-addition step_unit   -> exp_add_liquid JSON
add-solid-json          solid-addition step_unit    -> exp_add_solid JSON
filter-json             filter step_unit            -> exp_filtering_samples JSON
high-filter-json        high-filter step_unit       -> exp_high_filtering_samples JSON
reaction-control-json   reaction-control step_unit  -> exp_magnetic_stirrer JSON
```

Specialised shortcut:

```text
suzuki-device-json   convert a Suzuki coupling intent directly into a final
                     device-executable JSON when the scene rules match
```

Boundary: `device-run` must not be invoked without explicit user
confirmation. `--enable-start` is only allowed when the user explicitly
asks for it.

## Phase D: Result Feedback and Next Round

After the device run produces an HPLC summary PDF or a hand-curated
results CSV under `runs/<experiment_id>/rounds/round_XXX/`:

```text
1. (preferred ATA path) next-round-optimizer
     parse analysis_report.pdf -> results_raw.csv
     append bo_history.csv
     call the ATA BO -> next-round recommendations
     auto-create rounds/round_00(N+1)/planning/recommendations.csv
2. (manual path) next-round-optimizer feedback-from-csv
     ingest a user-supplied results CSV directly
3. show success / failure / invalid counts and the new recommendations path
```

`bo-optimizer` and `chem-info-extractor` are the ATA-specific dependencies
of this phase; they are called via `next-round-optimizer` and are not
invoked directly by the dispatcher in normal flow.

## Human Check Points

Pause after each item and wait for the user to confirm before invoking
the next sub-skill:

```text
Phase B step 2  candidate recommendations
Phase B step 3  chemical amounts
Phase B step 4  experiment steps
Phase B step 5  experiment plan file
Phase C step 4  task submission summary, plan link, target device
Phase D         result statistics and next-round recommendation path
```

Never skip a human check unless the user explicitly says "continue
without review". `device-run` is the hard line: never submit a task
without confirmation.

## Offline Debugging

Use this when no real device is reachable.

```text
1. reuse an existing step JSON sample; skipping step-json is fine
2. resource-verify/scripts/render_step_json.py <step_json_path> --direct
   uses a local KB snapshot to backfill resources without hitting the device
3. unit-orchestration-json                                  generates protocol JSON
4. device-run/scripts/run_protocol.py --dry-run             previews the submission payload
5. (optional) next-round-optimizer feedback-from-csv        drives result feedback offline
```

## Sub-Skill Index

```text
context
  experiment-run-harness              runs/<experiment_id>/ + status / round state
  experiment-skills-ctrl              workflow contract reference for dispatchers

plan generation
  constraint-parser                   natural language -> constraints JSON
  literature-experiment-recommender   constraints + KB literature -> recommendations CSV
  chemical-amount-calculator          constraints + recommendations -> actual-amount CSV
  experiment-step-generator           constraints + recommendations -> numbered steps Markdown
  experiment-plan                     steps + amounts -> Chinese plan Markdown

step JSON / units
  step-json                           plan Markdown -> 5-type step JSON
  multi-step-json                     merge several plans into one consolidated step JSON
  resource-verify                     resource snapshot, validation, backfill
  unit-orchestration-json             step JSON -> device protocol JSON array
  add-liquid-json                     single-step liquid-addition JSON
  add-solid-json                      single-step solid-addition JSON
  filter-json                         single-step filter JSON
  high-filter-json                    single-step high-filter JSON
  reaction-control-json               single-step reaction-control JSON

device execution
  suzuki-device-json                  Suzuki coupling intent -> final device JSON
  device-run                          submit protocol JSON to device API

result feedback
  chem-info-extractor                 chemistry PDF -> facts / descriptors / BO table
  bo-optimizer                        BO optimiser used by ATA result feedback
  next-round-optimizer                result PDF / CSV -> bo_history.csv -> next round
```

Each sub-skill has its own `SKILL.md` with detailed inputs, outputs, and
CLI flags. Read the sub-skill before invoking it; do not paraphrase or
improvise.

## Extensibility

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

## Boundary

```text
do not call device-run without explicit user confirmation
do not pass --enable-start unless the user explicitly asks for it
do not invent skill outputs that are not declared in the sub-skill SKILL.md
do not advance past a Phase B / C / D pause without confirmation
do not consume the device API without setting CHEMLAB_DEVICE_BASE_URL /
   CHEMLAB_DEVICE_USERNAME / CHEMLAB_DEVICE_PASSWORD
do not commit live API tokens, resource snapshots, or run artifacts; they
   belong under runs/<experiment_id>/ and are ignored by .gitignore
```
