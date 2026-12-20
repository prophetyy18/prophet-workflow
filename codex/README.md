# Codex 开发目标与任务交接

在开发项目里正常说话就可以了。只想试一下时，开一个新会话，说“我猜导出慢是串行造成的。帮我定一个可以验证的目标，先只给草稿”。预期会得到一个区分假设与验收的目标。没有足够依据时，先得到一项有明确产物的调查任务。

## 你可以这样说

| 在开发中说 | Codex 会按哪些指令处理 | 保存结果 |
|---|---|---|
| “恢复好像失败了。把问题写成一个目标，先别动代码。” | [write-goal](plugins/goal-workflow/skills/write-goal/SKILL.md) 查现状，区分用户要的结果和猜测的根因，交稿前自检 | 只给草稿 |
| “这个目标有没有可能测试过了，用户还是觉得卡住？” | [review-goal](plugins/goal-workflow/skills/review-goal/SKILL.md) 找能蒙混过关的场景，补充区分性检查 | 只给结论与修订建议 |
| “按这版跟踪，先查后台进度。换会话时我要能接着做。” | [manage-goal](plugins/goal-workflow/skills/manage-goal/SKILL.md) 建立本地任务卡，保存已验证的进展及下一步 | 一个工作树只保留一张活动卡 |
| “突然想到也可以导出 PDF，先记一下，继续做恢复。” | [capture-idea](plugins/goal-workflow/skills/capture-idea/SKILL.md) 单独记录想法，有关时关联来源 | 收件箱新增一条，原任务范围不变 |
| “日志显示后台已经在推进了，改查页面提示。” | [change-plan](plugins/goal-workflow/skills/change-plan/SKILL.md) 查证后评估半成品去留，保留验收，记录换方案的理由 | 已跟踪任务留下变更历史，重新验收 |
| “保存进度，我要换个会话。” → 在原项目里说“接着上次做。” | manage-goal 读取卡片并核对 Git 现场，只补读需要的历史 | 恢复到最小可执行的下一步 |

**两句话的区别**　“PDF 以后做可行吗”只讨论。“先记一下 PDF”会保存。“这次也必须导出 PDF”会触发范围与验收变更检查。中途确认了新事实，Codex 应当先核实它对原假设的影响。只有原目标与约束不变时，才可在授权范围内自主更换实现。

## 怎样协同

`routing.md` 中的一小段中文规则被合并到用户级 `AGENTS.md`。它按意图选择入口，具体步骤放在各自的 `SKILL.md` 里。同一轮只按相对路径读取还需要的部分，沿用已确认的信息。一次“写目标并在本地跟踪”通常经过 `write-goal → review-goal → manage-goal`。临时插入的独立想法只经过 `capture-idea`。没有常驻进程、后台监听器或隐藏的第二个模型。

Codex CLI 0.176.0 起，默认初始列表通常只提供名称和位置。短规则为中文请求补充选择依据，避免每次加载五篇长说明。选择取决于模型、当前会话的指令和工具权限，仍可能漏选。需要指定时直接用 `$write-goal` 等名称。官方资料说明了 [Skill 的选择机制](https://learn.chatgpt.com/docs/build-skills)、[AGENTS.md 的加载顺序](https://learn.chatgpt.com/docs/agent-configuration/agents-md) 和 [插件结构](https://learn.chatgpt.com/docs/build-plugins)。

## 另一个环境怎样安装

在**运行 Codex 的那台机器上**操作。SSH 开发通常是在远端。建议使用 Linux 或 macOS、Python 3.10+ 和 Git。安装器和记录脚本只依赖 Python 标准库。下列两种方式选一种。已安装的机器无需再执行。

### A　保留简短技能名，推荐给个人使用

在放有 ZIP 的目录执行。先解压到一个新的目录，避免覆盖自己编辑的源码。

```bash
python3 -m zipfile -e codex-goal-workflow-1.0.0.zip ./goal-tools
cd goal-tools/codex-goal-workflow
python3 kit.py check
python3 kit.py install
```

- 会复制五个目录到 `$CODEX_HOME/skills` 并合并有起止标记的规则。没有设置 `CODEX_HOME` 时使用 `~/.codex`。用户级规则适用于该环境中的项目。无需打开插件市场。
- 检测到同名的其他版本时默认停止。核对差异后，确实要整体替换已有同名目录可用 `python3 kit.py install --replace`。旧目录和已有全局说明会先备份到 `$CODEX_HOME/goal-workflow/backups/`。
- 已有非空 `AGENTS.override.md` 会覆盖普通全局说明。此时安装器会保留原配置并提示冲突。应先整合全局说明或按现有管理方式手动部署技能与规则。
- 开新会话。如列表尚未刷新，重启远端 Codex 再看 `/skills`。可以要求“只读检查这五个技能的入口和分流规则是否存在”。日常使用无需指定名字。
- 还原最近一次安装可在包根目录运行 `python3 kit.py restore`。脚本会检查待恢复文件是否又被手动编辑。还原不清除本地任务数据。

### B　作为一个原生 Codex 插件分发

在没有同名独立 Skill 的环境中解压，进入同一个包根目录。保留该目录供 Codex 读取本地市场。以下命令已在 Codex CLI 0.177.4 验证。

```bash
codex plugin marketplace add "$PWD"
codex plugin add goal-workflow@goal-tools-local
python3 kit.py route-plugin
```

前两行注册本地市场并安装一个插件。第三行只加入带插件名前缀的分流规则，入口会显示为 `goal-workflow:write-goal` 等。插件清单本身不会写入全局指令。无需上传 ZIP 或把仓库公开。切换方式前先恢复原安装。撤销方式 B 时依次运行以下命令。

```bash
python3 kit.py restore
codex plugin remove goal-workflow@goal-tools-local
codex plugin marketplace remove goal-tools-local
```

## 怎样自己改、测试和打包

把解压后的 `codex-goal-workflow` 当作可编辑源码。安装后的各个技能目录是副本。改动应先写回源码，否则重新打包看不到改动。

```text
codex-goal-workflow/
  .agents/plugins/marketplace.json           本地市场目录
  plugins/goal-workflow/
    .codex-plugin/plugin.json               名称、版本、技能路径
    skills/
      write-goal/                           写目标与教学案例
      review-goal/                          审查语义与证据
      capture-idea/                         临时想法
      change-plan/                          变更与复验
      manage-goal/                          任务状态、脚本与接口说明
  routing.md                                中文选择规则
  kit.py                                    安装、恢复、检查、打包
  tests/test_workflow.py                    临时环境行为测试
```

改使用方式时编辑 `routing.md`，改某一步时编辑对应的 `SKILL.md`。每个技能的 `agents/openai.yaml` 提供界面名称和示例。新增技能或支持文件还要同步 `kit.py` 中的清单。发布新版前修改 `plugins/goal-workflow/.codex-plugin/plugin.json` 里的 `version`。

```bash
python3 kit.py check
python3 -B -m unittest discover -s tests -v
python3 kit.py pack
```

`pack` 默认在包的上一级目录生成 `codex-goal-workflow-版本号.zip` 并打印 SHA256，同版本会替换原 ZIP。可用 `python3 kit.py pack --out ./dist` 指定目录。打包只收录清单文件，包括隐藏目录。它不会收集任务库、会话、安装备份和账户配置。打包不会更新正在使用的版本。方式 A 在源码目录再执行 `python3 kit.py install` 即可应用变更。

## 记录的范围

- **本地卡片**　默认写入 `~/.local/state/codex-goal-workflow/` 下的 SQLite 文件，遵守 `XDG_STATE_HOME`。本机明文存储，只保存必要摘要与证据位置。以 Git 公共目录的实际路径区分仓库，关联的工作树共享想法，分别跟踪任务。非 Git 目录按当前路径区分。更换服务器、移动仓库或另行克隆后不会自动找到旧记录。
- **恢复与验证**　新会话可以从最近成功保存的检查点接手。尚未保存的聊天细节不会自动迁移。卡片版本冲突时必须回读。更换方案会作废原通过记录，历史仍可查。Git 标记只覆盖分支、HEAD、暂存记录和变更文件元数据。忽略文件、外部服务及测试真实性仍须单独核实。详见[本地接口](plugins/goal-workflow/skills/manage-goal/references/local.md)。
- **原生 Goal 和 Linear**　用户明确要求时才使用已有连接和对应工具，详见 [Linear 操作约定](plugins/goal-workflow/skills/manage-goal/references/linear.md)。本地脚本无法替宿主编辑原生 Goal。只写草稿不创建工单，保存本地任务不自动启动原生 Goal，本地验收完成也不会自动关闭工单。

## 设计借鉴

[goalplz](https://github.com/r2gul4r/goalplz) 与 [OpenAI 的 define-goal 历史实现](https://github.com/openai/skills/blob/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/define-goal/SKILL.md) 启发了调查与执行的区分、启动前的冲突检查。[乔木的检查器](https://github.com/joeseesun/qiaomu-goal-meta-skill) 启发了结构检查和语义审查的分工。[Superpowers](https://github.com/obra/superpowers) 与 [OpenSpec](https://github.com/Fission-AI/OpenSpec) 用于参考反证、半成品处理与复验。[GSD](https://github.com/open-gsd/gsd-core) 与 [Beads](https://github.com/gastownhall/beads) 启发了想法分类和来源关联。[GoalBuddy](https://github.com/tolimarchuk/goalbuddy) 启发了把等待与完成分开处理。运行时无需安装这些项目。
