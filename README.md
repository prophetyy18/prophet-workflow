# Prophet Workflow v3

在 Codex 里用日常对话管理长任务。可以先写一份能验证的目标，开发中单独记下新想法，换会话时只读当前进度。可以为指定仓库启用 Linear 自动同步，其他仓库仍按需建卡。

## 安装到运行 Codex 的机器

SSH 开发时，在远端执行。需要 Python 3.10+，仓库功能需要 Git，增量检查需要 Bash。运行时没有第三方 Python 依赖。

```bash
git clone git@github.com:prophetyy18/prophet-workflow.git
cd prophet-workflow
python3 kit.py check
python3 kit.py install
```

新开一个 Codex 会话。已有仓库请在干净的 main 分支执行 `git pull --ff-only`，然后重新运行安装器。安装器会把五个 Skill 复制到 `$CODEX_HOME/skills`，把[一段分流提示](routing.md)合并到用户级 AGENTS.md。默认 CODEX_HOME 是 `~/.codex`。它不改变模型选择、权限或业务仓库。

## 试一次完整交接

| 直接对 Codex 说 | 预期行为 |
|---|---|
| “我猜导出慢是因为串行，先拟个目标，别动代码。” | [写目标](plugins/goal-workflow/skills/write-goal/SKILL.md) 把串行当成待验证的假设 |
| “这样的验收会漏掉什么？” | [审查](plugins/goal-workflow/skills/review-goal/SKILL.md) 找出例如缓存差异导致的假提速 |
| “按这版在本地跟踪，先测基线。” | [跟踪](plugins/goal-workflow/skills/manage-goal/SKILL.md) 保存范围、验收、证据和下一步 |
| “以后还想导出 PDF，先记一下，继续原任务。” | [收件箱](plugins/goal-workflow/skills/capture-idea/SKILL.md) 独立保存，不把 PDF 加入验收 |
| “计时显示合并占了九成，换条路。” | [调整方案](plugins/goal-workflow/skills/change-plan/SKILL.md) 查证，保留硬约束，标明要重验的内容 |
| “保存进度，我要换会话。” 在同一项目新会话说“接着做。” | 先读简报并检查 Git 现场，按需取证 |

模型根据意图选技能，偶尔可能漏选。可用 `$manage-goal` 等短名明确指定。技能不固定模型、推理强度、角色或调用顺序。原生 Goal 只在明确要求时操作。想法里的触发条件留给日后查看，没有后台监控。

## v3.1 可选的 Linear 自动同步

只绑定要自动管理的仓库。先在 Codex 配好名为 `linear` 的 MCP 并完成 OAuth。告诉 Codex “把这个仓库绑定到我的 Linear 工作区、团队和项目，自动管理开发任务”，说明具体名称。也可以在业务仓库运行以下命令，替换为实际的工作区 ID、项目标识和团队键。

```bash
p="$HOME/.codex/skills/manage-goal/scripts/goals.py"
printf '%s\n' '{"workspace":"WORKSPACE_UUID","project":"P-TEAM-1","team":"TEAM"}' | python3 -I -B "$p" linear-bind
python3 -I -B "$p" linear-status
python3 -I -B "$p" linear-open
```

绑定只写本机，按 Git 公共目录隔离，关联工作树共享绑定。需要团队各有一个 backlog、started、completed 类型的状态。脚本通过 Codex CLI 的 app-server 调用现有 MCP，依赖实验性 RPC，未保存额外令牌。不会启动模型轮次。若子进程或网络受限，可通过[当前会话的 Linear 工具](plugins/goal-workflow/skills/manage-goal/references/linear.md)查重、执行同一份更新并回读。两种途径都需要相应权限。插件模式使用安装目录中同一脚本。

| 对话时机 | 绑定后的动作 |
|---|---|
| “先讨论一下” | 只读，不创建任务 |
| “开始修复排队显示” | 查找关联工单，用指定编号或唯一同标题活动单，否则创建并设为进行中 |
| “先记一下，下次加批量导出” | 想法进入 Backlog，当前任务不变 |
| 有实质进展、方案变化、等待决定或交接 | 更新工单里的 Prophet 段落，保留其他正文，等待时保留当前状态 |
| “接着上次做” | 读取本地摘要并核对工单，缺本地卡时可用 linear-open 找进行中任务 |
| 所有适用项通过并完成验收 | finish 后才设置完成，回读确认 |

只有 Codex 实际执行记录动作时才触发同步。没有常驻监控或定时轮询。明确说“只在本地记录”使用 `--local`，该卡后续也留在本地。绑定前的旧卡不会自动发布。工单用目标、验收、进展、变更和下一步等摘要，证据原文、机器路径与现场快照留在本机。请使用脱敏内容，敏感字符串检查有限。

若收到 pending，本地已保存，远端未确认。用 `linear-status` 查 pending_keys，在原工作树用 `linear-sync 本地编号` 补发最新摘要。重试会先查创建标记。遇到远端修改、重名歧义或无法核实的创建结果会保留待处理项，用户解决冲突并同意续传后，可用 `linear-sync 本地编号 --issue 工单编号 --reviewed-at 最新的updatedAt` 重新核对版本并补发。用 `linear-off` 停止该仓库自动同步。不会删除远端数据。

## 只在需要时使用工具

安装后的 Skill 自带完整工具。想在终端使用同一套命令，可在独立虚拟环境里运行 `python3 -m pip install .`，获得 `prophet`。仅安装 Python 包不会安装 Codex 技能。

| 命令 | 适用场景 |
|---|---|
| `prophet brief` / `prophet status` | 交接摘要 / 完整本地卡片。旧证据按需查 history |
| `prophet ideas` | 当前仓库尚未关联任务的想法 |
| `prophet lint` | 从标准输入读[目标 JSON](plugins/goal-workflow/skills/manage-goal/references/local.md)，检查结构和模糊措辞 |
| `prophet check --file spec.md` | 已有 Markdown 规格，检查 Change、Outcome、Verify by 三项 |
| `prophet baseline` → `prophet gates` | 在改动前记录项目既有问题，在改动后对比 |
| `prophet new experiment` | 在干净的独立工作树试另一条路径，创建 codex/experiment 分支，不复制未提交内容 |

增量检查只用于已有明确命令的项目。在项目根目录的 `.prophet/gates.txt` 中每行写一条受信任的 Bash 命令，例如 `python3 -m pytest -q`。先检查文件再运行。基线写入 `.prophet/baseline.json`，不要提交。没有基线时检查失败会返回非零。比较依据是可识别的 Ruff、pytest、mypy 和通用诊断，行号移动可能算新增。空配置、命令列表变化、未知失败和损坏的基线均需核查。不要用本次失败覆盖旧基线。没有新增问题仍需验收实际产物。

## 数据与升级

- 从 Goal Workflow 1.x 升级沿用数据库、短名、插件标识和安装记录。任务和想法存放在 `$XDG_STATE_HOME/codex-goal-workflow/`，默认位于 `~/.local/state/` 下。以 Git 公共目录绝对路径区分仓库，同仓库的工作树共享想法，各有一张活动卡。非 Git 按目录隔离。换机器或移动目录不会自动迁移。
- 记录保存脱敏摘要。改方案、验收或 Git 现场标记变化后须复验。标记只比较分支、HEAD、暂存信息及变更文件元数据，不能判断外部服务、忽略文件或证据真实性。最后一次保存之后的聊天内容不保证可恢复。
- 从 Prophet v2 升级保留既有规格与检查文件。无需初始化、固定角色、轮次日志或单独的决策文件。旧文件不自动删除或导入。原 `status` 现在读取本地任务。旧 `python -m tools.prophet` 改用 `prophet`，原 `init` 已移除。
- 安装前自动备份受影响的文件到 `$CODEX_HOME/goal-workflow/backups/`。已有未管理的同名目录时先检查差异，只有确认整体替换才用 `install --replace`。用 `python3 kit.py restore` 撤销最近一次安装，保留任务。非空的 AGENTS.override.md 需按原环境手动合并规则。

## 打包与插件

在源码根目录运行 `python3 kit.py pack --out dist`，获得可再次安装的 ZIP。只打包明确列出的文件。重新发布前同步 pyproject.toml 与插件清单中的版本号。

另一种安装方式是本地 Codex 插件。只选一种安装方式，避免重复。保留此目录，在无同名独立技能的环境执行以下命令。

```bash
codex plugin marketplace add "$PWD"
codex plugin add goal-workflow@goal-tools-local
python3 kit.py route-plugin
```

最后一行安装带命名空间的分流提示。撤销可先运行 `python3 kit.py restore`，再运行 `codex plugin remove goal-workflow@goal-tools-local` 和 `codex plugin marketplace remove goal-tools-local`。
