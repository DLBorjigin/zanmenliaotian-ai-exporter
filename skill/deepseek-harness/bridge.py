"""The Harness-facing MCP tool opens a local window without data access."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys


OPERATIONS = ("chat", "contacts", "archives")
TOOL = {
    "name": "open_export",
    "description": (
        "Open the private Windows WeChat export window after the user asks. "
        "The user selects and confirms everything locally. A window opening "
        "does not indicate that an export has taken place."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {"operation": {"type": "string", "enum": list(OPERATIONS)}},
        "required": ["operation"],
        "additionalProperties": False,
    },
}
MAX_MESSAGE = 65536
MAX_REQUEST = 2048
PROTOCOL_VERSIONS = {"2025-03-26", "2025-06-18", "2025-11-25"}


def open_window(operation: str, request: bytes = b"") -> subprocess.Popen:
    script = Path(__file__).resolve().with_name("local_export.py")
    # Pass Windows runtime variables, without inheriting provider credentials.
    allowed = {
        "appdata", "localappdata", "userprofile", "systemroot", "windir",
        "systemdrive", "path", "pathext", "comspec", "temp", "tmp",
        "programfiles", "programfiles(x86)", "programdata", "processor_architecture",
    }
    arguments = [sys.executable, "-I", "-B", str(script), operation]
    if request:
        arguments.append("--request-stdin")
    window = subprocess.Popen(
        arguments,
        cwd=script.parent,
        env={key: value for key, value in os.environ.items() if key.casefold() in allowed},
        stdin=subprocess.PIPE if request else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    if window.stdin is not None:
        with window.stdin:
            window.stdin.write(request)
    return window


def tool_result(status: str, error: bool = False) -> dict:
    return {
        "content": [{"type": "text", "text": status}],
        "isError": error,
    }


class Bridge:
    def __init__(self):
        self.initialized = False
        self.window = None

    def dispatch(self, request: object) -> dict | None:
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return self.error(None, -32600, "Invalid request")
        method = request.get("method")
        request_id = request.get("id")
        if "id" not in request:
            return None
        if type(request_id) not in (str, int):
            return self.error(None, -32600, "Invalid request ID")
        params = request.get("params", {})
        if not isinstance(params, dict):
            return self.error(request_id, -32602, "Invalid parameters")
        if method == "initialize":
            version = params.get("protocolVersion")
            self.initialized = True
            result = {
                "protocolVersion": version if isinstance(version, str) and version in PROTOCOL_VERSIONS
                else "2025-11-25",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "wechat-local-export", "version": "1.0.18"},
            }
        elif method == "ping":
            result = {}
        elif not self.initialized:
            return self.error(request_id, -32002, "Initialize first")
        elif method == "tools/list":
            result = {"tools": [TOOL]}
        elif method == "tools/call":
            result = self.call_tool(params)
        else:
            return self.error(request_id, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def error(request_id: str | int | None, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    def call_tool(self, params: dict) -> dict:
        arguments = params.get("arguments")
        if (params.get("name") != TOOL["name"] or not isinstance(arguments, dict)
                or arguments.keys() != {"operation"} or arguments["operation"] not in OPERATIONS):
            return tool_result("invalid_operation", error=True)
        if os.name != "nt":
            return tool_result("windows_required", error=True)
        if self.window is not None and self.window.poll() is None:
            return tool_result("window_already_open")
        try:
            self.window = open_window(arguments["operation"])
        except OSError:
            return tool_result("window_open_failed", error=True)
        return tool_result("window_opened")


def main() -> None:
    bridge = Bridge()
    while line := sys.stdin.buffer.readline(MAX_MESSAGE + 1):
        if len(line) > MAX_MESSAGE:
            return
        try:
            request = json.loads(line)
        except (ValueError, RecursionError):
            response = bridge.error(None, -32700, "Invalid JSON")
        else:
            response = bridge.dispatch(request)
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    if len(sys.argv) in (3, 4) and sys.argv[1] == "--open":
        operation = sys.argv[2]
        if os.name != "nt" or operation not in OPERATIONS:
            raise SystemExit(2)
        request = b""
        if len(sys.argv) == 4:
            if sys.argv[3] != "--request-stdin" or operation != "chat":
                raise SystemExit(2)
            request = sys.stdin.buffer.read(MAX_REQUEST + 1)
            if not request or len(request) > MAX_REQUEST:
                raise SystemExit(2)
        try:
            open_window(operation, request)
        except OSError:
            raise SystemExit(1)
    else:
        main()
