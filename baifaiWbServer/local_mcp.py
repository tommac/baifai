"""Create a local, on-demand stdio MCP configuration from a checked site release."""
import argparse
import json
import shlex
import shutil
import subprocess
from pathlib import Path

from package import TARGET, package


def build_client(site, dest):
    if not (site/"agents/catalog.json").is_file():
        raise ValueError("run website/check.py before packaging documentation")
    package(site, dest)
    for name in ("wb-direct", "wbserver"):
        shutil.copy2(TARGET/"release"/name, dest/name)
    command = str(dest/"wb-direct")
    args = ["-mcp-stdio", str(dest)]
    # Validate verifier startup on a closed input pipe. The client tests
    # exercise protocol negotiation and tool calls separately.
    subprocess.run([command, *args], input=b"", check=True, timeout=15, capture_output=True)
    server = dict(command=command, args=args)
    (dest/"client.json").write_text(json.dumps(dict(mcpServers={"baifai": server}), indent=2)+"\n")
    fields = [key+" = "+json.dumps(value, ensure_ascii=False) for key, value in server.items()]
    (dest/"codex.toml").write_text("[mcp_servers.baifai]\n"+"\n".join(fields)+"\n")
    # Scope the configuration to the caller's Codex session without editing
    # user preferences. Quote the complete TOML override as one shell argument.
    override = "mcp_servers.baifai={"+", ".join(fields)+"}"
    launcher = dest/"codex-with-baifai"
    launcher.write_text('#!/bin/sh\nexec codex -c '+shlex.quote(override)+' "$@"\n')
    launcher.chmod(0o755)
    print("Local MCP client settings written to", dest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, help="new local directory for the verified bundle and client settings")
    cli.add_argument("--site", type=Path, default=TARGET/"website")
    args = cli.parse_args()
    build_client(args.site, args.output.resolve())
