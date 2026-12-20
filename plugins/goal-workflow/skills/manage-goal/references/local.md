# 本地记录

从项目目录运行 `python3 -I -B 本包/manage-goal/scripts/goals.py 动作 [编号]`。脚本用绝对路径。数据通过标准输入传一个脱敏 JSON 对象，避免 shell 插值。绑定项目写入会自动同步 Linear，原始 proof 和 probe 不发送。仅本地加 --local。冲突先回读。

- brief 取摘要，status 取详情，均可指定 G 编号。list 列本工作树任务。history G编号 查变更。列表支持 --limit。
- capture 接收 text、kind（note/todo/seed）、可选 source（当前任务完整 ref）。seed 需 trigger。ideas 加 --all 可含已关联想法。promote I编号 转待办。
- start 建本地卡，可附已核实的 issue 或 idea 编号。lint 只接收下例 contract 内层。checks 按序从 1 编号，默认必验。仅原需求有明确条件的项可预列在 conditional 序号列表。
```json
{"contract":{"outcome":"恢复进度可见","checks":["仅受理时显示排队","执行后显示真实阶段"],"limits":["额度规则不变"],"probe":"先看用量是否增长"},"plan":"核对状态映射","next":"复现排队"}
```

以下动作带最近返回的完整 ref，如 `checkpoint G0123456789@1`。每次写入版本递增。按 linear.state 分开确认远端回执。

- checkpoint 接收 progress、next，可附 evidence 数组，单项如 `{"check":1,"result":"pass","proof":"样例 A 仅受理时显示排队，见验证记录"}`。结论用 pass/fail/pending/na。na 仅限预设条件不成立并给依据。
- change 需 reason、impact、plan、next，修订范围另传完整 contract 和 decision。改方案后重验。
- wait 等决定，park 暂存，均需 reason、next，可附 progress。resume 无输入。
- finish 无输入。需当前现场全部适用项通过，按编号回读。Git 标记可能漏掉外部变化，仍须核对证据。
- 隔离实验用 new 名称，创建独立工作树。检查命令见 [review-goal](../../review-goal/SKILL.md)。
