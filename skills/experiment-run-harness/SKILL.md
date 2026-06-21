---
name: experiment-run-harness
description: 这是化学实验流程的实验上下文与归档总控 skill，用于在 runs 下创建或恢复实验、创建 round、维护 experiment_id/status，并把各个 skill 的产物归档到统一目录；只负责实验生命周期和文件组织，不负责化学推理或设备执行本身。
---

# experiment-run-harness

## 功能

在任何实验流程真正开始前，先把当前工作绑定到 `runs/<experiment_id>/`。它负责：

- 判断是新实验还是继续旧实验
- 为新实验创建 `experiment_id`
- 为每轮迭代创建 `round_XXX`
- 维护 `experiment.json`、`status.json`、`event_log.jsonl`
- 将各 skill 产物归档到实验目录

## 强制执行顺序

1. 任何实验相关流程开始前，先确定 `experiment_id`。
2. 新实验必须要求用户提供实验名称，再创建 `runs/<slug>__<timestamp>/`。
3. 旧实验必须先读取该实验的 `experiment.json` 和 `status.json`，确认当前停在哪个节点。
4. 进入具体一轮执行前，先创建或确认当前 `round_XXX/`。
5. 下游 skill 生成产物后，优先直接写入 run 目录；若下游脚本不支持自定义输出路径，至少要把产物登记并归档到 run 目录。

## 推荐命令

使用 `python3 scripts/run_harness.py`：

- `new --name "<实验名称>"`
- `list`
- `resume --experiment-id "<experiment_id>"`
- `show-status --experiment-id "<experiment_id>"`
- `create-round --experiment-id "<experiment_id>"`
- `register-artifact --experiment-id "<experiment_id>" --round-id N --kind <kind> --src <path>`
- `set-status --experiment-id "<experiment_id>" --status <status>`

## 目录约定

- 实验根目录：`runs/<experiment_id>/`
- 实验级上下文：`context/`
- 轮次目录：`rounds/round_XXX/`
- 布局说明见 `references/layout.md`

## 注意事项

- `runs/` 是实验历史的权威目录。
- 任何实验步骤都不应在未绑定 `experiment_id` 的情况下继续推进。
- `status.json` 的 `awaiting_confirmation` 应与实验总控中的停顿点一致。
- `round_manifest.json` 必须与本轮协议和结果文件关联，避免结果回流时丢失 `layout_code`、`condition_id`、`task_id`。

