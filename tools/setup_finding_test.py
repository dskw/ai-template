import io
import json
import subprocess
import tomllib
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools._lib import Fail, fail
from tools.setup_finding import issue_reporter


def check_permissions(root):
    permissions = json.loads((root / ".claude/settings.json").read_text(encoding="utf-8"))["permissions"]
    rule = (root / ".codex/rules/setup-finding.rules").read_text(encoding="utf-8")
    if (permissions["allow"] != ["Bash(python -m tools.setup_finding report *)"]
            or not any("--answer" in item for item in permissions["ask"])
            or rule.strip() != 'prefix_rule(pattern=["python", "-m", "tools.setup_finding", "report"], decision="allow")'):
        fail("Unexpected setup finding permissions.")


def selftest(run):
    repo = "github.com/dskw/ai-template"
    revision = "1234567890abcdef" * 2 + "12345678"
    data = {
        "title": "Stop duplicate hook runs",
        "finding": "Two hooks run for one action.",
        "evidence": "Run a write hook in an empty repository.",
        "suggested_adjustment": "Register one hook.",
        "removes": "The duplicate hook registration.",
        "verification": "The sample action starts one hook.",
        "providers": ["codex"],
        "category": "hooks",
        "installed_revision": revision,
        "installed_version": "1.0.0",
        "reported_by": {"provider": "claude", "model": "claude-sonnet-5-5", "effort": "medium"},
    }
    url = f"https://{repo}/issues/"
    api = "repos/dskw/ai-template"
    calls = []
    issues = [
        {"number": number, "state": state, "title": title, "body": "Existing evidence.", "html_url": f"{url}{number}",
         "labels": [{"name": "deferred"}]}
        for number, state, title in ((7, "open", "Hook runs twice"), (8, "closed", "Stop duplicate hooks"))
    ]
    comments = []
    mode = ""

    def check(condition, message):
        if not condition:
            fail("Setup finding selftest failed. " + message)

    def external(command, **kwargs):
        if command[0] == "git":
            return subprocess.CompletedProcess(command, 1, b"", b"")
        check(command[:4] == ["gh", "api", "--hostname", "github.com"], "Unexpected GitHub command.")
        route = command[4].removeprefix(api + "/")
        payload = json.loads(kwargs["input"]) if kwargs.get("input") else None
        check(command[5:] == (["--method", "POST", "--input", "-"] if payload else []), "Unexpected GitHub arguments.")
        calls.append((route, payload))

        def response(value, code=0):
            return subprocess.CompletedProcess(command, code, json.dumps(value).encode("utf-8"), b"")

        if mode == "offline":
            raise OSError
        if mode == "auth":
            return response("HTTP 401", 1)
        if route == "releases/latest":
            return response({"tag_name": "v1.1.0"})
        if route == "issues?state=all&per_page=100&page=1":
            return response([issues[0]] + [{"pull_request": {}}] * 99)
        if route == "issues?state=all&per_page=100&page=2":
            return response(issues[1:])
        if route in ("issues/7", "issues/8"):
            return response(issues[int(route[-1]) - 7])
        if route == "issues/7/comments?per_page=100&page=1" or route == "issues/8/comments?per_page=100&page=1":
            return response(comments)
        if mode == "denied":
            return response("HTTP 403", 1)
        if route == "issues":
            if mode == "reject labels" and "labels" in payload:
                return response("HTTP 422: labels unavailable", 1)
            number = len(issues) + 8
            labels = [] if mode == "ignore labels" else payload.get("labels", [])
            result = {**payload, "number": number, "state": "open", "html_url": f"{url}{number}",
                      "labels": [{"name": name} for name in labels]}
            issues.append(result)
        elif route == "issues/7/comments":
            result = {**payload, "html_url": f"{url}7#issuecomment-1", "issue_url": f"https://api.github.com/{api}/issues/7"}
            comments.append(result)
        else:
            fail("Unexpected GitHub operation in the setup finding selftest.")
        if mode == "timeout":
            raise subprocess.TimeoutExpired(command, 30)
        if mode == "wrong issue":
            return response({**result, "html_url": "https://github.com/other/project/issues/1"})
        return response(result)

    def invoke(*args):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            run(list(args), folder)
        return stdout.getvalue()

    def refused(message, *args):
        try:
            invoke(*args)
        except Fail as error:
            check(message in str(error), f"Missing diagnostic {message}: {error}")
            return
        fail("Setup finding selftest failed. The command should refuse this input.")

    def save(**fields):
        values = {**data, **fields}
        table = values.pop("reported_by")
        text = "\n".join(f"{key} = {json.dumps(value)}" for key, value in values.items())
        text += "\n[reported_by]\n" + "\n".join(f"{key} = {json.dumps(value)}" for key, value in table.items()) + "\n"
        path.write_text(text, encoding="utf-8")

    with TemporaryDirectory() as temp, patch("subprocess.run", side_effect=external):
        folder = Path(temp).resolve()
        path = folder / "hooks.toml"
        report = ("report", "hooks")
        invoke("draft", "hooks")
        check(path.is_file() and not calls, "The draft must work offline.")
        scaffold = path.read_text(encoding="utf-8")
        check("reported_by = {" in scaffold and tomllib.loads(scaffold + 'installed_revision = "x"\n')["installed_revision"] == "x" and all(f"{key} = " in scaffold for key in ("provider", "model", "effort")),
              "The draft lacks the reporter table.")
        path.unlink()
        with patch.dict("os.environ", {"SETUP_PROVIDER": "claude", "CLAUDE_EFFORT": "High"}):
            invoke("draft", "hooks")
        check('provider = "claude"' in path.read_text(encoding="utf-8") and 'effort = "high"' in path.read_text(encoding="utf-8"),
              "The draft ignores the session variables.")
        path.unlink()
        with patch.dict("os.environ", {"SETUP_PROVIDER": "pi", "CLAUDE_EFFORT": "High"}):
            invoke("draft", "hooks")
        check('provider = "pi"' in path.read_text(encoding="utf-8") and 'effort = ""' in path.read_text(encoding="utf-8"),
              "Another provider must not take the effort of Claude Code.")
        refused("already exists", "draft", "hooks")
        refused("draft id", "report", "../other")
        refused("positive", *report, "--comment", "0")
        project = folder / "bindings"
        project.write_text('product_terms = ["PrivateProduct"]\n', encoding="utf-8")
        for bad in ({"provider": "gpt", "model": "m", "effort": "low"}, {"provider": "pi", "model": "a b", "effort": "low"},
                    {"provider": "pi", "model": "m", "effort": "Low"}, {"provider": "pi", "model": "m", "effort": "x" * 17},
                    {"provider": "pi", "model": "", "effort": "low"}, {"provider": "pi", "model": "m"}):
            save(reported_by=bad)
            refused("reported_by", *report, "--create")
        save(reported_by={"provider": "pi", "model": "m:1/x@2+3", "effort": "unknown"})
        check(not calls, "A bad reporter reached GitHub.")
        save()
        check(issue_reporter("### Reported by\n\nclaude, claude-sonnet-5-5, effort medium\n") == "claude, claude-sonnet-5-5, effort medium"
              and issue_reporter("### Reported by\n\nfoo, m, effort low\n") == "unknown" and issue_reporter(None) == "unknown"
              and issue_reporter("### Reported by\n\nclaude, m, effort Low x\n") == "unknown", "The reporter parser is wrong.")
        with patch("tools._lib.PROJECT_FILE", project):
            for field, private in (("title", "PrivateProduct budget"), ("finding", "privateproduct style"),
                                   ("evidence", "C:\\Users\\Test\\logs\\private.log"), ("verification", "https://internal/path")):
                save(**{field: private})
                refused("private" if field in ("evidence", "verification") else "project terms", *report, "--create")
            check(not calls, "Unsafe text reached a public lookup.")
            for private in ("DB_PASSWORD=samplevalue", '"SERVICE_TOKEN": "samplevalue"', "CLIENT_SECRET: x", "TEST_API_KEY='x'"):
                save(evidence=private)
                refused("private", *report, "--comment", "7")
                check(path.exists() and not calls, "A credential reached GitHub or lost the pending report.")
            save()
            for mode, reason in (("offline", "unavailable"), ("auth", "authentication"), ("denied", "denied")):
                refused(reason, *report, "--create")
                check("Pending: hooks" in invoke("pending"), "A blocked finding disappeared.")
            mode = ""
            calls.clear()
            listing = invoke(*report)
            check("open" in listing and "closed" in listing and "/v1.1.0" in listing, "The lookup omits issues or releases.")
            check("Newer than the installed release" in listing, "The lookup did not compare versions.")
            check("Existing evidence." in invoke(*report, "--inspect", "8"), "Issue details unavailable.")
            check("finding #8" in invoke(*report, "--reuse", "8"), "Could not reuse a closed issue.")
            check(not any(payload for _, payload in calls) and data["title"] not in repr(calls), "A lookup sent project text.")
            save(providers=["pi", "codex"])
            mode = "timeout"
            refused("timed out", *report, "--create")
            check(path.exists(), "A timeout lost the pending report.")
            mode = ""
            result = invoke(*report, "--create")
            check(f"finding #10 {url}10" in result and not invoke("pending"), "The retry did not confirm the existing issue.")
            writes = [payload for _, payload in calls if payload]
            check(len(writes) == 1 and set(writes[0]["labels"]) == {"hooks", "codex", "pi"}, "Duplicate write or missing labels.")
            check("### Reported by\n\nclaude, claude-sonnet-5-5, effort medium\n" in writes[0]["body"], "Missing reporter.")
            check(revision in writes[0]["body"] and data["evidence"] in writes[0]["body"], "Missing public evidence.")
            save()
            mode = "timeout"
            refused("timed out", *report, "--comment", "7")
            mode = ""
            check(data["evidence"] in invoke(*report, "--inspect", "7"), "The retry missed an existing comment.")
            check("finding #7" in invoke(*report, "--comment", "7") and len(comments) == 1, "Duplicate comment.")
            check(set(comments[0]) == {"body", "html_url", "issue_url"}, "A comment changed triage.")
            issues[0]["body"] = "The runner exits with 10"
            save(evidence=issues[0]["body"])
            invoke(*report, "--comment", "7")
            check(len(comments) == 1, "The original issue already contains this evidence.")
            save(evidence="The runner exits with 12")
            result = invoke(*report, "--comment", "7")
            check(f"finding #7 {url}7" in result and "#issuecomment-" in result and len(comments) == 2,
                  "New evidence did not reach the existing issue.")
            save(evidence="The runner exits with 1")
            invoke(*report, "--comment", "7")
            check(len(comments) == 3 and "The runner exits with 1" in comments[-1]["body"].splitlines(),
                  "A partial match discarded a different exit code.")
            for mode in ("reject labels", "ignore labels"):
                save(title=f"Hook permissions {mode}", evidence=f"Affected accounts {mode}.", providers=[])
                before = len(issues)
                result = invoke(*report, "--create")
                check(len(issues) == before + 1 and "finding #" in result and "missing labels" in result and "hooks" in result,
                      "Label restrictions lost a finding or hid the missing label.")
                check("Provider-independent" in issues[-1]["body"], "Provider-independent report mislabeled.")
            save(title="Check destination", evidence="A different issue appeared in the response.")
            mode = "wrong issue"
            refused("destination", *report, "--create")
            check(path.exists(), "A wrong destination counted as a submission.")
    print("Setup finding selftest passed.")
