---
name: review-goal
description: 质疑目标前提、检查验收证据或比较项目回归。
---

按原需求找最能推翻结论的反例。检查版本、输入、可观测产物和失败路径。截图可证明显示，不能单独证明后台进展。直接给结论、证据缺口和最小修订，不改任务状态。

需要机械检查时，在项目根目录用本包相邻的 `../manage-goal/scripts/goals.py` 绝对路径运行 `python3 -I -B`。
- 已有规格用 `check --file 路径`。结构化目标可用 [lint](../manage-goal/references/local.md)。
- 已有 .prophet/gates.txt 先核对命令和授权。比较回归时在改动前用 `baseline`，改动后用 `gates`。勿用当前失败覆盖旧基线。无配置直接用项目测试。无新增错误仍需验证交付。
