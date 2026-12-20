#!/usr/bin/env python3
"""Build an offline marketplace or install its five skills with short names."""

import argparse
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

BASE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
MANAGED = HOME / "goal-workflow"
CATALOG = Path(".agents/plugins/marketplace.json")
PLUGIN = Path("plugins/goal-workflow")
MANIFEST = PLUGIN / ".codex-plugin/plugin.json"
SKILLS = PLUGIN / "skills"
NAMES = ("write-goal", "review-goal", "capture-idea", "change-plan", "manage-goal")
START = b"<!-- goal-workflow:start -->"
END = b"<!-- goal-workflow:end -->"


def need(ok, message):
    if not ok:
        raise SystemExit(message)


def files(root):
    for f in sorted(root.rglob("*")):
        need(not f.is_symlink(), f"不打包或覆盖符号链接 {f}")
        if f.is_file() and f.suffix != ".pyc" and "__pycache__" not in f.parts:
            yield f


def digest(folder):
    h = sha256()
    for f in files(folder):
        h.update(
            f.relative_to(folder).as_posix().encode() + b"\0" + sha256(f.read_bytes()).digest()
        )
    return h.hexdigest()


def inspect():
    plugin = json.loads((BASE / MANIFEST).read_text(encoding="utf-8"))
    marketplace = json.loads((BASE / CATALOG).read_text(encoding="utf-8"))
    (entry,) = marketplace["plugins"]
    need(
        entry["name"] == plugin["name"] == PLUGIN.name
        and Path(entry["source"]["path"]) == PLUGIN
        and plugin["skills"] == "./skills/",
        "插件清单路径不一致",
    )
    need(re.fullmatch(r"\d+\.\d+\.\d+", plugin["version"]), "需要 x.y.z 版本")
    expected = []
    for name in NAMES:
        folder = BASE / SKILLS / name
        text = (folder / "SKILL.md").read_text(encoding="utf-8")
        need(
            text.startswith(f"---\nname: {name}\ndescription: ") and "\n---\n" in text,
            f"{name} 元数据不完整",
        )
        expected += [folder / "SKILL.md", folder / "agents/openai.yaml"]
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if "://" not in link:
                path = (folder / link).resolve()
                need(path.is_relative_to(BASE / SKILLS) and path.is_file(), f"失效引用 {link}")
    # Explicit allowlist. Never collect a database, credentials, unrelated docs or backups.
    expected += [
        *(
            BASE / SKILLS / "manage-goal/scripts/prophet_workflow" / name
            for name in [
                "__init__.py",
                "__main__.py",
                "cli.py",
                "linear.py",
                "mcp.py",
                "verify.py",
                "records.py",
            ]
        ),
        BASE / SKILLS / "manage-goal/scripts/goals.py",
        BASE / SKILLS / "manage-goal/references/local.md",
        BASE / SKILLS / "manage-goal/references/linear.md",
    ]
    need(set(files(BASE / SKILLS)) == set(expected), "技能文件与预期清单不符，请核对新增文件")
    for path in expected:
        if path.suffix == ".py":
            compile(path.read_bytes(), str(path), "exec")
    return plugin["version"], expected


def pack(output):
    version, expected = inspect()
    contents = expected + [
        BASE / f
        for f in [
            CATALOG,
            MANIFEST,
            "README.md",
            "routing.md",
            "kit.py",
            "tests/test_workflow.py",
            "tests/test_linear.py",
            "tests/test_prophet.py",
            "tests/test_worktree.py",
            "tests/test_hypothesis.py",
            "pyproject.toml",
            "SECURITY.md",
        ]
    ]
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"prophet-workflow-{version}.zip"
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        archive = Path(tmp) / dest.name
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
            for path in sorted(contents):
                need(path.resolve() == path, f"拒绝打包链接 {path}")
                info = ZipInfo("prophet-workflow/" + path.relative_to(BASE).as_posix())
                info.external_attr = 0o100644 << 16
                z.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            need(z.testzip() is None, "ZIP 校验失败")
        archive.replace(dest)
    print(dest)
    print("SHA256", sha256(dest.read_bytes()).hexdigest())


def guide(data, block):
    if START in data or END in data:
        need(
            data.count(START) == data.count(END) == 1 and data.index(START) < data.index(END),
            "已有分流标记不完整，未覆盖",
        )
        return data[: data.index(START)] + block + data[data.index(END) + len(END) :]
    return data + (b"\n\n" if data else b"") + block + b"\n"


def ignore_cache(folder, names):
    return {n for n in names if n == "__pycache__" or n.endswith(".pyc")}


def install(replace, router_only):
    version, _ = inspect()
    names = () if router_only else NAMES
    root = HOME / "skills"
    doc = HOME / "AGENTS.md"
    override = HOME / "AGENTS.override.md"
    need(not doc.is_symlink(), "AGENTS.md 是符号链接，未自动修改")
    need(
        not override.exists() or not override.read_bytes().strip(),
        "全局 AGENTS.override.md 已生效，请手动合并 routing.md",
    )
    block = (BASE / "routing.md").read_bytes().strip()
    need(block.startswith(START) and block.endswith(END), "分流规则缺少标记")
    if router_only:
        block = re.sub(
            rb"(?<![\w:-])(" + b"|".join(n.encode() for n in NAMES) + rb")(?![\w-])",
            rb"goal-workflow:\1",
            block,
        )
    old = doc.read_bytes() if doc.exists() else b""
    new = guide(old, block)
    record = MANAGED / "installed.json"
    last = json.loads(record.read_bytes()) if record.is_file() else {}
    if last:
        need(
            last["mode"] == ("plugin" if router_only else "standalone"),
            "先恢复现有安装，再切换安装模式",
        )
    if router_only:
        for name in NAMES:
            for path in (root / name, Path.home() / ".agents/skills" / name):
                need(not path.exists(), f"检测到 {path}，请保留一种安装方式，避免重复入口")
    if names:
        config = HOME / "config.toml"
        if config.is_file():
            need(
                b'plugins."goal-workflow@goal-tools-local"' not in config.read_bytes(),
                "检测到同名插件配置，避免重复安装。插件模式请用 route-plugin",
            )
        for name in names:
            alt = Path.home() / ".agents/skills" / name
            need(not alt.exists(), f"已存在 {alt}，请先检查同名技能")
    changed = []
    expected = {}
    for name in names:
        dest = root / name
        need(not dest.is_symlink() and (not dest.exists() or dest.is_dir()), f"拒绝替换 {dest}")
        expected[name] = digest(BASE / SKILLS / name)
        if dest.exists():
            prior = digest(dest)
            if prior == expected[name]:
                continue
            need(
                replace or prior == last.get("digests", {}).get(name),
                f"{dest} 已有其他版本。对照后可用 install --replace 先备份再升级。",
            )
        changed.append(name)
    if not changed and new == old and last.get("version") == version:
        print("已是当前版本", version)
        return

    MANAGED.mkdir(parents=True, exist_ok=True)
    if names:
        root.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = MANAGED / "backups" / stamp
    backup.mkdir(parents=True)
    if doc.exists():
        shutil.copy2(doc, backup / doc.name)
    if record.exists():
        shutil.copy2(record, backup / record.name)
    info = {
        "version": version,
        "mode": "plugin" if router_only else "standalone",
        "digests": expected,
        "changed": changed,
        "backup": stamp,
        "doc_hash": sha256(new).hexdigest(),
    }
    with tempfile.TemporaryDirectory(dir=MANAGED) as tmp:
        stage = Path(tmp)
        for name in changed:
            shutil.copytree(BASE / SKILLS / name, stage / name, ignore=ignore_cache)
        (stage / doc.name).write_bytes(new)
        (stage / record.name).write_text(json.dumps(info, indent=2), encoding="utf-8")
        moved = []
        try:
            for name in changed:
                dest = root / name
                if dest.exists():
                    dest.rename(backup / name)
                moved.append(name)
                (stage / name).rename(dest)
            if old != new:
                (stage / doc.name).replace(doc)
            (stage / record.name).replace(record)
        except BaseException:
            for name in reversed(moved):
                if (root / name).exists():
                    (root / name).rename(stage / name)
                if (backup / name).exists():
                    (backup / name).rename(root / name)
            if (backup / doc.name).exists():
                shutil.copy2(backup / doc.name, doc)
            elif not old:
                doc.unlink(missing_ok=True)
            raise
    print("已安装", info["mode"], version, "旧文件备份", backup)


def restore():
    record = MANAGED / "installed.json"
    need(record.is_file(), "找不到由本工具生成的安装记录")
    info = json.loads(record.read_bytes())
    backup = MANAGED / "backups" / info["backup"]
    doc = HOME / "AGENTS.md"
    root = HOME / "skills"
    need(
        backup.is_dir() and backup.resolve().parent == (MANAGED / "backups").resolve(), "备份不可用"
    )
    need(
        doc.is_file()
        and not doc.is_symlink()
        and sha256(doc.read_bytes()).hexdigest() == info["doc_hash"],
        "AGENTS.md 安装后已变更，请手动对照备份，未覆盖",
    )
    for name in info["changed"]:
        need(
            name in NAMES
            and not (root / name).is_symlink()
            and digest(root / name) == info["digests"][name],
            f"{name} 已变更，未覆盖",
        )
    removed = backup / "restored"
    removed.mkdir()
    for name in info["changed"]:
        (root / name).rename(removed / name)
        if (backup / name).exists():
            shutil.copytree(backup / name, root / name)
    for f in (doc, record):
        f.rename(removed / f.name)
        if (backup / f.name).exists():
            shutil.copy2(backup / f.name, f)
    print("已恢复至上次安装前，任务数据保留。插件的移除请另用 Codex CLI。")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("install").add_argument(
        "--replace", action="store_true", help="back up and replace conflicting skill folders"
    )
    sub.add_parser(
        "route-plugin", help="install routing only, after installing the namespaced plugin"
    )
    sub.add_parser("restore", help="restore previous skills and routing, keeping local data")
    sub.add_parser("check")
    sub.add_parser("pack").add_argument("--out", type=Path, default=BASE.parent)
    arg = parser.parse_args()
    if arg.action == "check":
        print("OK", inspect()[0], *NAMES)
    elif arg.action == "pack":
        pack(arg.out.resolve())
    elif arg.action == "restore":
        restore()
    else:
        install(getattr(arg, "replace", False), arg.action == "route-plugin")
