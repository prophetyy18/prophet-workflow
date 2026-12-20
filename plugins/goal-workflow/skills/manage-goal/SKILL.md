---
name: manage-goal
description: 明确开工、阶段进展、验收、交接和恢复开发，按仓库绑定自动管理 Linear。
---

在目标项目运行 `python3 -I -B 本技能目录/scripts/goals.py brief`，用绝对路径。讨论、查询只读。没有 linear.enabled 时，只有用户要求跟踪或保存才建卡。

已绑定且明确开工就按[本地接口](references/local.md)自动 start，有活动卡先核对复用。接续先对照工单、Git 与未完成项。无卡查 list 和 linear-open，确认对应工单后传 issue。不同任务不要混写。重要进展或交接用 checkpoint，改变方案用 change，等决定用 wait。按原验收逐项验证，只有全部通过且无需人工确认才 finish。

[Linear](references/linear.md) 由脚本自动写回，只传脱敏摘要，用户要求仅本地用 --local。若脚本不可用、断连或 pending，按 [Linear](references/linear.md) 使用当前会话工具核验续传，不重复建单。原生 Goal 仅明确要求时操作。
