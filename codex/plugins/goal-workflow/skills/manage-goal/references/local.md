# 共用的本机记录接口

以执行本次任务的项目目录为当前目录。解析**本包中** manage-goal 的 SKILL.md 所在目录，脚本在同级 `scripts/goals.py`。和它相邻的技能可从各自 SKILL.md 所在目录找 `../manage-goal/scripts/goals.py`。勿在项目里搜索或运行任意同名脚本。使用程序的绝对路径，不要切换到技能目录。用户无需运行命令。

运行方式为 `python3 -I -B /绝对路径/goals.py 动作 [编号]`。需要数据时通过标准输入提供一个 UTF-8 JSON 对象。用带引号的 here-document 或标准 JSON 序列化，避免把用户文本变成命令。不带输入的动作无需管道。标准输出为 JSON，出错退出 1。只保存必要脱敏内容，避免密钥、原始专利、全文日志。例子中的编号和证据不能当成本次事实。

## 常用动作

- `status` 返回当前活动卡或 none。`status G编号` 可查非活动卡。`list` 列本工作区近期卡片。`history G编号` 按新到旧读动作、原始输入和当时的工作区标记。列表、历史、想法可用 `--limit 20` 取最近记录，默认 10。只读操作和 lint 不建库。
- `capture` 输入 `{"text":"以后支持 PDF","kind":"note"}`。可选 `source` 为刚核实的当前卡完整 ref。kind 选 note、todo 或 seed。seed 必须有 trigger。未关联的同源同文同类型同条件想法去重。`ideas` 列未关联项，`ideas --all` 包含已关联。`promote I编号` 将未关联想法转待办，不启动。
- `lint` 只接收下方 contract 内部的对象，不含外层的 contract 键。检查字段、占位符和重复项，提示模糊措辞。通过结构检查仍需语义审查。
- `start` 输入示例见下。可选 `idea` 为真实 I 编号，成功后与卡片原子关联。可选 `issue` 为已核实工单的编号或链接。checks 是从 1 开始编号的非空字符串列表。limits、probe 可选。每项默认必验。仅当原始验收明确给出适用条件时，才可在 contract 内给出 conditional 序号列表，如 `"conditional":[2]`，同时在第 2 项写明条件。至少保留一项必验。禁止用新卡覆盖已有活动卡。

```json
{"contract":{"outcome":"恢复后显示真实进展","checks":["受理后未运行时显示排队，不显示执行中","后台已推进时显示当前阶段，双击只入队一次"],"limits":["保留额度和幂等规则"],"probe":"先查后台计数是否增长，增长即排除未入队假设"},"plan":"对齐后端状态与页面展示","next":"检查同一任务的响应和进度事件"}
```

## 更新卡片

以下每条命令都需要刚刚读取或上次写入返回的完整 ref，例如 `checkpoint G0123456789@1`。同一卡每次写入会返回新 ref。版本冲突先回读，核对差异，不能盲目覆盖。写入后核对回执，必要时读 status。数字序号按当前 checks 排序。

- `checkpoint REF` 输入 `{"progress":"已复现排队状态，页面修正尚未验证","next":"补测双击与接续","evidence":[{"check":1,"result":"fail","proof":"夹具 A 在仅受理时仍显示执行中"}]}`。evidence 可省略，有则每项含 check、result、proof。result 用 pass、fail、pending、na。仅预先标明 conditional 且条件不成立的项可用 na。proof 写实际输入、版本、观察或具体不适用依据，不能只填“通过”。同一现场可分次补证，现场变化后下次传证据会替换旧证据。旧记录仍可查 history。
- `change REF` 输入 `{"reason":"用量持续增长，放弃重写队列","impact":"保留轮询，旧重试改动需隔离。重新验收页面和重复点击","plan":"修正状态映射","next":"对照三种显示状态"}`。如果修改结果、验收或限制，另传**完整** contract 和 decision（用户明确决定原意）。不要把候选计划误当用户授权。change 后证据归零。
- `wait REF` 或 `park REF` 输入 `{"reason":"等待用户选择验收口径","next":"口径确定后按相同输入复测","progress":"基线见项目性能记录"}`。progress 可选。`resume REF` 无输入，恢复时必须没有别的活动卡。
- `finish REF` 无输入。须当前现场所有必要验收通过，其余项有不适用依据，至少一项实际通过。失败、pending、缺证据、工作区标记变化均不能结案。标记只比较 Git 分支、HEAD、暂存记录和变更文件元数据，不能检测所有内容变化、忽略文件或外部服务。非 Git 目录仅记录目录，需自行核实现场。open_checks 是当前仍需核验的序号。脚本不跑测试，不判断证据是否真实，不写 Linear 或操作原生 Goal。

存储在当前用户的 `$XDG_STATE_HOME/codex-goal-workflow/`，默认 `~/.local/state/codex-goal-workflow/`。以 Git 公共目录绝对路径的散列区分仓库，想法跨关联工作树可查，卡片按工作树隔离。非 Git 项目按启动目录隔离。只在当前机器恢复。若权限不足、工作区不符或脚本不可用，明确告知未保存，保留精简交接文本，不切换到外部写入。
