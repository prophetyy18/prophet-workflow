"""Exercise the actual entry points with a disposable home, repository and database."""

import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "kit.py"
SKILLS = ROOT / "plugins/goal-workflow/skills"
GOALS = SKILLS / "manage-goal/scripts/goals.py"
CONTRACT = {
    "outcome": "用户能看见真实的恢复进度",
    "checks": ["仅受理时页面显示排队", "任务推进后显示执行中"],
    "limits": ["不改变额度规则"],
    "probe": "检查后台是否已推进",
}
START = {"contract": CONTRACT, "plan": "检查调度状态", "next": "核对同一任务的事件"}
CHANGE = {
    "plan": "修正页面状态",
    "reason": "用量已持续增长",
    "impact": "保留轮询，重测两个阶段",
    "next": "复现仅受理状态",
}
PAUSE = {"reason": "等待人工决定", "next": "确认后继续"}
PASS1 = {"check": 1, "result": "pass", "proof": "夹具 A 仅受理时显示排队"}
PASS2 = {"check": 2, "result": "pass", "proof": "夹具 B 收到实际事件后显示执行中"}


def checkpoint(*evidence):
    return {"progress": "已检查状态", "next": "检查剩余条件", "evidence": list(evidence)}


class Workflow(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.project = self.tmp / "项目 A"
        self.project.mkdir()
        self.home = self.tmp / "home"
        self.codex = self.home / ".codex"
        self.state = self.tmp / "state"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            HOME=str(self.home),
            CODEX_HOME=str(self.codex),
            XDG_STATE_HOME=str(self.state),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
        )

    def invoke(self, script, *args, data=None, cwd=None):
        return subprocess.run(
            [sys.executable, "-I", "-B", script, *args],
            cwd=cwd or self.project,
            env=self.env,
            timeout=20,
            capture_output=True,
            input="" if data is None else json.dumps(data),
            encoding="utf-8",
        )

    def call(self, *args, data=None, fail=False, cwd=None, script=GOALS):
        r = self.invoke(script, *args, data=data, cwd=cwd)
        self.assertEqual(r.returncode, int(fail), (args, r.stdout, r.stderr))
        return json.loads(r.stderr)["error"] if fail else json.loads(r.stdout)

    def kit(self, *args, fail=False):
        r = self.invoke(KIT, *args)
        self.assertEqual(r.returncode, int(fail), (args, r.stdout, r.stderr))
        return r.stderr if fail else r.stdout

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Local", *args],
            cwd=self.project,
            env=self.env,
            check=True,
            capture_output=True,
            timeout=20,
        )

    def init_repo(self):
        self.git("init", "-q")
        (self.project / "demo").write_text("v1")
        self.git("add", "demo")
        self.git("commit", "-qm", "base")

    def test_read_and_lint_have_no_persistent_side_effects(self):
        self.assertEqual("none", self.call("status")["state"])
        self.assertEqual([], self.call("list"))
        self.assertEqual([], self.call("ideas"))
        self.assertEqual([], self.call("lint", data=CONTRACT)["warnings"])
        vague = dict(CONTRACT, checks=["明显更快"])
        self.assertTrue(self.call("lint", data=vague)["warnings"])
        for bad in ([], ["TODO"], ["a", "a"]):
            self.call("lint", data=dict(CONTRACT, checks=bad), fail=True)
        self.assertFalse(self.state.exists())
        self.assertEqual([], list(self.project.iterdir()))

    def test_compact_resume_and_legacy_evidence(self):
        self.assertEqual("none", self.call("brief")["state"])
        first = self.call("start", data=START)
        secret = "long detailed receipt " * 40
        receipt = self.call("checkpoint", first["ref"], data=checkpoint(dict(PASS1, proof=secret)))
        summary = self.call("brief")
        self.assertEqual(summary["ref"], receipt["ref"])
        self.assertEqual(summary["checks"], {"2": CONTRACT["checks"][1]})
        self.assertEqual(summary["limits"], CONTRACT["limits"])
        self.assertNotIn("long detailed", str(summary))
        self.assertIn("long detailed", str(self.call("status")))
        waiting = self.call("wait", receipt["ref"], data=PAUSE)
        self.assertEqual(self.call("brief", waiting["ref"])["reason"], PAUSE["reason"])

    def test_one_installed_entry_for_cards_and_project_checks(self):
        self.kit("install")
        script = self.codex / "skills/manage-goal/scripts/goals.py"
        a = self.call("start", script=script, data=START)
        self.assertEqual(self.call("brief", script=script)["ref"], a["ref"])
        self.assertTrue(
            self.call("lint", script=script, data=dict(CONTRACT, checks=["a seamless experience"]))[
                "warnings"
            ]
        )
        cfg = self.project / ".prophet"
        cfg.mkdir()
        (cfg / "spec.md").write_text(
            "**Change:** reduce calls\n**Outcome:** 1 call per click\n**Verify by:** count requests\n"
        )
        for action in ("check", "baseline", "gates"):
            (cfg / "gates.txt").write_text("test -f .prophet/spec.md\n")
            result = self.invoke(script, action)
            self.assertEqual(result.returncode, 0, result.stderr)
        (cfg / "spec.md").unlink()
        self.assertNotEqual(self.invoke(script, "gates").returncode, 0)
        self.assertEqual(self.call("status", script=script)["ref"], a["ref"])
        self.assertFalse((cfg / "LOG.md").exists())

    def test_parallel_start_and_stale_reference(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            outputs = list(pool.map(lambda _: self.invoke(GOALS, "start", data=START), range(2)))
        self.assertEqual(sorted(r.returncode for r in outputs), [0, 1])
        self.assertIn("已有活动卡", next(r.stderr for r in outputs if r.returncode))
        first = self.call("status")["ref"]
        latest = self.call("checkpoint", first, data=checkpoint(PASS1))
        self.assertIn("版本过期", self.call("wait", first, data=PAUSE, fail=True))
        self.assertEqual(latest["ref"], self.call("status")["ref"])
        self.assertEqual(len(self.call("list")), 1)
        (database,) = self.state.rglob("*.sqlite3")
        self.assertEqual(database.stat().st_mode & 0o077, 0)

    def test_idea_de_duplication_promotion_and_atomic_link(self):
        self.call("start", data=START)
        before = self.call("status")
        idea = {"source": before["ref"], "kind": "seed", "text": "评估不同部署方式"}
        self.call("capture", data=idea, fail=True)
        idea["trigger"] = "用户超过一千"
        saved = self.call("capture", data=idea)
        self.assertFalse(saved["duplicate"])
        self.assertTrue(self.call("capture", data=idea)["duplicate"])
        self.assertEqual(self.call("status"), before)
        self.assertEqual(len(self.call("ideas")), 1)
        todo = self.call("promote", saved["id"])
        self.assertEqual((todo["kind"], todo["trigger"]), ("todo", idea["trigger"]))
        linked = dict(START, idea=saved["id"])
        self.call("start", data=linked, fail=True)
        self.assertIsNone(self.call("ideas")[0]["linked"])
        self.call("park", before["ref"], data=PAUSE)
        active = self.call("start", data=linked)
        self.assertEqual(self.call("ideas"), [])
        self.assertEqual(self.call("ideas", "--all")[0]["linked"], active["ref"].split("@")[0])
        self.call("park", active["ref"], data=PAUSE)
        self.call("start", data=linked, fail=True)
        self.assertEqual(len(self.call("list")), 2)

    def test_change_preserves_contract_and_resets_proof(self):
        a = self.call("start", data=START)
        b = self.call("checkpoint", a["ref"], data=checkpoint(PASS1, PASS2))
        c = self.call("change", b["ref"], data=CHANGE)
        self.assertEqual(self.call("status")["contract"], CONTRACT)
        self.assertEqual(c["open_checks"], [1, 2])
        self.call("finish", c["ref"], fail=True)
        edit = dict(CHANGE, contract=dict(CONTRACT, checks=CONTRACT["checks"] + ["失败时不误报"]))
        self.call("change", c["ref"], data=edit, fail=True)
        edit["decision"] = "用户明确新增失败提示验收"
        self.call("change", c["ref"], data=edit)
        history = self.call("history")
        self.assertEqual(
            [r["action"] for r in history], ["change", "change", "checkpoint", "start"]
        )
        self.assertEqual(history[2]["detail"]["evidence"], [PASS1, PASS2])
        self.assertIn("workspace", history[2]["detail"])
        self.assertEqual(self.call("status")["open_checks"], [1, 2, 3])

    def test_completion_requires_proof_for_every_required_check(self):
        ref = self.call("start", data=START)["ref"]
        for bad in (dict(PASS1, proof="通过"), dict(PASS1, result="na"), dict(PASS1, check=3)):
            self.call("checkpoint", ref, data=checkpoint(bad), fail=True)
        self.call("checkpoint", ref, data=checkpoint(PASS1, PASS1), fail=True)
        ref = self.call("checkpoint", ref, data=checkpoint(PASS1))["ref"]
        self.call("finish", ref, fail=True)
        for verdict in ("pending", "fail"):
            item = dict(PASS2, result=verdict, proof="夹具 B 尚未观测到进展")
            ref = self.call("checkpoint", ref, data=checkpoint(item))["ref"]
            self.call("finish", ref, fail=True)
        ref = self.call("checkpoint", ref, data=checkpoint(PASS2))["ref"]
        done = self.call("finish", ref)
        self.assertEqual(done["state"], "done")
        self.assertEqual(self.call("status")["state"], "none")
        self.assertEqual(self.call("status", done["ref"])["state"], "done")
        self.call("resume", done["ref"], fail=True)

    def test_only_predeclared_conditional_check_can_be_inapplicable(self):
        self.call("lint", data=dict(CONTRACT, conditional=[1, 2]), fail=True)
        goal = dict(
            CONTRACT, checks=[CONTRACT["checks"][0], "仅旧版要求显示旧提示"], conditional=[2]
        )
        a = self.call("start", data=dict(START, contract=goal))
        na = {"check": 2, "result": "na", "proof": "部署清单确认本次只发布新版"}
        b = self.call("checkpoint", a["ref"], data=checkpoint(PASS1, na))
        self.assertEqual(self.call("finish", b["ref"])["state"], "done")

    def test_handoff_respects_other_active_work_and_different_project(self):
        a = self.call("start", data=START)
        waiting = self.call("wait", a["ref"], data=PAUSE)
        self.assertEqual(self.call("list")[0]["state"], "waiting")
        other = self.tmp / "other"
        other.mkdir()
        self.assertEqual([], self.call("list", cwd=other))
        b = self.call("start", data=START)
        self.call("resume", waiting["ref"], fail=True)
        self.call("park", b["ref"], data=PAUSE)
        self.assertEqual(self.call("resume", waiting["ref"])["state"], "active")
        self.assertEqual(self.call("status")["next"], PAUSE["next"])

    def test_git_evidence_expires_even_if_already_dirty(self):
        self.init_repo()
        demo = self.project / "demo"
        demo.write_text("first change")
        a = self.call("start", data=START)
        b = self.call("checkpoint", a["ref"], data=checkpoint(PASS1, PASS2))
        demo.write_text("another change")
        self.assertTrue(self.call("status")["checkout_changed"])
        self.assertIn("现场已变化", self.call("finish", b["ref"], fail=True))
        c = self.call("checkpoint", b["ref"], data=checkpoint(PASS2))
        self.assertEqual(c["open_checks"], [1])
        self.git("add", "demo")
        self.assertEqual(self.call("status")["open_checks"], [1, 2])

    def test_linked_worktrees_share_only_inbox(self):
        self.init_repo()
        other = self.tmp / "second tree"
        self.git("worktree", "add", "-qb", "other", str(other))
        sub = self.project / "child"
        sub.mkdir()
        a = self.call("start", data=START, cwd=sub)
        self.assertEqual(a["ref"], self.call("status")["ref"])
        self.call("capture", data={"text": "后续想法", "source": a["ref"]})
        self.assertEqual([], self.call("list", cwd=other))
        self.assertEqual(1, len(self.call("ideas", cwd=other)))
        self.call("status", a["ref"], cwd=other, fail=True)
        self.call("start", data=START, cwd=other)
        self.assertEqual(len(list(self.state.rglob("*.sqlite3"))), 1)
        self.assertFalse(self.call("status")["checkout_changed"])

    def test_install_backup_idempotency_and_restore_preserve_data(self):
        old = self.codex / "skills/write-goal"
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("original")
        doc = self.codex / "AGENTS.md"
        doc.write_bytes(b"# user's global rules\r\n")
        original = doc.read_bytes()
        self.kit("install", fail=True)
        self.assertEqual(doc.read_bytes(), original)
        self.kit("install", "--replace")
        self.kit("install")
        self.assertTrue(doc.read_bytes().startswith(original))
        self.assertEqual(doc.read_text().count("goal-workflow:start"), 1)
        self.assertEqual(len(list((self.codex / "skills").glob("*/SKILL.md"))), 5)
        installed = self.codex / "skills/manage-goal/scripts/goals.py"
        a = self.call("start", data=START, script=installed)
        self.kit("restore")
        self.assertEqual((old / "SKILL.md").read_text(), "original")
        self.assertEqual(doc.read_bytes(), original)
        self.assertFalse(installed.exists())
        self.assertEqual(a["ref"], self.call("status")["ref"])

    def test_restore_does_not_overwrite_user_edits(self):
        self.kit("install")
        doc = self.codex / "AGENTS.md"
        doc.write_bytes(doc.read_bytes() + b"new instructions")
        self.kit("restore", fail=True)
        self.assertTrue(doc.read_bytes().endswith(b"new instructions"))

    def test_router_for_plugin_only_and_override_conflict(self):
        self.codex.mkdir(parents=True)
        override = self.codex / "AGENTS.override.md"
        override.write_text("existing override")
        self.kit("route-plugin", fail=True)
        override.unlink()
        self.kit("route-plugin")
        doc = self.codex / "AGENTS.md"
        for folder in SKILLS.iterdir():
            if folder.is_dir():
                self.assertIn("goal-workflow:" + folder.name, doc.read_text())
        self.assertFalse((self.codex / "skills").exists())
        self.kit("install", fail=True)
        self.kit("restore")
        self.assertFalse(doc.exists())

    def test_reproducible_archive_excludes_runtime_data(self):
        self.call("capture", data={"text": "private-idea-6501"})
        self.kit("install")
        self.kit("pack", "--out", self.tmp)
        (archive,) = self.tmp.glob("*.zip")
        first = archive.read_bytes()
        self.kit("pack", "--out", self.tmp)
        self.assertEqual(first, archive.read_bytes())
        with ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(sum(p.endswith("/SKILL.md") for p in z.namelist()), 5)
            for p in z.namelist():
                self.assertNotIn(".sqlite", p)
                self.assertNotIn("installed.json", p)
                if not p.endswith("/test_workflow.py"):
                    self.assertNotIn(b"private-idea-6501", z.read(p))
            z.extractall(self.tmp)
        unpacked = self.tmp / "prophet-workflow"
        self.assertTrue((unpacked / ".agents/plugins/marketplace.json").is_file())
        self.assertEqual(self.invoke(unpacked / "kit.py", "check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
