#!/usr/bin/env python3
"""Offline MCP stdio smoke test: initialize, tools/list, prompts/list, resources/list, ping.

Spawns ``python -m b2b_intel_mcp mcp`` (from ./src when not installed), sends newline-delimited
and Content-Length framed requests, and checks every stdout line is a JSON-RPC response.
No network access is needed: none of these methods fetch data.
"""

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def frame(obj):
    body = json.dumps(obj)
    return "Content-Length: {}\r\n\r\n{}".format(len(body.encode("utf-8")), body)


def main():
    requests = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "0"}}}) + "\n",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n",
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n",
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "prompts/list"}) + "\n",
        frame({"jsonrpc": "2.0", "id": 4, "method": "resources/list"}),
        frame({"jsonrpc": "2.0", "id": 5, "method": "ping"}),
    ]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (os.path.join(ROOT, "src"), env.get("PYTHONPATH")) if p)
    proc = subprocess.run(
        [sys.executable, "-m", "b2b_intel_mcp", "mcp"],
        input="".join(requests).encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        timeout=60,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr.decode("utf-8", "replace"))
        print("FAIL: exit code {}".format(proc.returncode))
        return 1
    replies = {}
    for line in proc.stdout.decode("utf-8").splitlines():
        message = json.loads(line)  # every stdout line must be JSON
        assert message.get("jsonrpc") == "2.0", message
        assert "error" not in message, message
        replies[message["id"]] = message["result"]
    assert sorted(replies) == [1, 2, 3, 4, 5], sorted(replies)
    init = replies[1]
    print("initialize     -> protocolVersion={} server={} {}".format(
        init["protocolVersion"], init["serverInfo"]["name"], init["serverInfo"]["version"]))
    print("tools/list     -> {}".format(", ".join(t["name"] for t in replies[2]["tools"])))
    print("prompts/list   -> {}".format(", ".join(p["name"] for p in replies[3]["prompts"])))
    print("resources/list -> {}".format(", ".join(
        "{} ({})".format(r["uri"], r["mimeType"]) for r in replies[4]["resources"])))
    print("ping           -> {}".format(json.dumps(replies[5])))
    assert len(replies[2]["tools"]) == 6, len(replies[2]["tools"])
    assert len(replies[3]["prompts"]) == 4, len(replies[3]["prompts"])
    assert len(replies[4]["resources"]) == 3, len(replies[4]["resources"])
    print("OK: {} responses, stdout clean JSON-RPC".format(len(replies)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
