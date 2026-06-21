---
name: next-round-optimizer
description: 这是 ATA 实验闭环的结果反馈与下一轮优化 skill，用于将 runs/<experiment_id>/rounds/round_XXX 下的产率检测 PDF 解析成结果 CSV，回写 BO 历史表，并生成下一轮 ATA 实验条件；只支持 ATA HPLC summary PDF，不负责设备执行或通用报告解析。
---

# next-round-optimizer

## 功能

针对 ATA 场景，把某一轮实验的产率检测 PDF 串成完整反馈链路：

1. 将 PDF 归档到当前 round 的 `results/analysis_report.pdf`
2. 解析 `Sample Name`、`Vial`、`STD`、`C8Allene1`、`C8Alene2`
3. 生成 `results_raw.csv`
4. 追加为新的 `bo_history.csv`
5. 调用 ATA 专用 BO 优化器生成下一轮推荐
6. 在同一实验下创建 `round_00(N+1)`，并写入下一轮 `planning/recommendations.csv`

## 强制执行顺序

1. 先绑定 `experiment_id` 和 `round_id`，保证当前 round 已经存在于 `runs/` 下。
2. 当前 round 必须已有 `execution/submission/round_manifest.json`。
3. 若用户刚上传 PDF，可直接传 `--report-file`；脚本会自动复制到 canonical path。
4. 若用户已把 PDF 放到 round 目录，直接运行 `run` 子命令即可。
5. 先解析 PDF，再生成 `results_raw.csv`，再回写 BO 历史，最后生成下一轮推荐。

## 推荐命令

使用 `python3 scripts/next_round_optimizer.py`：

- `prepare-report-path --experiment-id <id> --round-id N`
- `run --experiment-id <id> --round-id N --report-file <pdf_path>`
- `run --experiment-id <id> --round-id N`
- `parse-report --report-file <pdf_path> --output-dir <dir>`
- `feedback-from-csv --experiment-id <id> --round-id N --results-csv <path>`

## 目录约定

- 当前轮次输入：
  - `runs/<experiment_id>/rounds/round_XXX/execution/submission/round_manifest.json`
  - `runs/<experiment_id>/rounds/round_XXX/results/analysis_report.pdf`
- 当前轮次输出：
  - `results/report_parsed.json`
  - `results/results_raw.csv`
  - `results/results_normalized.csv`
  - `results/round_summary.json`
  - `bo/bo_history.csv`
  - `bo/next_recommendations.csv`
  - `bo/optimization_summary.json`
- 下一轮输出：
  - `runs/<experiment_id>/rounds/round_00(N+1)/planning/recommendations.csv`

## 注意事项

- 只支持当前这类可抽文本的 ATA HPLC summary PDF，不支持扫描件。
- 默认目标峰是 `C8Allene1` 和 `C8Alene2`，默认取可用产物峰中较大的 `Amount` 作为本轮 `yield`。
- 若 manifest 缺少 `sample_name` / `vial`，脚本会在样本数一致时按顺序补配并回写 manifest。
- ATA 闭环默认调用 `bo-optimizer/scripts/run_bo_next_round_custom.py`，不走旧的通用 `bo_next_round.py`。
- 若用户已经手工整理好了结果 CSV，可用 `feedback-from-csv` 走低层结果回流，不需要单独的旧 skill。
