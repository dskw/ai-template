import io
import json
import re
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools._lib import Fail, fail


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
    }
    calls = []

    def external(command, **kwargs):
        calls.append((command, kwargs.get("input")))
        if command[:3] == ["gh", "issue", "list"] and "--state" in command:
            found = [{"number": 7, "state": "OPEN", "title": "Hook runs twice"},
                     {"number": 8, "state": "CLOSED", "title": "Stop duplicate hooks"}]
            output = json.dumps(found)
        elif command[:3] == ["gh", "release", "view"]:
            output = '{"tagName":"v1.1.0"}'
        elif command[:3] == ["gh", "issue", "create"]:
            output = f"https://{repo}/issues/10"
        elif command[:4] == ["gh", "issue", "comment", "7"]:
            output = f"https://{repo}/issues/7#issuecomment-1"
        elif command[0] == "git":
            return subprocess.CompletedProcess(command, 1, b"", b"")
        else:
            fail("Unexpected external command in the setup finding selftest.")
        return subprocess.CompletedProcess(command, 0, output.encode("utf-8"), b"")

    def check(condition, message):
        if not condition:
            fail("Setup finding selftest failed. " + message)

    def invoke(*args):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            run(list(args))
        return stdout.getvalue()

    def digest(output):
        found = re.search(r"^Approval digest: ([0-9a-f]{64})$", output, re.MULTILINE)
        check(found is not None, "The preview has no approval digest.")
        return found[1]

    def refused(*args):
        try:
            invoke(*args)
        except Fail:
            return
        fail("Setup finding selftest failed. The command should refuse this input.")

    def save(path, values):
        path.write_text(
            "\n".join(f"{key} = {json.dumps(value)}" for key, value in values.items()) + "\n",
            encoding="utf-8",
        )

    with TemporaryDirectory() as folder, patch("subprocess.run", side_effect=external):
        path = Path(folder) / "finding.toml"
        args = (str(path),)
        invoke("draft", *args)
        check(path.is_file() and all(command[0] != "gh" for command, _ in calls), "The draft must work offline.")
        refused("draft", *args)
        calls.clear()
        save(path, data)
        preview = invoke("preview", *args)
        comment = invoke("preview", *args, "--issue", "7")
        lookup = invoke("lookup", *args)
        check(revision in preview and "Register one hook." in preview, "The preview omits the public payload.")
        changed = {**data, "evidence": "Run the second write hook."}
        save(path, changed)
        refused("submit", *args, "--approve", digest(preview))
        refused("submit", *args, "--issue", "7", "--approve", digest(preview))
        refused("lookup", *args, "--approve", digest(preview))
        save(path, {**data, "evidence": "The log is C:\\Users\\Test\\logs\\private.log."})
        refused("preview", *args)
        check(not calls, "A preview or rejected approval contacted GitHub.")
        save(path, data)
        report = invoke("lookup", *args, "--approve", digest(lookup))
        check("open" in report and "closed" in report and "/v1.1.0" in report, "The lookup omits issues or releases.")
        check("Newer than the installed release" in report, "The lookup did not compare versions.")
        check("Run a write hook" not in repr(calls), "The lookup sent the evidence to GitHub.")
        url = invoke("submit", *args, "--approve", digest(preview))
        check(f"https://{repo}/issues/10" in url, "The report omits the created issue.")
        check(calls[-1][1].decode("utf-8") in preview, "The issue body differs from the preview.")
        url = invoke("submit", *args, "--issue", "7", "--approve", digest(comment))
        check("#issuecomment-" in url and calls[-1][1].decode("utf-8") in comment, "The comment differs from the preview.")
        save(path, {key: value for key, value in data.items() if key != "installed_version"})
        check("Installed template version" not in invoke("preview", *args), "The legacy draft has an invented version.")
    print("Setup finding selftest passed.")
