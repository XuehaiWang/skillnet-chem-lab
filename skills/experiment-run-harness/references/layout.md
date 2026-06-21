# Run Layout

## Directory skeleton

```text
runs/
  index.json
  <experiment_id>/
    experiment.json
    status.json
    event_log.jsonl
    context/
      user_request.md
      user_inputs/
      constraints/
      literature/
      chemical_space/
      bo_seed/
    rounds/
      round_001/
        round.json
        planning/
        execution/
          step_json/
          resources/
          protocol/
          submission/
        results/
        bo/
```

## Common artifact kinds

- `constraints_json` -> `context/constraints/parsed_constraints.json`
- `recommendations_csv` -> `rounds/round_XXX/planning/recommendations.csv`
- `amounts_csv` -> `rounds/round_XXX/planning/amounts.csv`
- `experiment_steps_md` -> `rounds/round_XXX/planning/experiment_steps.md`
- `experiment_plan_md` -> `rounds/round_XXX/planning/experiment_plans/<basename>`
- `multi_step_json` -> `rounds/round_XXX/execution/step_json/multi_step.json`
- `verification_result_json` -> `rounds/round_XXX/execution/resources/verification_result.json`
- `verified_step_json` -> `rounds/round_XXX/execution/resources/verified_step_json.json`
- `protocol_json` -> `rounds/round_XXX/execution/protocol/protocol.json`
- `submit_json` -> `rounds/round_XXX/execution/submission/submit.json`
- `round_manifest_json` -> `rounds/round_XXX/execution/submission/round_manifest.json`
- `analysis_report_pdf` -> `rounds/round_XXX/results/analysis_report.pdf`
- `report_parsed_json` -> `rounds/round_XXX/results/report_parsed.json`
- `results_raw_csv` -> `rounds/round_XXX/results/results_raw.csv`
- `results_normalized_csv` -> `rounds/round_XXX/results/results_normalized.csv`
- `round_summary_json` -> `rounds/round_XXX/results/round_summary.json`
- `bo_history_csv` -> `rounds/round_XXX/bo/bo_history.csv`
- `next_recommendations_csv` -> `rounds/round_XXX/bo/next_recommendations.csv`
- `optimizer_summary_json` -> `rounds/round_XXX/bo/optimization_summary.json`
