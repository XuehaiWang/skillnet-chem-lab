# Input Sources

When this skill runs, resolve the following inputs against the current
project root. All paths below are relative; replace the example file
names with the actual artifacts produced upstream.

## Main Input

- `skills/constraint-parser/output/parsed_constraints.json`

Primary structured source of user constraints and reaction context.
Derive the output CSV columns primarily from its `items` array.

## Literature PDFs

- `skills/literature-experiment-recommender/KB/pdfs/`
- `skills/literature-experiment-recommender/KB/pdf_new/`

These two folders are intentionally empty in the public skill pack.
Place your own literature PDFs here before running the skill. Prefer
literature directly connected to the target reaction family.

## Candidate Space

- `skills/literature-experiment-recommender/KB/chemical_space.csv`

Only recommend candidates listed in this file.

## Output Format Reference

- `skills/bo-optimizer/output/<a previous recommendations csv>`

Use the same column naming style when it matches the main input JSON.
When the reference format conflicts with the main input JSON, the
main input JSON wins.

## Output Path

- `skills/literature-experiment-recommender/output/<topic>_top10_recommendations_<timestamp>.csv`
