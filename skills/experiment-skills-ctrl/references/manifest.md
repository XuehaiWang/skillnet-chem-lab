# 实验总控参考

## 定位

这份文件只做参考说明，用来描述各下游 skill 的职责边界和整体流程关系。
具体的流程控制、确认节点、失败重试和提交规则，以 `SKILL.md` 为准。
运行时如果上下文被稀释，可以重新读取这里和 `SKILL.md` 来恢复规则。

## 职责划分

### 上游解析与推荐
- `constraint-parser`：把用户输入解析成结构化约束数据。
- `literature-experiment-recommender`：基于约束和候选空间生成 ATA 推荐条件。
- `chemical-amount-calculator`：把推荐条件换算成实际投料用量。

### 步骤与方案
- `experiment-step-generator`：把约束和推荐结果整理成编号实验步骤。
- `experiment-plan`：把步骤和用量整理成中文实验方案文件。

### 协议与执行
- `multi-step-json`：把一个或多个方案整理成总 step JSON。
- `resource-verify`：对 step JSON 做资源校验和补全。
- `unit-orchestration-json`：把验证后的步骤编排成设备协议。
- `device-run`：把协议提交给设备侧执行。

### 结果回流与再优化
- `next-round-optimizer`：解析 ATA 产率 PDF，或直接摄取结果 CSV，生成新的 BO 历史表并继续给出下一轮建议。
- `bo-optimizer`：作为 ATA 上层优化链路中的优化器实现，被 `next-round-optimizer` 调用。

## 流程关系

流程中的停顿时机是：候选推荐后、化学品用量后、实验步骤后、实验方案文件后、任务提交前、结果回流前。其余节点默认继续，不额外停顿。
这些停顿点对应的确认内容分别是：推荐表格、用量表格、步骤列表、方案文件摘要、待提交任务摘要、本轮结果统计与新历史表摘要。

### 方案生成链路
用户输入实验目标或约束条件后，通常按下面顺序推进：

1. `constraint-parser`
2. `literature-experiment-recommender`
3. `chemical-amount-calculator`
4. `experiment-step-generator`
5. `experiment-plan`

### 方案执行链路
当用户已经有方案文件，或者要继续到设备协议时，通常按下面顺序推进：

1. `multi-step-json`
2. `resource-verify`
3. `unit-orchestration-json`
4. `device-run`

### 结果回流链路
当用户已经提供本轮实验结果文件时，通常按下面顺序推进：

1. 保存或补全 `round_manifest.json`
2. `next-round-optimizer`

## 数据边界

- `constraint-parser` 的输出只作为内部流转数据。
- `chemical-amount-calculator` 只负责用量换算，不负责推荐。
- `experiment-step-generator` 只负责步骤组织，不负责设备协议。
- `experiment-plan` 只负责方案文档，不负责设备提交。
- `multi-step-json`、`resource-verify`、`unit-orchestration-json` 只负责协议前置流程，不直接执行实验。
- `next-round-optimizer` 负责 ATA PDF 解析和历史表更新，不负责读取分析仪在线 API。

## 失败处理

- 如果某个下游 skill 失败，先告诉用户失败发生在什么环节。
- 如果用户提供了修正反馈，再从对应节点重试。
- 如果用户没有提供足够信息，先补足信息再继续。

## 相关文件

- `../SKILL.md`
- `../constraint-parser/SKILL.md`
- `../literature-experiment-recommender/SKILL.md`
- `../chemical-amount-calculator/SKILL.md`
- `../experiment-step-generator/SKILL.md`
- `../experiment-plan/SKILL.md`
- `../multi-step-json/SKILL.md`
- `../resource-verify/SKILL.md`
- `../unit-orchestration-json/SKILL.md`
- `../device-run/SKILL.md`
- `../next-round-optimizer/SKILL.md`
- `../bo-optimizer/SKILL.md`
