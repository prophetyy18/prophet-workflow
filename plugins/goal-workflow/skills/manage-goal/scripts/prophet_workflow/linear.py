"""Repository opt-in, durable latest-update queue and verified Linear writes."""

from __future__ import annotations

import json
import re
import sqlite3
from hashlib import sha256
from pathlib import Path

from .mcp import LinearMCP
from .records import Data, dump, fields, require, snapshot

SCHEMA = """
CREATE TABLE IF NOT EXISTS linear_config (id INTEGER PRIMARY KEY CHECK(id=1), config TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS linear_queue (
 key TEXT PRIMARY KEY, tree TEXT NOT NULL, version INTEGER NOT NULL,
 item TEXT NOT NULL, issue TEXT, pending INTEGER NOT NULL, attempted INTEGER DEFAULT 0,
 baseline TEXT, url TEXT
);
"""
COMMANDS = (
    "linear-session",
    "linear-bind",
    "linear-status",
    "linear-open",
    "linear-sync",
    "linear-off",
)


def config(db: sqlite3.Connection) -> Data | None:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='linear_config'").fetchone():
        return None
    row = db.execute("SELECT config FROM linear_config").fetchone()
    return json.loads(row[0]) if row else None


def connect(mcp: LinearMCP, cfg: Data) -> None:
    require(mcp.call("get_workspace")["id"] == cfg["workspace"], "Linear 工作区已变化，未同步")


def bind(db: sqlite3.Connection, data: Data) -> Data:
    fields(data, "workspace project team")
    with LinearMCP() as m:
        connect(m, data)
        project = m.call("get_project", query=data["project"])
        team = next((t for t in project["teams"] if data["team"] in (t["key"], t["id"])), None)
        if not team:
            raise ValueError("项目与团队不匹配")
        options = m.call("list_issue_statuses", team=team["id"])
        states = {}
        for kind in ("started", "backlog", "completed"):
            candidates = [s for s in options if s["type"] == kind]
            require(len(candidates) == 1, f"需要唯一的 {kind} 状态")
            states[kind] = candidates[0]["name"]
        cfg = {
            "workspace": data["workspace"],
            "project": project["uuid"],
            "code": project["id"],
            "team": team["id"],
            "prefix": team["key"],
            "states": states,
            "enabled": True,
        }
    previous = config(db)
    if previous:
        require(
            all(cfg[k] == previous[k] for k in ("workspace", "project", "team")),
            "已有不同绑定，避免将原任务写入其他项目",
        )
    db.execute("INSERT OR REPLACE INTO linear_config VALUES(1,?)", (dump(cfg),))
    return cfg


def status(db: sqlite3.Connection, tree: str, key: str | None = None) -> Data:
    cfg = config(db)
    if not cfg or not cfg["enabled"]:
        return {"enabled": False}
    result: Data = {
        "enabled": True,
        "project": cfg["code"],
        "team": cfg["prefix"],
        "workspace": cfg["workspace"],
    }
    result["pending_keys"] = [
        r[0]
        for r in db.execute(
            "SELECT key FROM linear_queue WHERE tree=? AND pending=1 ORDER BY rowid LIMIT 10",
            (tree,),
        )
    ]
    if key:
        row = db.execute(
            "SELECT issue,url,pending FROM linear_queue WHERE key=?", (key,)
        ).fetchone()
        if row:
            result.update(dict(row))
    return result


def compact(text: str) -> str:
    return " ".join(text.split())[:350]


def public_card(row: sqlite3.Row, open_checks: list[int]) -> Data:
    body = json.loads(row["body"])
    goal = body["contract"]
    state = row["state"]
    lines = ["目标　" + compact(goal["outcome"])]
    lines.extend("约束　" + compact(x) for x in goal["limits"])
    for i, check in enumerate(goal["checks"], 1):
        verdict = body["evidence"].get(str(i), {}).get("result")
        mark = (
            ("失败" if verdict == "fail" else "待验")
            if i in open_checks
            else ("不适用" if verdict == "na" else "通过")
        )
        lines.append(f"{i} · {mark}　{compact(check)}")
    if "last_change" in body:
        lines.append(
            "调整　" + compact(body["last_change"]["reason"]) + " → " + compact(body["plan"])
        )
    for k, label in (("progress", "进展"), ("reason", "原因"), ("next", "下一步")):
        if body.get(k):
            lines.append(label + "　" + compact(body[k]))
    return {"title": compact(goal["outcome"])[:160], "lines": lines, "state": state}


def enqueue(
    db: sqlite3.Connection, tree: str, action: str, result: Data, local: bool
) -> str | None:
    cfg = config(db)
    if action == "promote" or not cfg:
        return None
    if not cfg["enabled"]:
        if result.get("ref"):
            db.execute(
                "UPDATE linear_queue SET pending=-1,item='{}' WHERE key=?",
                (result["ref"].split("@")[0],),
            )
        return None
    if local and action == "capture":
        return None
    if action == "capture":
        key = result["id"]
        if result["duplicate"]:
            return None
        version = 1
        item: Data = {
            "title": compact(result["text"])[:160],
            "state": "idea",
            "lines": [compact(result["text"])],
        }
        if result["trigger"]:
            item["lines"].append("再评估条件　" + compact(result["trigger"]))
        source = db.execute(
            "SELECT issue FROM linear_queue WHERE key=? AND pending=0", (result["source"],)
        ).fetchone()
        if source and source["issue"]:
            item["lines"].append("来源　" + source["issue"])
        issue = None
    else:
        key = result["ref"].split("@")[0]
        row = db.execute("SELECT * FROM goals WHERE id=?", (key,)).fetchone()
        body = json.loads(row["body"])
        version = row["version"]
        item = public_card(row, result["open_checks"])
        issue = body.get("issue")
        if issue:
            match = re.search(r"(?:^|/issue/)([A-Za-z0-9]+-\d+)(?:/|$)", issue)
            if match:
                issue = match[1]
        if not local and action == "start" and body.get("idea"):
            idea = db.execute("SELECT * FROM linear_queue WHERE key=?", (body["idea"],)).fetchone()
            if idea and idea["pending"] != -1:
                require(not idea["pending"], "先同步来源想法再转任务")
                require(not issue or issue == idea["issue"], "来源想法已绑定其他工单")
                issue = idea["issue"]
    # Local-only is sticky. Do not accidentally publish pre-binding cards on a later checkpoint.
    if action in ("start", "capture"):
        db.execute(
            "INSERT INTO linear_queue(key,tree,version,item,issue,pending) VALUES(?,?,?,?,?,?)",
            (key, tree, version, dump(item) if not local else "{}", issue, -1 if local else 1),
        )
    else:
        changed = db.execute(
            """UPDATE linear_queue SET version=?,item=?,pending=?
            WHERE key=? AND pending!=-1""",
            (version, dump(item) if not local else "{}", -1 if local else 1, key),
        )
        if not changed.rowcount:
            return None
    return None if local else str(key)


def fingerprint(issue: Data) -> str:
    return sha256(
        dump([issue["title"], issue.get("description"), issue["status"]]).encode()
    ).hexdigest()


def identifier(issue: Data) -> str:
    return str(issue.get("identifier") or issue["id"])


def read_issue(m: LinearMCP, cfg: Data, code: str) -> Data:
    require(re.fullmatch(re.escape(cfg["prefix"]) + r"-\d+", code), "团队工单编号无效")
    issue: Data = m.call("get_issue", id=code)
    return validate_issue(issue, cfg, code)


def validate_issue(issue: Data, cfg: Data, code: str) -> Data:
    require(re.fullmatch(re.escape(cfg["prefix"]) + r"-\d+", code), "团队工单编号无效")
    require(
        identifier(issue) == code
        and issue["teamId"] == cfg["team"]
        and issue.get("projectId") in (cfg["project"], cfg["code"])
        and not issue.get("archivedAt"),
        "工单不在绑定项目内或已归档",
    )
    return issue


def find_issue(m: LinearMCP, cfg: Data, row: sqlite3.Row, item: Data) -> Data | None:
    if row["issue"]:
        return read_issue(m, cfg, row["issue"])
    for query in [row["key"], item["title"]] if row["attempted"] else [item["title"]]:
        page = m.call(
            "list_issues", team=cfg["team"], project=cfg["project"], query=query, limit=20
        )
        matches = [
            x
            for x in page["issues"]
            if x.get("statusType") not in ("canceled", "duplicate")
            and (
                row["key"] in str(x.get("description"))
                or (
                    x["title"].strip() == item["title"]
                    and (row["attempted"] or not x.get("completedAt"))
                )
            )
        ]
        require(not page["hasNextPage"] and len(matches) < 2, "存在多个候选，请核对工单")
        if matches:
            matched = read_issue(m, cfg, identifier(matches[0]))
            if row["attempted"]:
                require(
                    f"Prophet {row['key']} v" in (matched.get("description") or ""),
                    "找不到上次创建标记，未覆盖同名工单",
                )
            return matched
    require(not row["attempted"], "前次创建结果不明，请先核对远端，未重复提交")
    return None


def sync(
    db: sqlite3.Connection,
    root: Path,
    reference: str,
    reviewed_issue: str | None = None,
    reviewed_at: str | None = None,
    session: Data | None = None,
) -> Data:
    key, _, version = reference.partition("@")
    require(bool(reviewed_issue) == bool(reviewed_at), "请同时提供已核对的工单编号和 updatedAt")

    # Commit the local change and creation attempt separately. A lost reply must
    # never cause an unconditional second create. SQLite serializes each send.
    db.execute("BEGIN IMMEDIATE")
    cfg = config(db)
    if not cfg or not cfg["enabled"]:
        raise ValueError("本项目未启用 Linear")
    row = db.execute(
        "SELECT * FROM linear_queue WHERE key=? AND tree=? AND pending=1", (key, str(root))
    ).fetchone()
    if not row:
        return {"state": "nothing-pending"}
    require(not version or version == str(row["version"]), "本地版本已变化，请重新核对")
    item = json.loads(row["item"])
    kind = item["state"]
    if kind == "done":
        goal = db.execute("SELECT body FROM goals WHERE id=?", (key,)).fetchone()
        require(
            json.loads(goal[0])["tested_at"] == snapshot(root, True), "工作区变化，禁止自动关闭"
        )
    lines = item["lines"]
    heading = {
        "waiting": "等待决定",
        "parked": "暂存",
        "done": "已验收",
        "idea": "待评估",
        "active": "执行中",
    }[kind]
    stamp = f"Prophet {key} v{row['version']}"
    end = f"End Prophet {key}"
    block = "\n\n".join([stamp + " · " + heading, *lines, end])
    require(
        not re.search(
            r"(?i)-----BEGIN .*PRIVATE KEY|(?:api[_-]?key|token|password)\s*[:=]|(?:sk-|lin_api_)[\w-]{12,}|/home/|/Users/|/tmp/",
            block,
        ),
        "摘要疑似包含敏感信息，请脱敏",
    )
    # Restricted shells use the host's own MCP tools. The same checks and patch
    # builder are used for both paths. No write is acknowledged on a draft.
    from contextlib import nullcontext

    with LinearMCP() if session is None else nullcontext() as m:
        issue: Data | None
        if m is None:
            assert session is not None
            require(session.get("workspace") == cfg["workspace"], "会话工作区不匹配")
            issue = session["issue"]
            require(issue is None or isinstance(issue, dict), "请提供完整工单对象")
            if issue is None:
                require(
                    not row["issue"] and not row["attempted"] and session.get("searched") is True,
                    "须先查重，已尝试创建的任务只能回读",
                )
            else:
                code = identifier(issue)
                validate_issue(issue, cfg, code)
                require(row["issue"] in (None, code), "工单不匹配")
                if not row["issue"]:
                    marked = f"Prophet {key} v" in (issue.get("description") or "")
                    require(
                        marked or (not row["attempted"] and issue["title"] == item["title"]),
                        "来源不匹配",
                    )
        else:
            connect(m, cfg)
            if reviewed_issue:
                require(row["issue"] in (None, reviewed_issue), "不能改绑其他工单")
                issue = read_issue(m, cfg, reviewed_issue)
                require(issue.get("updatedAt") == reviewed_at, "人工核对后工单已变化")
            else:
                issue = find_issue(m, cfg, row, item)
        target = cfg["states"][
            "backlog" if kind == "idea" else "completed" if kind == "done" else "started"
        ]
        if issue and kind in ("parked", "waiting", "idea"):
            target = issue["status"]
        if issue:
            desc = issue.get("description") or ""
            code = identifier(issue)
            if kind == "idea" and stamp + " ·" not in desc:
                require(
                    issue["status"] == cfg["states"]["backlog"], "同名工单已在执行，先核对想法范围"
                )
            if stamp + " ·" not in desc:
                require(
                    issue.get("statusType") not in ("completed", "canceled", "duplicate"),
                    "远端任务已结束",
                )
                require(
                    reviewed_issue or not row["baseline"] or row["baseline"] == fingerprint(issue),
                    "Linear 已被编辑，请核对差异",
                )
                require(
                    not db.execute(
                        "SELECT 1 FROM linear_queue WHERE issue=? AND key!=? AND key LIKE 'G%' AND pending!=-1",
                        (code, key),
                    ).fetchone(),
                    "已有其他任务绑定此工单",
                )
                foreign = set(re.findall(r"Prophet (G[a-f0-9]{10}) v[0-9]+", desc)) - {key}
                require(not foreign, "远端已有其他任务标记，先核对来源")
                start = f"Prophet {key} v"
                if start in desc:
                    require(
                        desc.count(start) == desc.count(end) == 1
                        and desc.index(start) < desc.index(end),
                        "同步段冲突",
                    )
                    previous = desc[desc.index(start) : desc.index(end) + len(end)]
                    patch = {"op": "replace", "old_string": previous, "new_string": block}
                else:
                    require(not row["baseline"], "同步段已移除")
                    patch = {"op": "append", "text": "\n\n" + block}
                args: Data = {"id": code, "patch": [patch]}
                if issue["status"] != target:
                    args["state"] = target
                if m is None:
                    return {"state": "draft", "tool": "save_issue", "args": args}
                m.call("save_issue", **args)
        else:
            # Persist the intent before issuing the only create, even on process death.
            db.execute("UPDATE linear_queue SET attempted=1 WHERE key=?", (key,))
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute("SELECT * FROM linear_queue WHERE key=?", (key,)).fetchone()
            require(
                config(db) == cfg
                and latest["version"] == row["version"]
                and latest["pending"] == 1
                and not latest["issue"],
                "本地记录已变化，重新核对",
            )
            args = {
                "team": cfg["team"],
                "project": cfg["project"],
                "title": item["title"],
                "description": block,
                "state": target,
            }
            if m is None:
                return {"state": "draft", "tool": "save_issue", "args": args}
            created = m.call("save_issue", **args)
            code = identifier(created)
            require(
                re.fullmatch(re.escape(cfg["prefix"]) + r"-\d+", code), "未收到可核实的工单编号"
            )
            db.execute("UPDATE linear_queue SET issue=? WHERE key=?", (code, key))
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute("SELECT * FROM linear_queue WHERE key=?", (key,)).fetchone()
            require(
                config(db) == cfg
                and latest["version"] == row["version"]
                and latest["pending"] == 1,
                "创建后本地已变化，请回读",
            )
        if m is None:
            assert issue is not None
            confirmed = issue
        else:
            confirmed = read_issue(m, cfg, code)
        text = confirmed.get("description") or ""
        require(
            stamp + " ·" in text and end in text and confirmed["status"] == target,
            "回读未确认进度或状态",
        )
        db.execute(
            "UPDATE linear_queue SET issue=?,url=?,pending=0,baseline=? WHERE key=?",
            (code, confirmed["url"], fingerprint(confirmed), key),
        )
        return {"state": "synced", "issue": code, "status": target, "url": confirmed["url"]}


def pending_info(db: sqlite3.Connection, key: str) -> Data:
    row = db.execute("SELECT * FROM linear_queue WHERE key=?", (key,)).fetchone()
    return {
        "ref": f"{key}@{row['version']}",
        "title": json.loads(row["item"]).get("title", ""),
        "issue": row["issue"],
        "attempted": bool(row["attempted"]),
    }


def opened(db: sqlite3.Connection, tree: str) -> Data:
    current = status(db, tree)
    cfg = config(db)
    if cfg and cfg["enabled"]:
        with LinearMCP() as m:
            connect(m, cfg)
            page = m.call(
                "list_issues", team=cfg["team"], project=cfg["project"], state="started", limit=10
            )
            current["started"] = [
                {"id": identifier(x), "title": x["title"], "url": x["url"]} for x in page["issues"]
            ]
            current["more"] = page["hasNextPage"]
    return current
