# Changelog

## 3.1.0

- Per-repository Linear opt-in through Codex MCP. Sync started work, ideas, checkpoints, plan changes and verified completion.
- Queue failed updates locally, check for remote changes and verify writes. Support local-only records and read-only remote discovery.

## 3.0.0

- Unified Codex skills and the Python CLI. Five short, optional entry points share local records and verification tools.
- Added compact handoffs, idea capture, evidence checks and regression detection for unusable checks and changed command lists.
- Removed fixed Claude roles, round templates and init. Status reads local task data. Existing project specifications stay readable with check.
- Kept the Goal Workflow 1.x storage layout and installer identifiers. See README.md for upgrade instructions.

## 2.0.0

The loop replaces the state machine. Measurements and reasoning:
`docs/why-v2.md`.

### Added

- Three agents: `builder` (implement a slice, produce a runnable artifact),
  `critic` (attack a candidate, propose the next hypothesis, no verdict and no
  fix permission), `shaper` (write the falsifiable hypothesis, rewrite the spec
  each round, record decisions).
- `.prophet/` convention: `spec.md` (rewritten every round), `LOG.md` (what
  actually happened, append-only), `DECISIONS.md` (choices and why).
- `tools/prophet/`: `init`, `new`, `baseline`, `gates`, `status`, `check`.
- Incremental gate judgement — `baseline` records existing findings, `gates`
  fails only when a slice adds findings. A red baseline blocks nobody.
- `baseline` refuses to record when a gate cannot run at all, since an empty
  baseline would make every later regression invisible.
- Risk tiers (disposable / product / irreversible), assigned by what a slice
  does rather than by which module it lives in.

### Removed

- Task state machine and `todo/config.yaml`. State belongs in git.
- Amendment axis and its four layers. Rewriting a plan is the normal case.
- Structured JSON handoffs. The human now reads an artifact directly.
- Protected-path snapshots. A CI check and a visible diff answer the same
  question without a mechanism to maintain.
- Retirement (`SUPERSEDE`) semantics. Git keeps history on its own.
- The single-active-work lane. Independent slices may proceed at once.
- `workflow.yml` and the whole Layer 1 / 2 / 3 policy split. There is no
  machinery left to parameterize.
- Constitutional and escalation vocabulary. Governance that the project may
  rewrite is not constitutional.

### Changed

- The template no longer ships a controller. A project adapts it by editing its
  own agent files, which is the supported path rather than a fork.
- Runtime dependencies: none. The helper is standard-library only.
