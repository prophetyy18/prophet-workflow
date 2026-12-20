#!/usr/bin/env python3
"""Local goal cards, idea inbox and opt-in Linear delivery."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .verify import _vague_hits

Data = dict[str, Any]

READ = ("brief", "status", "list", "ideas", "history")
WRITE = ("capture", "promote", "start", "checkpoint", "change", "park", "wait", "resume", "finish")
NO_INPUT = READ + ("resume", "finish", "promote")


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def clean(value: Any, key: str, limit: int = 1500) -> str:
    require(isinstance(value, str) and value.strip(), f"{key} 需要非空文本")
    require(len(value) <= limit, f"{key} 超过 {limit} 字，请用摘要或证据位置")
    return str(value).strip()


def fields(data: Any, allowed: str) -> None:
    require(isinstance(data, dict), "输入应为 JSON 对象")
    unknown = set(data) - set(allowed.split())
    require(not unknown, "不支持的字段 " + ", ".join(sorted(unknown)))


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def meaningful(value: Any, key: str) -> str:
    s = clean(value, key)
    require(
        not re.fullmatch(
            r"(?i)(?:[-.?…]+|todo|tbd|n/?a|unknown|待定|待补充|待确认|待验证|无|略|<[^>]+>)", s
        ),
        f"{key} 只有占位符",
    )
    return s


def contract(data: Any) -> Data:
    fields(data, "outcome checks limits probe conditional")
    goal: Data = {"outcome": meaningful(data.get("outcome"), "outcome")}
    for k in ("checks", "limits"):
        values = data.get(k, [])
        require(
            isinstance(values, list) and (k != "checks" or values), f"{k} 需要列表，checks 不能为空"
        )
        goal[k] = [meaningful(v, k) for v in values]
        require(len(set(goal[k])) == len(goal[k]), f"{k} 有重复项")
    if "conditional" in data:
        indices = data["conditional"]
        require(
            isinstance(indices, list)
            and all(type(i) is int and 1 <= i <= len(goal["checks"]) for i in indices),
            "conditional 需要有效的验收序号列表",
        )
        require(
            len(indices) == len(set(indices)) < len(goal["checks"]),
            "请去除重复序号并保留至少一项必要验收",
        )
        goal["conditional"] = sorted(indices)
    if "probe" in data:
        goal["probe"] = meaningful(data["probe"], "probe")
    return goal


def lint(goal: Data) -> Data:
    warnings = []
    for i, check in enumerate(goal["checks"], 1):
        if (
            len(check) < 6
            or _vague_hits(check)
            or re.search(
                r"大家觉得|尽量|明显更|基本正常|差不多|满意即可|看起来|待定|as appropriate|looks? good",
                check,
                re.I,
            )
        ):
            warnings.append(f"第 {i} 项请核对是否有可观测的通过标准")
    if _vague_hits(goal["outcome"]):
        warnings.append("目标包含模糊表述，请用验收场景界定")
    if not goal["limits"]:
        warnings.append("确认有没有不可改变的行为或本次不做的内容")
    if "probe" not in goal:
        warnings.append("如有关键假设，补充能推翻它的检查")
    return {"valid_structure": True, "warnings": warnings, "semantic_review": "仍需按原始需求审查"}


def git(*args: str) -> bytes:
    return subprocess.run(
        ["git", "--no-optional-locks", *args],
        check=True,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=25,
    ).stdout


def workspace() -> tuple[Path, Path, bool]:
    here = Path.cwd()
    try:
        root = Path(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()
        common = Path(os.fsdecode(git("rev-parse", "--git-common-dir").rstrip(b"\n"))).resolve()
    except (subprocess.CalledProcessError, FileNotFoundError):
        require(
            not any((d / ".git").exists() for d in [here, *here.parents]),
            "无法识别 Git 仓库，未切换到其他记录",
        )
        return here, here, False
    return root, common, True


def snapshot(root: Path, is_git: bool) -> Data:
    # A change indicator, not a substitute for tests. Never store diff contents.
    if not is_git:
        return {"root": str(root), "git": False}
    try:
        head = git("rev-parse", "--verify", "HEAD").strip().decode()
    except subprocess.CalledProcessError:
        head = None
    branch = (
        os.fsdecode(git("rev-parse", "--abbrev-ref", "HEAD").strip())
        if head
        else os.fsdecode(git("symbolic-ref", "--short", "HEAD").strip())
    )
    status = git("-C", str(root), "status", "--porcelain=v1", "--no-renames", "-z", "-uall")
    digest = hashlib.sha256(status)
    entries = status.rstrip(b"\0").split(b"\0") if status else []
    if entries:
        digest.update(
            git("-C", str(root), "diff", "--cached", "--raw", "--no-abbrev", "--no-ext-diff", "-z")
        )
        for entry in entries:
            try:
                info = (root / os.fsdecode(entry[3:])).lstat()
                digest.update(f"{info.st_size}:{info.st_mtime_ns}:{info.st_mode}".encode())
            except FileNotFoundError:
                pass
    return {
        "root": str(root),
        "branch": branch,
        "head": head,
        "dirty": len(entries),
        "stamp": digest.hexdigest()[:24],
    }


SCHEMA = """
CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY, tree TEXT NOT NULL, state TEXT NOT NULL, version INTEGER NOT NULL,
    body TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS active_tree ON goals(tree) WHERE state='active';
CREATE TABLE IF NOT EXISTS events (
    goal TEXT NOT NULL, version INTEGER NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL,
    updated TEXT NOT NULL, PRIMARY KEY(goal,version)
);
CREATE TABLE IF NOT EXISTS ideas (
    id TEXT PRIMARY KEY, source TEXT, kind TEXT NOT NULL, text TEXT NOT NULL, trigger TEXT NOT NULL,
    linked TEXT, created TEXT NOT NULL
);
"""


def store_path(common: Path) -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state").expanduser()
    require(base.is_absolute(), "XDG_STATE_HOME 需要绝对路径")
    key = hashlib.sha256(os.fsencode(common)).hexdigest()[:24]
    return base / "codex-goal-workflow" / (key + ".sqlite3")


def db_open(path: Path, reading: bool) -> sqlite3.Connection:
    if reading and path.exists():
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    elif reading:
        db = sqlite3.connect(":memory:")
        db.executescript(SCHEMA)
    else:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        db.executescript(SCHEMA)
    db.row_factory = sqlite3.Row
    return db


def make_id(prefix: str) -> str:
    return prefix + secrets.token_hex(5)


def ref(row: sqlite3.Row) -> str:
    return f"{row['id']}@{row['version']}"


def check_receipts(receipts: Any, goal: Data) -> Data:
    count = len(goal["checks"])
    require(isinstance(receipts, list) and receipts, "evidence 应是非空列表")
    result = {}
    for item in receipts:
        fields(item, "check result proof")
        i, verdict = item.get("check"), item.get("result")
        require(type(i) is int and 1 <= i <= count, "check 使用从 1 开始的验收序号")
        require(str(i) not in result, f"第 {i} 项证据重复")
        require(
            verdict in ("pass", "fail", "pending", "na"), "result 应为 pass / fail / pending / na"
        )
        require(
            verdict != "na" or i in goal.get("conditional", []),
            f"第 {i} 项为必要验收，不能标为不适用",
        )
        proof = meaningful(item.get("proof"), "proof")
        require(
            not re.fullmatch(r"(?i)ok|pass(ed)?|done|完成|通过|成功|不适用|是|true", proof),
            "请给出具体证据或不适用依据",
        )
        result[str(i)] = {"result": verdict, "proof": proof}
    return result


def gaps(body: Data, current: Data) -> list[int]:
    goal = body["contract"]
    checks = range(1, len(goal["checks"]) + 1)
    if body.get("tested_at") != current:
        return list(checks)
    missing = []
    for i in checks:
        verdict = body["evidence"].get(str(i), {}).get("result")
        if verdict != "pass" and not (verdict == "na" and i in goal.get("conditional", [])):
            missing.append(i)
    return missing


def view(row: sqlite3.Row, current: Data) -> Data:
    body = json.loads(row["body"])
    return dict(
        ref=ref(row),
        state=row["state"],
        updated=row["updated"],
        **body,
        checkout_changed=body["workspace"] != current,
        open_checks=gaps(body, current),
    )


def run(
    db: sqlite3.Connection,
    root: Path,
    is_git: bool,
    action: str,
    target: str | None,
    data: Data,
    limit: int,
    show_all: bool,
) -> Data | list[Data]:
    tree = str(root)
    active = db.execute("SELECT * FROM goals WHERE tree=? AND state='active'", (tree,)).fetchone()
    if action == "list":
        rows = db.execute(
            "SELECT * FROM goals WHERE tree=? ORDER BY state='active' DESC,updated DESC,rowid DESC LIMIT ?",
            (tree, limit),
        )
        return [
            {
                "ref": ref(r),
                "state": r["state"],
                "outcome": json.loads(r["body"])["contract"]["outcome"],
                "updated": r["updated"],
            }
            for r in rows
        ]
    if action == "ideas":
        sql = "SELECT * FROM ideas WHERE linked IS NULL OR ? ORDER BY rowid DESC LIMIT ?"
        return [dict(r) for r in db.execute(sql, (show_all, limit))]
    if action == "capture":
        fields(data, "kind text trigger source")
        kind = data.get("kind", "note")
        require(kind in ("note", "todo", "seed"), "kind 需要 note / todo / seed")
        text = clean(data.get("text"), "text")
        trigger = clean(data.get("trigger"), "trigger") if kind == "seed" else ""
        require(kind == "seed" or "trigger" not in data, "带触发条件请用 seed")
        source = data.get("source")
        if source is not None:
            require(
                active and source == ref(active), "来源不是当前任务或版本已变化，请重新查看 status"
            )
            source = active["id"]
        record = db.execute(
            "SELECT * FROM ideas WHERE linked IS NULL AND text=? AND kind=? AND trigger=? AND source IS ?",
            (text, kind, trigger, source),
        ).fetchone()
        if record:
            return {"duplicate": True, **dict(record)}
        key = make_id("I")
        db.execute(
            "INSERT INTO ideas VALUES(?,?,?,?,?,NULL,?)", (key, source, kind, text, trigger, now())
        )
        return {
            "duplicate": False,
            **dict(db.execute("SELECT * FROM ideas WHERE id=?", (key,)).fetchone()),
        }
    if action == "promote":
        row = db.execute("SELECT * FROM ideas WHERE id=? AND linked IS NULL", (target,)).fetchone()
        require(row, "未找到该未关联的想法")
        db.execute("UPDATE ideas SET kind='todo' WHERE id=?", (target,))
        return dict(db.execute("SELECT * FROM ideas WHERE id=?", (target,)).fetchone())

    current = snapshot(root, is_git)
    if action == "start":
        require(not active, "当前工作区已有活动卡，先查看 status，不能覆盖")
        fields(data, "contract plan next idea issue")
        key, version, state = make_id("G"), 1, "active"
        body = {
            "contract": contract(data.get("contract")),
            "plan": meaningful(data.get("plan"), "plan"),
            "evidence": {},
            "next": meaningful(data.get("next"), "next"),
        }
        if "issue" in data:
            body["issue"] = clean(data["issue"], "issue", 350)
        if "idea" in data:
            idea = clean(data["idea"], "idea", 40)
            changed = db.execute(
                "UPDATE ideas SET linked=? WHERE id=? AND linked IS NULL", (key, idea)
            )
            require(changed.rowcount == 1, "想法未找到或已有目标，请先查 ideas --all")
            body["idea"] = idea
    else:
        row = (
            active
            if target is None
            else db.execute(
                "SELECT * FROM goals WHERE id=? AND tree=?", (target.split("@")[0], tree)
            ).fetchone()
        )
        if action in ("status", "brief") and target is None and not row:
            return {"state": "none", "workspace": current}
        require(row, "当前工作区没有该目标，先查看 list 或 status")
        if action == "brief":
            card = view(row, current)
            summary: Data = {
                k: card[k]
                for k in (
                    "ref",
                    "state",
                    "open_checks",
                    "checkout_changed",
                    "issue",
                    "reason",
                    "next",
                )
                if k in card
            }
            summary["outcome"] = card["contract"]["outcome"]
            summary["limits"] = card["contract"]["limits"]
            summary["branch"] = current.get("branch")
            for k in ("progress", "plan"):
                if k in card:
                    text = card[k]
                    summary[k] = text[:240] + ("…" if len(text) > 240 else "")
            if "last_change" in card:
                summary["change_reason"] = card["last_change"]["reason"][:240]
            summary["checks"] = {
                str(i): card["contract"]["checks"][i - 1] for i in card["open_checks"]
            }
            return summary
        if action == "status":
            return view(row, current)
        key = row["id"]
        if action == "history":
            events = db.execute(
                "SELECT * FROM events WHERE goal=? ORDER BY version DESC LIMIT ?", (key, limit)
            )
            return [
                dict(
                    version=e["version"],
                    action=e["action"],
                    updated=e["updated"],
                    detail=json.loads(e["detail"]),
                )
                for e in events
            ]
        require(ref(row) == target, "版本过期或缺失，请重新读取 status 并核对变化")
        version, state, body = row["version"] + 1, row["state"], json.loads(row["body"])
        if action == "resume":
            require(
                state in ("parked", "waiting") and not active,
                "只能恢复已暂存或等待中的任务，当前不能有其他活动卡",
            )
            state = "active"
            body.pop("reason", None)
        else:
            require(state == "active", "只能更新活动卡，不能覆盖已完成或已交接的记录")
        if action in ("park", "wait"):
            fields(data, "reason next progress")
            state = "parked" if action == "park" else "waiting"
            body["reason"] = clean(data.get("reason"), "reason")
            body["next"] = meaningful(data.get("next"), "next")
            if "progress" in data:
                body["progress"] = clean(data["progress"], "progress")
        elif action == "change":
            fields(data, "reason plan impact next contract decision")
            if "contract" in data:
                meaningful(data.get("decision"), "decision")
                body["contract"] = contract(data["contract"])
            body["plan"] = meaningful(data.get("plan"), "plan")
            body["next"] = meaningful(data.get("next"), "next")
            body["last_change"] = {k: meaningful(data.get(k), k) for k in ("reason", "impact")}
            if "decision" in data:
                body["last_change"]["decision"] = meaningful(data["decision"], "decision")
            body["evidence"] = {}
            body.pop("tested_at", None)
            body.pop("progress", None)
        elif action == "checkpoint":
            fields(data, "progress next evidence")
            body["progress"] = clean(data.get("progress"), "progress")
            body["next"] = meaningful(data.get("next"), "next")
            if "evidence" in data:
                if body.get("tested_at") != current:
                    body["evidence"] = {}
                body["evidence"].update(check_receipts(data["evidence"], body["contract"]))
                body["tested_at"] = current
        elif action == "finish":
            require(
                "tested_at" not in body or body["tested_at"] == current,
                "现场已变化，请核对差异并重新验收",
            )
            missing = gaps(body, current)
            require(not missing, "不能完成，缺少有效验收 " + str(missing))
            require(
                any(item["result"] == "pass" for item in body["evidence"].values()),
                "不能以全部不适用结案",
            )
            state = "done"
            body["next"] = None

    body["workspace"] = current
    stamp = now()
    if action == "start":
        db.execute(
            "INSERT INTO goals VALUES(?,?,?,?,?,?)", (key, tree, state, version, dump(body), stamp)
        )
    else:
        db.execute(
            "UPDATE goals SET state=?,version=?,body=?,updated=? WHERE id=?",
            (state, version, dump(body), stamp, key),
        )
    db.execute(
        "INSERT INTO events VALUES(?,?,?,?,?)",
        (key, version, action, dump({**data, "workspace": current}), stamp),
    )
    saved = db.execute("SELECT * FROM goals WHERE id=?", (key,)).fetchone()
    return {
        "ref": ref(saved),
        "state": saved["state"],
        "open_checks": gaps(body, current),
        "next": body["next"],
    }


def add_commands(sub: argparse._SubParsersAction[Any]) -> None:
    from .linear import COMMANDS

    for action in COMMANDS:
        parser = sub.add_parser(action)
        if action == "linear-session":
            parser.add_argument("target", help="pending G or I id with version")
        if action == "linear-sync":
            parser.add_argument("target", help="pending G or I id")
            parser.add_argument("--issue", help="reviewed issue identifier")
            parser.add_argument("--reviewed-at", help="exact Linear updatedAt just reviewed")
    for action in ("lint",) + READ + WRITE:
        parser = sub.add_parser(action)
        if action in WRITE:
            parser.add_argument(
                "--local", action="store_true", help="keep this record local permanently"
            )
        if action in ("brief", "status", "history"):
            parser.add_argument("target", nargs="?")
        elif action in WRITE and action not in ("start", "capture"):
            parser.add_argument("target", help="G…@version or idea I…")
        if action in ("list", "ideas", "history"):
            parser.add_argument("--limit", default=10, type=int, choices=range(1, 101), metavar="N")
        if action == "ideas":
            parser.add_argument("--all", action="store_true")


def run_action(args: argparse.Namespace) -> Any:
    from . import linear

    action = args.action
    data = (
        json.loads(sys.stdin.read())
        if action in ("linear-bind", "linear-session", "lint")
        or (action in WRITE and action not in NO_INPUT)
        else {}
    )
    if action == "lint":
        return lint(contract(data))
    os.umask(0o077)
    root, common, is_git = workspace()
    path = store_path(common)
    reading = action in READ or action in ("linear-open", "linear-status")
    with closing(db_open(path, reading)) as db, db:
        if not reading:
            db.executescript(linear.SCHEMA)
        if action == "linear-session":
            require(
                "@" in args.target and args.target.partition("@")[2].isdigit(), "请传入带版本的 ref"
            )
            require(isinstance(data, dict), "会话输入需为 JSON 对象")
            return linear.sync(db, root, args.target, session=data)
        if action == "linear-sync":
            return linear.sync(db, root, args.target, args.issue, args.reviewed_at)
        db.execute("BEGIN" if reading else "BEGIN IMMEDIATE")
        if action == "linear-bind":
            require(is_git, "仅支持绑定 Git 仓库")
            return linear.bind(db, data)
        if action == "linear-off":
            config = linear.config(db)
            if config:
                config["enabled"] = False
                db.execute("UPDATE linear_config SET config=?", (dump(config),))
            return {"enabled": False}
        if action == "linear-status":
            binding = linear.status(db, str(root))
            if binding.get("pending_keys"):
                binding["outbox"] = [linear.pending_info(db, k) for k in binding["pending_keys"]]
            return binding
        if action == "linear-open":
            return linear.opened(db, str(root))
        result = run(
            db,
            root,
            is_git,
            action,
            getattr(args, "target", None),
            data,
            getattr(args, "limit", 10),
            getattr(args, "all", False),
        )
        if isinstance(result, dict):
            if action in ("brief", "status"):
                info = linear.status(db, str(root), result.get("ref", "").split("@")[0])
                if info["enabled"]:
                    result["linear"] = info
            if action in WRITE:
                key = linear.enqueue(db, str(root), action, result, args.local)
                if key:
                    db.commit()
                    try:
                        result["linear"] = linear.sync(db, root, key)
                    except (
                        ValueError,
                        OSError,
                        sqlite3.Error,
                        KeyError,
                        TypeError,
                        IndexError,
                        subprocess.SubprocessError,
                    ) as exc:
                        db.rollback()
                        result["linear"] = {
                            "state": "pending",
                            "key": key,
                            **linear.pending_info(db, key),
                            "reason": str(exc)[:200],
                        }
        return result
