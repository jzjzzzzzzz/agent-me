"""Exercise the real Codex app-server MCP client. No model turn or user configuration."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PYTHON = str(Path(sys.executable).absolute())


async def verify(folder: Path, language: str):
    config = folder / "config.toml"
    config.write_text(
        "[analytics]\nenabled = false\n[feedback]\nenabled = false\n"
        "[mcp_servers.agent_me]\ncommand = "
        + json.dumps(PYTHON)
        + "\nargs = "
        + json.dumps(
            [str(ROOT / "scripts/agent_me_mcp.py"), "serve", "--demo", language]
        )
        + "\n",
        encoding="utf-8",
    )
    executable = shutil.which("codex")
    if not executable:
        raise SystemExit("The optional Codex CLI is not installed.")
    client = await asyncio.create_subprocess_exec(
        executable,
        "app-server",
        "--listen",
        "stdio://",
        cwd=folder,
        env={
            "PATH": os.environ["PATH"],
            "CODEX_HOME": str(folder),
            "HOME": str(folder),
        },
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=4_000_000,
    )
    sequence = 0

    async def rpc(method, **params):
        nonlocal sequence
        sequence += 1
        data = {"jsonrpc": "2.0", "method": method, "params": params}
        if method != "initialized":
            data["id"] = sequence
        client.stdin.write(json.dumps(data).encode() + b"\n")
        await client.stdin.drain()
        if method == "initialized":
            return None
        while line := await client.stdout.readline():
            msg = json.loads(line)
            if msg.get("id") == sequence and "method" not in msg:
                if "error" in msg:
                    raise RuntimeError(f"Codex rejected {method}")
                return msg["result"]
        raise RuntimeError("Codex stopped before responding")

    try:
        await rpc(
            "initialize",
            clientInfo={"name": "agent_me_probe", "version": "1.0.0"},
            capabilities={"experimentalApi": True},
        )
        await rpc("initialized")
        start = await rpc(
            "thread/start",
            cwd=str(folder),
            ephemeral=True,
            sandbox="read-only",
            approvalPolicy="never",
        )
        tid = start["thread"]["id"]
        meta = await rpc("mcpServerStatus/list", threadId=tid, serverName="agent_me")
        tools = sorted(meta["data"][0]["tools"])
        print(language, tools, flush=True)
        if tools != ["decision_pattern", "memory_search"]:
            raise RuntimeError("Unexpected MCP discovery")

        async def call(tool, **args):
            return await rpc(
                "mcpServer/tool/call",
                threadId=tid,
                server="agent_me",
                tool=tool,
                arguments=args,
            )

        zh = language == "zh"
        topic = "设计评审" if zh else "Design review"
        tag = "#萤火" if zh else "#Firefly"
        first = await call("memory_search", query=tag, kind="event")
        rows = first["structuredContent"]["matches"]
        if sorted(x["occurred"][:10] for x in rows) != ["2025-01-08", "2025-02-02"]:
            raise RuntimeError("Wrong event witnesses")
        result = await call("decision_pattern", topic=topic)
        rule = result["structuredContent"]["patterns"][0]
        focus = rule["focus"]
        focus["replies"] = ["异地" if zh else "Remote"]
        second = await call("decision_pattern", topic=topic, follow=focus)
        counts = second["structuredContent"]["patterns"][0]["counts"]
        if counts != {("视频" if zh else "Video"): 2}:
            raise RuntimeError("Wrong conditional counts")
        denied = await call("memory_search", query=tag, allow_sensitive=True)
        if not denied["isError"]:
            raise RuntimeError("Unexpected authorization")
        print(
            language,
            "OK",
            len(rows),
            "events",
            counts,
            "rejected escalation",
            flush=True,
        )
    finally:
        client.stdin.close()
        try:
            await asyncio.wait_for(client.wait(), 4)
        except TimeoutError:
            client.kill()
            await client.wait()


async def main():
    for language in ["en", "zh"]:
        with TemporaryDirectory() as directory:
            await asyncio.wait_for(verify(Path(directory).resolve(), language), 35)


if __name__ == "__main__":
    asyncio.run(main())
