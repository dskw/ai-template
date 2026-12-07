import re

from tools._lib import PROJECT_FILE, any_match, fail, git, load_project, main, run as shell

EXCLUDED = ("denial of service", "rate limits", "resource exhaustion")
DEPENDENCY_LIST = "dependency list"
DEPENDENCY_INSTRUCTIONS = "Check each new or changed dependency: its source, its version and its known advisories. The plan gate runs the dependency audit."
USAGE = "usage: python -m tools.security <scope <commit> | audit | selftest>"


def binding(project):
    return project.get("security", {})


def binding_errors(project):
    table = binding(project)
    if not isinstance(table, dict):
        return ["tools/project.toml: [security] must be a table"]
    found = []
    label = "tools/project.toml: [security]"
    if "audit" in table and not (isinstance(table["audit"], str) and table["audit"].strip()):
        found.append(f"{label} audit must be one command line")
    if not is_text_list(table.get("manifests", [])):
        found.append(f"{label} manifests must be a list of globs")
    include = table.get("include", [])
    if not is_text_list(include) or any(item not in EXCLUDED for item in include):
        found.append(f"{label} include must be a list of {', '.join(EXCLUDED)}")
    boundaries = table.get("boundary", [])
    if not isinstance(boundaries, list):
        return found + [f"{label} boundary must be a list of [[security.boundary]] tables"]
    for number, entry in enumerate(boundaries, 1):
        name = f"tools/project.toml: [[security.boundary]] {number}"
        if not isinstance(entry, dict):
            found.append(f"{name} must be a table")
            continue
        for key in ("name", "instructions"):
            if not (isinstance(entry.get(key), str) and entry[key].strip()):
                found.append(f"{name}: {key} must be a text")
        paths, patterns = entry.get("paths", []), entry.get("patterns", [])
        if not is_text_list(paths) or not is_text_list(patterns) or not (paths or patterns):
            found.append(f"{name}: paths and patterns must be lists of text, and one of them must hold an entry")
            continue
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as error:
                found.append(f"{name}: the pattern {pattern} is no regular expression: {error}")
    return found


def is_text_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def touched(table, files, lines):
    """The trust boundaries that a change touches, as (name, instructions, reasons). A path or a changed line that
    matches a pattern names a boundary. A changed manifest names the dependency list."""
    found = []
    for entry in table.get("boundary", []):
        reasons = [name for name in files if any_match(name, entry.get("paths", []))]
        for pattern in entry.get("patterns", []):
            if any(re.search(pattern, line) for line in lines):
                reasons.append(f"a changed line matches {pattern}")
        if reasons:
            found.append((entry["name"], entry["instructions"], reasons))
    manifests = [name for name in files if any_match(name, table.get("manifests", []))]
    if manifests:
        found.append((DEPENDENCY_LIST, DEPENDENCY_INSTRUCTIONS, manifests))
    return found


def changed_lines(diff, extensions):
    """The added and removed lines of the files with an extension of the languages of the bindings."""
    lines, source = [], False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            source = line.endswith(tuple(extensions))
        elif source and line[:1] in "+-" and not line.startswith(("+++", "---")):
            lines.append(line[1:])
    return lines


def scope_text(table, files, lines):
    found = touched(table, files, lines)
    if not found:
        return "security review: no, the change touches no trust boundary"
    out = ["security review: yes"]
    for name, instructions, reasons in found:
        out.append(f"boundary {name}: {'; '.join(reasons)}")
        out.append(f"  {instructions}")
    include = table.get("include", [])
    excluded = [item for item in EXCLUDED if item not in include]
    out.append(f"included: {', '.join(include) or 'none'}")
    out.append(f"excluded: {', '.join(excluded) or 'none'}")
    return "\n".join(out)


def audit_errors(table, files):
    """The failure of the dependency audit when a manifest of the dependency list changed."""
    if "audit" not in table or not any(any_match(name, table.get("manifests", [])) for name in files):
        return []
    return run_audit(table)


def run_audit(table):
    code, output = shell(table["audit"])
    return [f"the dependency audit fails: {table['audit']}\n{output.rstrip()}"] if code != 0 else []


def project_binding():
    project = load_project() if PROJECT_FILE.exists() else {}
    found = binding_errors(project)
    if found:
        fail("\n".join(found))
    return binding(project)


def scope(commit):
    """The scope text of the diff since the commit: the touched trust boundaries, or that no security review runs."""
    table = project_binding()
    extensions = [extension for entry in load_project().get("language", []) for extension in entry.get("extensions", [])]
    files = git("diff", "--name-only", commit).splitlines()
    return scope_text(table, files, changed_lines(git("diff", "-U0", commit), extensions))


SAMPLE = {
    "audit": "python -c \"pass\"",
    "manifests": ["deps.lock", "**/deps.toml"],
    "include": ["resource exhaustion"],
    "boundary": [
        {"name": "peer messages", "paths": ["src/net/**"], "patterns": [r"\bFromPeer\b"], "instructions": "Another player sends these messages."},
        {"name": "control socket", "paths": ["src/control.rs"], "instructions": "The socket binds to the loopback address."},
    ],
}


def selftest():
    failures, checks = [], []

    def expect(title, condition):
        checks.append(title)
        if not condition:
            failures.append(title)

    peer = touched(SAMPLE, ["src/fight.rs"], ["    app.add_message::<FromPeer<Shout>>();"])
    expect("a new peer message outside the boundary paths touches the peer boundary", [item[0] for item in peer] == ["peer messages"])
    expect("a file of the boundary paths touches its boundary", [item[0] for item in touched(SAMPLE, ["src/control.rs"], [])] == ["control socket"])
    expect("a shader change touches no boundary", touched(SAMPLE, ["assets/shaders/glow.wesl"], ["let glow = 1.0;"]) == [])
    expect("a shader change prints no security review", scope_text(SAMPLE, ["assets/shaders/glow.wesl"], []).startswith("security review: no"))
    text = scope_text(SAMPLE, ["src/net/link.rs"], [])
    expect("the scope names the instructions and the included categories", "Another player sends" in text and "included: resource exhaustion" in text and "excluded: denial of service, rate limits" in text)
    expect("a lock file change touches the dependency list", [item[0] for item in touched(SAMPLE, ["deps.lock"], [])] == [DEPENDENCY_LIST])
    expect("a passing audit after a lock file change gives no error", audit_errors(SAMPLE, ["deps.lock"]) == [])
    failing = {**SAMPLE, "audit": "python -c \"import sys; sys.exit(1)\""}
    expect("a failing audit after a lock file change fails", len(audit_errors(failing, ["crates/a/deps.toml"])) == 1)
    expect("no manifest change runs no audit", audit_errors(failing, ["src/fight.rs"]) == [])
    diff = "diff --git a/src/fight.rs b/src/fight.rs\n+FromPeer\ndiff --git a/docs/notes.md b/docs/notes.md\n+FromPeer in a document\n"
    expect("only the changed lines of source files count", changed_lines(diff, [".rs"]) == ["FromPeer"])
    expect("the sample binding passes", binding_errors({"security": SAMPLE}) == [])
    broken = {"include": ["memory safety"], "boundary": [{"name": "x", "patterns": ["("]}, {"name": "y", "instructions": "z"}]}
    expect("a wrong include, a missing text, a bad pattern and a boundary without paths fail", len(binding_errors({"security": broken})) == 4)
    if failures:
        fail("security selftest failed:\n" + "\n".join(failures))
    print(f"security selftest passed: {len(checks)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if len(args) == 2 and args[0] == "scope":
        print(scope(args[1]))
    elif args == ["audit"]:
        table = project_binding()
        if "audit" not in table:
            fail("tools/project.toml: [security] binds no audit command")
        found = run_audit(table)
        if found:
            fail("\n".join(found))
        print("dependency audit ok")
    else:
        fail(USAGE)


if __name__ == "__main__":
    main(run)
