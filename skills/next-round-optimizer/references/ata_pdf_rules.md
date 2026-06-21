# ATA PDF Rules

## Supported report shape

The first version supports the `Multi Sample Summary` PDF exported in the same shape as:

- one sample per page
- `Sample Name:` and `Vial:` visible as text
- peak table with `Peak Name`, `RT`, `Area`, `% Area`, `Height`, `Amount`, `Units`

## Default product rule

- target peaks: `C8Allene1`, `C8Alene2`
- if both target peaks have numeric `Amount`, choose the larger one as `yield`
- if only one target peak has numeric `Amount`, choose that value
- if neither target peak has numeric `Amount`, mark the row as `invalid`

## Raw results CSV

The generated CSV is designed to feed the built-in result-feedback logic and contains:

- `sample_name`
- `vial`
- `layout_code`
- `condition_id`
- `status`
- `yield`
- `selected_peak`
- `peak_std_amount`
- `peak_c8allene1_amount`
- `peak_c8alene2_amount`
- `comment`
