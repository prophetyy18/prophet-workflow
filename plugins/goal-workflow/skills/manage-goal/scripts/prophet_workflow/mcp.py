"""Use Codex's configured Linear OAuth session. No model turns or credential files."""

from __future__ import annotations

import json
import queue
import subprocess
import tempfile
import threading
import time
from types import TracebackType
from typing import Any


class LinearMCP:
    def __enter__(self) -> LinearMCP:
        # Do not load repository-specific MCP overrides, hooks or executables.
        self.temp = tempfile.TemporaryDirectory(prefix="prophet-linear-")
        self.lines: queue.Queue[str] = queue.Queue()
        self.seq = 0
        self.deadline = time.monotonic() + 60
        try:
            self.proc = subprocess.Popen(
                ["codex", "app-server", "--stdio"],
                cwd=self.temp.name,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                encoding="utf-8",
            )
            self.reader = threading.Thread(target=self._read, daemon=True)
            self.reader.start()
            self.rpc(
                "initialize",
                {
                    "clientInfo": {"name": "prophet_workflow", "version": "3.1.0"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            self.send({"method": "initialized", "params": {}})
            self.thread = self.rpc(
                "thread/start", {"ephemeral": True, "cwd": self.temp.name, "sandbox": "read-only"}
            )["thread"]["id"]
            return self
        except BaseException:
            self.close()
            raise

    def _read(self) -> None:
        assert self.proc.stdout
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        finally:
            self.lines.put("")

    def close(self) -> None:
        if hasattr(self, "proc"):
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            if self.proc.stdin:
                self.proc.stdin.close()
            if self.proc.stdout:
                self.proc.stdout.close()
        self.temp.cleanup()

    def __exit__(
        self, exc: type[BaseException] | None, value: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    def send(self, msg: dict[str, Any]) -> None:
        assert self.proc.stdin
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.seq += 1
        self.send({"method": method, "params": params, "id": self.seq})
        while True:
            try:
                line = self.lines.get(timeout=max(0, self.deadline - time.monotonic()))
            except queue.Empty as exc:
                raise TimeoutError("Linear 请求超时") from exc
            if not line:
                raise OSError("Codex app-server 已断开")
            response = json.loads(line)
            if "method" in response:
                if "id" in response:
                    raise ValueError("MCP 请求交互或授权，请在 Codex 核实")
                continue
            if response.get("id") == self.seq:
                if "error" in response:
                    raise ValueError("无法使用 Linear MCP，请检查 Codex 登录和工具权限")
                return dict(response["result"])

    def call(self, tool: str, **args: Any) -> Any:
        response = self.rpc(
            "mcpServer/tool/call",
            {"threadId": self.thread, "server": "linear", "tool": tool, "arguments": args},
        )
        if response.get("isError"):
            raise ValueError(f"Linear {tool} 失败，请核对连接和字段")
        return json.loads(response["content"][0]["text"])
