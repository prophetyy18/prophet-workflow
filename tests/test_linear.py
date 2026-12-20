"""Run the real CLI with only the Linear transport replaced."""

import io
import json
import subprocess
from copy import deepcopy

import pytest
from prophet_workflow import linear
from prophet_workflow.cli import main

BIND = {"workspace": "space", "project": "P-T-1", "team": "T"}
START = {
    "contract": {"outcome": "修复排队进度", "checks": ["排队时显示等待"], "limits": ["不修改额度"]},
    "plan": "观察后台",
    "next": "核对页面",
}
PASS = {
    "progress": "已核对页面",
    "next": "复核交付",
    "evidence": [{"check": 1, "result": "pass", "proof": "内部证据 /tmp/private"}],
}


class Fake:
    def __init__(self):
        self.issues = {}
        self.writes = []
        self.workspace = "space"
        self.lost = False
        self.offline = False
        self.hide = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def call(self, tool, **args):
        if self.offline:
            raise OSError("offline")
        if tool == "get_workspace":
            return {"id": self.workspace}
        if tool == "get_project":
            return {"id": "P-T-1", "uuid": "project", "teams": [{"id": "team", "key": "T"}]}
        if tool == "list_issue_statuses":
            return [
                {"type": t, "name": n}
                for t, n in [("started", "Doing"), ("backlog", "Later"), ("completed", "Shipped")]
            ]
        if tool == "list_issues":
            assert (args["team"], args["project"]) == ("team", "project")
            return {
                "issues": [] if self.hide else deepcopy(list(self.issues.values())),
                "hasNextPage": False,
            }
        if tool == "get_issue":
            return deepcopy(self.issues[args["id"]])
        assert tool == "save_issue"
        self.writes.append(args)
        if "id" in args:
            x = self.issues[args["id"]]
            op = args["patch"][0]
            if op["op"] == "append":
                x["description"] += op["text"]
            else:
                assert x["description"].count(op["old_string"]) == 1
                x["description"] = x["description"].replace(op["old_string"], op["new_string"])
        else:
            assert args["project"] == "project" and args["team"] == "team"
            code = "T-" + str(len(self.issues) + 1)
            x = {
                "id": code,
                "url": "https://linear.app/demo/issue/" + code,
                "projectId": "project",
                "teamId": "team",
                "title": args["title"],
                "description": args["description"],
            }
            self.issues[code] = x
        x["status"] = args.get("state", x.get("status"))
        x["statusType"] = "completed" if x["status"] == "Shipped" else "started"
        if self.lost:
            raise TimeoutError("lost acknowledgement")
        return deepcopy(x)


@pytest.fixture
def env(tmp_path, monkeypatch, capsys):
    gitdir = tmp_path / "project"
    gitdir.mkdir()
    monkeypatch.chdir(gitdir)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    subprocess.run(["git", "init", "-q"], check=True)
    fake = Fake()
    monkeypatch.setattr(linear, "LinearMCP", lambda: fake)

    def call(*args, data=None, fail=False):
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
        rc = main(list(args))
        out = capsys.readouterr()
        assert rc == int(fail), out
        return json.loads(out.err if fail else out.out)

    return call, fake


def test_binding_scope_and_privacy(env):
    call, m = env
    assert not call("linear-status")["enabled"]
    a = call("start", data=START)
    call("linear-bind", data=BIND)
    call("checkpoint", a["ref"], data=PASS)
    call("capture", "--local", data={"text": "只记本地"})
    assert not m.writes
    assert not call("linear-off")["enabled"]
    call("capture", data={"text": "关闭后只记本地"})
    assert not m.writes


def test_conversation_to_completion(env):
    call, m = env
    call("linear-bind", data=BIND)
    a = call("start", data=START)
    assert a["linear"]["status"] == "Doing"
    assert call("brief")["linear"]["issue"] == "T-1"
    assert call("linear-open")["started"][0]["id"] == "T-1"
    call("finish", a["ref"], fail=True)
    assert len(m.writes) == 1
    b = call(
        "change",
        a["ref"],
        data={"plan": "改页面", "reason": "计数增长", "impact": "复验展示", "next": "运行样例"},
    )
    assert "计数增长" in m.issues["T-1"]["description"]
    c = call("wait", b["ref"], data={"reason": "需人工审查", "next": "等审查"})
    assert c["linear"]["status"] == "Doing"
    assert "等待决定" in m.issues["T-1"]["description"]
    d = call("resume", c["ref"])
    e = call("checkpoint", d["ref"], data=PASS)
    assert e["linear"]["state"] == "synced"
    done = call("finish", e["ref"])
    assert done["linear"]["status"] == "Shipped"
    assert len(m.issues) == 1
    desc = m.issues["T-1"]["description"]
    assert "内部证据" not in desc and "通过" in desc and "待验" not in desc


def test_lost_create_dedup_and_replay(env):
    call, m = env
    call("linear-bind", data=BIND)
    m.lost = True
    result = call("start", data=START)
    key = result["linear"]["key"]
    assert call("linear-status")["pending_keys"] == [key]
    m.lost = False
    m.hide = True
    call("linear-sync", key, fail=True)
    m.hide = False
    assert call("linear-sync", key)["issue"] == "T-1"
    assert call("linear-sync", key)["state"] == "nothing-pending"
    assert len(m.writes) == 1


def test_offline_and_mismatch(env):
    call, m = env
    call("linear-bind", data=BIND)
    m.offline = True
    a = call("start", data=START)
    m.offline = False
    m.workspace = "wrong"
    b = call("checkpoint", a["ref"], data=PASS)
    assert b["linear"]["state"] == "pending" and not m.writes
    m.workspace = "space"
    call("linear-sync", b["ref"])
    assert "已核对页面" in m.issues["T-1"]["description"]
    assert not call("linear-status")["pending_keys"]


def test_idea_and_promotion(env):
    call, m = env
    call("linear-bind", data=BIND)
    data = {"text": "批量导出", "kind": "seed", "trigger": "用户增长"}
    note = call("capture", data=data)
    assert note["linear"]["status"] == "Later"
    assert call("capture", data=data)["duplicate"]
    a = call("start", data={**START, "idea": note["id"]})
    assert a["linear"]["issue"] == "T-1" and len(m.issues) == 1
    assert m.issues["T-1"]["status"] == "Doing"


def test_preserve_human_content_and_stop_on_edits(env):
    call, m = env
    call("linear-bind", data=BIND)
    m.call(
        "save_issue",
        team="team",
        project="project",
        title=START["contract"]["outcome"],
        description="原工单正文",
        state="Later",
    )
    a = call("start", data=START)
    assert a["linear"]["issue"] == "T-1"
    assert m.issues["T-1"]["description"].startswith("原工单正文")
    m.issues["T-1"]["description"] += "用户修改"
    b = call("checkpoint", a["ref"], data=PASS)
    assert b["linear"]["state"] == "pending" and len(m.writes) == 2
    assert m.issues["T-1"]["description"].endswith("用户修改")
    m.issues["T-1"]["updatedAt"] = "2026-01-01T10:00:00Z"
    call("linear-sync", a["ref"], fail=True)
    call("linear-sync", b["ref"], "--issue", "T-1", "--reviewed-at", "old", fail=True)
    assert (
        call("linear-sync", b["ref"], "--issue", "T-1", "--reviewed-at", "2026-01-01T10:00:00Z")[
            "state"
        ]
        == "synced"
    )
    assert m.issues["T-1"]["description"].endswith("用户修改")


def test_no_stale_close_or_sensitive_export(env, tmp_path):
    call, m = env
    call("linear-bind", data=BIND)
    x = call("capture", data={"text": "检查 /home/example/private.txt"})
    assert x["linear"]["state"] == "pending" and not m.writes
    a = call("start", data=START)
    b = call("checkpoint", a["ref"], data=PASS)
    m.offline = True
    done = call("finish", b["ref"])
    m.offline = False
    (tmp_path / "project" / "other").write_text("new")
    call("linear-sync", done["ref"], fail=True)
    assert m.issues["T-1"]["status"] == "Doing"


def test_multiple_matches_wrong_project_and_local_only(env):
    call, m = env
    call("linear-bind", data=BIND)
    for _ in range(2):
        m.call(
            "save_issue",
            team="team",
            project="project",
            title=START["contract"]["outcome"],
            description="人工验收",
            state="Later",
        )
    a = call("start", data=START)
    assert a["linear"]["state"] == "pending"
    m.issues["T-1"].update(projectId="different", updatedAt="today")
    call("linear-sync", a["ref"], "--issue", "T-1", "--reviewed-at", "today", fail=True)
    b = call("checkpoint", a["ref"], "--local", data=PASS)
    call("finish", b["ref"])
    assert len(m.writes) == 2
    assert not call("linear-status")["pending_keys"]


def test_native_transport_fallback_requires_scope_and_readback(env):
    call, m = env
    call("linear-bind", data=BIND)
    m.offline = True
    a = call("start", data=START)
    assert a["linear"]["ref"] == a["ref"]
    request = {"workspace": "space", "issue": None, "searched": True}
    call("linear-session", a["ref"], data={**request, "workspace": "wrong"}, fail=True)
    draft = call("linear-session", a["ref"], data=request)
    assert draft["state"] == "draft" and not m.writes
    call("linear-session", a["ref"], data=request, fail=True)
    m.offline = False
    x = m.call(draft["tool"], **draft["args"])
    ack = call("linear-session", a["ref"], data={"workspace": "space", "issue": x})
    assert ack["issue"] == "T-1"
    m.offline = True
    b = call("checkpoint", a["ref"], data=PASS)
    args = {"workspace": "space", "issue": x}
    patch = call("linear-session", b["ref"], data=args)
    assert "patch" in patch["args"]
    m.offline = False
    args["issue"] = m.call("save_issue", **patch["args"])
    assert call("linear-session", b["ref"], data=args)["state"] == "synced"
    assert not call("linear-status")["pending_keys"]
