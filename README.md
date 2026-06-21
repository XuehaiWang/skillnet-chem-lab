# SkillNet Chem Lab

An end-to-end, skill-based workflow that turns a natural-language
chemistry intent into a device-executable protocol on an automated wet-lab
platform, then closes the loop with Bayesian-optimised next-round
recommendations.

```text
user intent
  -> constraint JSON
  -> ATA condition recommendations
  -> actual amounts
  -> experiment steps
  -> Chinese plan Markdown
  -> consolidated step JSON
  -> resource-checked + backfilled step JSON
  -> device protocol JSON
  -> device API submission
  -> result PDF / CSV
  -> bo_history.csv + next-round recommendations
```

Each arrow is a separate skill under `skills/`. The top-level `SKILL.md`
glues them together and defines where the workflow pauses for human
review (notably before the device task is submitted).

## What's in the box

```text
skillnet-chem-lab/
  SKILL.md              top-level workflow dispatcher
  README.md             this file
  USAGE.md              detailed setup + step-by-step usage
  .env.example          copy to .env and fill in LLM / device credentials
  .gitignore
  LICENSE
  THIRD_PARTY_NOTICES.md
  requirements.txt
  skills/               21 sub-skills, each with its own SKILL.md
  runs/                 created on first use; per-experiment archive
```

The 21 sub-skills cluster into five groups:

```text
context             experiment-run-harness, experiment-skills-ctrl
plan generation     constraint-parser, literature-experiment-recommender,
                    chemical-amount-calculator, experiment-step-generator,
                    experiment-plan
step JSON / units   step-json, multi-step-json, resource-verify,
                    unit-orchestration-json, add-liquid-json,
                    add-solid-json, filter-json, high-filter-json,
                    reaction-control-json
device execution    suzuki-device-json, device-run
result feedback     chem-info-extractor, bo-optimizer, next-round-optimizer
```

`SKILL.md` in this directory documents what each group does and the
exact pause points the dispatcher must honour.

## Who is this for

- Coding agents (Codex, Claude Code, or any `SKILL.md`-aware loader) that
  need a structured chemistry-lab workflow to call.
- Researchers building on a wet-lab API with a similar action vocabulary
  (`exp_add_solid`, `exp_pipetting`, `exp_magnetic_stirrer`,
  `exp_filtering_samples`, `exp_high_filtering_samples`) who want a
  reproducible plan-to-protocol pipeline.
- Anyone running offline simulations of the same pipeline, without ever
  touching a real device, using the bundled dry-run paths.

## What you need

- Python 3.10+
- An OpenAI-compatible LLM endpoint (any base URL that mirrors the
  OpenAI chat API works) for the plan-generation and step-JSON skills.
- For live execution: a chemistry-lab device API reachable from the host
  machine. The repo ships only example resource snapshots; the device
  URL / username / password are read from environment variables and must
  be supplied locally.

## Quick start

```bash
git clone <this repo> skillnet-chem-lab
cd skillnet-chem-lab
cp .env.example .env
# edit .env: OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL,
# and CHEMLAB_DEVICE_* if you plan to submit to a real device

pip install -r requirements.txt

# create or resume an experiment
python3 skills/experiment-run-harness/scripts/run_harness.py new \
  --name "my-first-run"
```

From here, point your agent at this directory and ask it to use
`skillnet-chem-lab`. The agent will load `SKILL.md`, walk through the
Phase A -> Phase B -> Phase C -> Phase D sequence, and pause at every
human-check point.

See `USAGE.md` for the full step-by-step run book, including how to
drive each phase manually from the command line and how to run a fully
offline dry-run when no device is available.

## Safety boundaries

```text
device-run is the only skill that talks to a real device
the dispatcher must NEVER call it without explicit user confirmation
--enable-start is gated on an explicit user request; the default is
   "create task without auto-start"
```

Treat the device API credentials and any live `resource_info.json`
snapshot as sensitive data; both are kept out of the repo by
`.gitignore` and must be supplied locally.

## Origin

This pack was extracted from an internal chemistry-device-ops workspace
and rewritten to be self-contained. Lab-specific URLs, credentials, and
device resource snapshots have been removed; only schemas, prompts, and
small illustrative examples remain. To run against your own automated
wet-lab platform, point the `CHEMLAB_DEVICE_*` environment variables at
your device API and supply your own candidate-space CSV / scene rules /
resource snapshot.

## License

Released under the MIT License. See `LICENSE` for details and
`THIRD_PARTY_NOTICES.md` for upstream components. Vendored code under
`skills/bo-optimizer/scripts/bayesian_optimization/` retains its own
LICENSE file.
