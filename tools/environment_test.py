import json
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tools._lib import MILESTONES, ROOT, fail, read, run, write, write_bytes

TOOLS = """
[environment.engine]
version = "4.6"
probe = ["fixture-engine", "{root}/engine.py", "version"]
verify = ["{tool}", "{root}/engine.py", "run"]

[environment.web]
version = "4.6"
probe = ["python", "{root}/engine.py", "templates"]
install = ["python", "{root}/engine.py", "install", "{version}"]
verify = ["python", "{root}/engine.py", "export"]
"""

ENGINE = """import os, sys
from pathlib import Path

home = Path(os.environ["FIXTURE_HOME"])
templates = home / "templates"
action = sys.argv[1]
if action == "version":
    print(os.environ["FIXTURE_VERSION"])
elif action == "templates":
    if not templates.exists():
        sys.exit(3)
    print(templates.read_text(encoding="utf-8"))
elif action == "install":
    with (home / "calls").open("a", encoding="utf-8") as log:
        log.write("install")
    templates.write_text(sys.argv[2], encoding="utf-8")
    sys.exit(int(os.environ["INTERRUPT"]))
elif action == "export":
    Path("index.html").write_text("<p>test</p>", encoding="utf-8")
    if templates.read_text(encoding="utf-8") != "4.6" or "test" not in Path("index.html").read_text(encoding="utf-8"):
        sys.exit(1)
elif action != "run" or os.environ["FAIL_RUN"] == "1":
    print(os.environ["FIXTURE_PRIVATE"])
    sys.exit(1)
"""

MCP = """- name: search
  command: python
  args: [search_mcp.py]
  used_for: Search design files
- name: catalog
  url: https://example.invalid/mcp
  env: [FIXTURE_PRIVATE]
  used_for: Check the catalog
"""

SERVER = """import json, sys
from pathlib import Path
for line in sys.stdin:
    request = json.loads(line)
    if request["method"] == "tools/list":
        result = {"tools": [{"name": "search"}]}
    else:
        text = Path("design.txt").read_text(encoding="utf-8")
        result = {"isError": request["params"]["arguments"]["term"] not in text, "content": [{"type": "text", "text": text}]}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}))
"""


def selftest():
    folder = MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp) / "sample"
        home = Path(temp) / "host"
        home.mkdir()
        env = {"FIXTURE_HOME": str(home), "FIXTURE_VERSION": "4.6", "SETUP_TOOL_ENGINE": sys.executable,
               "FIXTURE_PRIVATE": "private-fixture-value", "INTERRUPT": "0", "FAIL_RUN": "0"}

        def command(*args, module="setup", refusal=""):
            code, output = run([sys.executable, "-B", "-m", "tools." + module, *args], cwd=root, env=env)
            if bool(code) != bool(refusal) or refusal not in output or env["FIXTURE_PRIVATE"] in output:
                fail(f"environment selftest failed for {module} {args}, expected {refusal or 'success'}")
            return output

        for pattern in ("tools/*.py", "tools/providers/*.py"):
            for path in ROOT.glob(pattern):
                write_bytes(root / path.relative_to(ROOT), path.read_bytes())
        write(root / "AGENTS.md", "# Sample\n")
        write(root / ".agents/skills/sample/SKILL.md", "---\nname: sample\ndescription: Check a sample\n---\n")
        write(root / ".agents/mcp.yaml", "[]\n")
        write(root / "tools/project.toml", TOOLS)
        write(root / "engine.py", ENGINE)
        write(root / "search_mcp.py", SERVER)
        candidate = Path(temp) / "candidate"
        hints = [".agents/skills/word-check/SKILL.md", "prototype/sample.txt", "tools/card_tally.txt"]
        for path in [*hints, "build/project.json", "experiments/EXP001-test/tmp/package.json",
                     "experiments/EXP001-test/build/test.py", "prototype/node_modules/pkg/package.json", "dist/plugin.js"]:
            write(candidate / path, "sample\n")
        if json.loads(command("inventory", str(candidate)))["evidence"] != hints:
            fail("environment selftest: missed project folders or included generated files")
        write(candidate / "prototype/demo/cards.txt", "sample\n")
        hints[1] = "prototype/"
        for path, content in (("package.json", "{}"), (".mcp.json", '{"command":"python search_mcp.py"}'),
                              ("search_mcp.py", 'open("started", "w")'), (".git/hooks/pre-commit", "#!/bin/sh\ntouch started")):
            write(candidate / path, content)
        snapshot = {p: p.read_bytes() for p in candidate.rglob("*") if p.is_file()}
        scan = json.loads(command("inventory", str(candidate), "--program", "fixture-engine"))
        expected = sorted([*hints, ".mcp.json", "package.json", "search_mcp.py"])
        if scan["evidence"] != expected or snapshot != {p: p.read_bytes() for p in candidate.rglob("*") if p.is_file()}:
            fail("environment selftest: inventory missed evidence or wrote into the candidate")
        preview = command("restore")
        digest = preview.split()[-1]
        command("restore", "--verify", digest, refusal="web: missing")
        env["FIXTURE_VERSION"] = "4.5"
        command("restore", "--apply", digest, refusal="incompatible")
        env["FIXTURE_VERSION"] = "4.6"
        env["FAIL_RUN"] = "1"
        command("restore", "--apply", digest, refusal="functional check failed")
        env["FAIL_RUN"] = "0"
        write(root / "engine.py", ENGINE + "\n")
        command("restore", "--apply", digest, refusal="inputs changed")
        write(root / "engine.py", ENGINE)
        write(root / "tools/project.toml", TOOLS.replace('"install",', '"replace",'))
        command("restore", "--apply", digest, refusal="inputs changed")
        for invalid in ("C:/fixture/engine", "/opt/fixture", "--token=fixture"):
            write(root / "tools/project.toml", TOOLS.replace("fixture-engine", invalid))
            command("restore", refusal="environment.engine.probe")
        write(root / "tools/project.toml", TOOLS.replace('"install", "{version}"', '"install"'))
        command("restore", refusal="environment.web.install")
        open_tools = TOOLS.replace('version = "4.6"\n', "", 1)
        write(root / "tools/project.toml", open_tools.replace('"version"]', '"{version}"]'))
        command("restore", refusal="environment.engine.probe")
        write(root / "tools/project.toml", open_tools)
        open_digest = command("restore", "engine").split()[-1]
        for version in ("4.5", "4.7"):
            env["FIXTURE_VERSION"] = version
            if "engine: verified" not in command("restore", "engine", "--verify", open_digest):
                fail("environment selftest: refused a verified tool without a bound version")
        env["FAIL_RUN"] = "1"
        command("restore", "engine", "--verify", open_digest, refusal="functional check failed")
        env["FAIL_RUN"] = "0"
        env["FIXTURE_VERSION"] = "4.6"
        write(root / "tools/project.toml", TOOLS)
        command("restore", "engine", "--apply", command("restore", "engine").split()[-1])
        if list(home.iterdir()):
            fail("environment selftest: installation before approval or outside the selected scope")
        env["INTERRUPT"] = "1"
        command("restore", "--apply", digest, refusal="installation incomplete")
        env["INTERRUPT"] = "0"
        for machine in (home, Path(temp) / "another host"):
            machine.mkdir(exist_ok=True)
            env["FIXTURE_HOME"] = str(machine)
            for _ in range(2):
                output = command("restore", "--apply", digest)
                if "web: verified" not in output or read(machine / "calls") != "install":
                    fail("environment selftest: export failed or repeated installation")
        if list(root.rglob("index.html")):
            fail("environment selftest: fixture escaped the temporary folder")
        command(module="provider")
        if json.loads(read(root / ".mcp.json"))["mcpServers"]:
            fail("environment selftest: activated an unapproved server")
        write(root / ".agents/mcp.yaml", MCP)
        report = command(module="provider")
        if "Pi: needs the runtime extensions" not in report or "catalog is left out" not in report or "trust" not in report or "verified" in report:
            fail("environment selftest: missing trust or support notice")
        for path in ("tools/project.toml", ".agents/mcp.yaml", ".mcp.json", ".codex/config.toml", ".agents/mcp_config.json", ".pi/mcp.json", ".pi/settings.json"):
            if any(value in read(root / path) for value in (env["FIXTURE_PRIVATE"], temp, sys.executable)):
                fail("environment selftest: generated a local path or private value")
        settings = root / ".codex/config.toml"
        server = tomllib.loads(read(settings))["mcp_servers"]["search"]
        messages = [{"method": "tools/list"}] + [{"method": "tools/call", "params": {"name": "search", "arguments": {"term": term}}}
                                                  for term in ("route", "absent")]
        data = "".join(json.dumps(dict(item, id=i, jsonrpc="2.0")) + "\n" for i, item in enumerate(messages)).encode()
        def search(name):
            tree = Path(temp) / name
            write(tree / "design.txt", name + " route")
            write(tree / "search_mcp.py", read(root / "search_mcp.py"))
            code, output = run([server["command"], *server["args"]], cwd=tree, stdin=data)
            tools, good, bad = [json.loads(line)["result"] for line in output.splitlines()]
            if code or tools["tools"][0]["name"] != "search" or good["isError"] or good["content"][0]["text"] != name + " route" or not bad["isError"]:
                fail("environment selftest: wrong tool, worktree or search result")

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(search, ("first", "second")))
        before = read(settings)
        write(settings, before + "\n[local]\n")
        command(module="provider", refusal="preserve local settings")
        if "[local]" not in read(settings):
            fail("environment selftest: lost local provider settings")
        write(settings, before)
        write(root / ".agents/mcp.yaml", "[]\n")
        command(module="provider")
        if "mcp_servers" in tomllib.loads(read(settings)) or read(root / "search_mcp.py") != SERVER:
            fail("environment selftest: removing a registration changed the implementation")
    print("environment selftest passed")
