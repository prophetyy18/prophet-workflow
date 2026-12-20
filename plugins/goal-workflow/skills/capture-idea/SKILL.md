---
name: capture-idea
description: 暂存独立想法、稍后待办或整理收件箱，不打断当前开发。
---

只讨论就回答。明确要记下时，按用户指定去处保存一次，默认用本包相邻的 `../manage-goal/scripts/goals.py`，在项目内以绝对路径运行 `python3 -I -B 脚本 capture`，JSON 走标准输入。

`{"text":"以后导出 PDF","kind":"note"}`。待办用 todo，有条件用 seed 加 trigger，条件仅供复查。关联当前任务才读 brief 并传 source 为其 ref。查看用 ideas。绑定项目自动进 Linear Backlog，先脱敏。用户仅要本地时加 --local。脚本受限或 pending 时按[会话续传](../manage-goal/references/linear.md)处理。按实际回执一句确认，继续主任务。

整理或升级见[本地接口](../manage-goal/references/local.md)。明确合并或纠正前提用 [change-plan](../change-plan/SKILL.md)。
