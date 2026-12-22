import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from tools import migrate, selftests
from tools._lib import ROOT, Fail, branch, dirty_files, fail, head, main, write, write_bytes
from tools.build_wiki_bundle import LIBRARIES
from tools.wiki_write import STARTER, starter_name
from tools.setup_finding import issue_reporter
from tools.setup_growth import APPLIED, REVIEWED
from tools.setup_archive import LOCK, LOCK_SCHEMA, MANIFEST, REPOSITORY, load_zip, lock, manifest, owner, validate_path, version

UPDATE = ".agents/skills/setup-update/SKILL.md"
GITHUB = f"github.com/{REPOSITORY}"
RETIRED_BENCHMARKS = (
    *(f"tools/benchmark_{name}{suffix}.py" for name in ("run", "series", "claude", "codex", "pi") for suffix in ("", "_test")),
    "tools/BENCHMARK.md", "tools/tuning.html", "tools/tuning.py", "tools/tuning_test.py",
)


MOVE = b'MOVED = {"docs/IDEAS.md": "docs/design/IDEAS.md"}\nREMOVED = []\ndef check(root):\n    return []\ndef apply(root):\n    pass\n'


def command(*args, cwd=ROOT, stdin=None):
    result = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True)
    if result.returncode:
        detail = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        fail(f"{' '.join(map(str, args))} failed:\n{detail.strip()}")
    return result.stdout


def tool(cwd, name, *args):
    command(sys.executable, "-B", "-m", "tools." + name, *args, cwd=cwd)
    print(f"ok {name} {' '.join(map(str, args))}".rstrip())


def project_agents(data):
    lines = []
    for line in data.decode("utf-8").splitlines():
        if line.startswith(("- `setup-apply`:", "- `setup-release`:")):
            continue
        lines.append(line)
        if line.startswith("- `project-update`:"):
            lines.append("- `setup-update`: updates the setup from a published release.")
    if sum(line.startswith("- `setup-update`:") for line in lines) != 1:
        fail("AGENTS.md needs one setup-update entry in the project")
    return ("\n".join(lines) + "\n").encode()


def legacy_revision(value):
    if not re.fullmatch("[0-9a-f]{7,40}", value):
        fail("baseline needs the Git SHA of a legacy template commit")
    revision = command("git", "rev-parse", "--verify", value + "^{commit}").decode().strip()
    if not revision.startswith(value):
        fail("baseline needs a commit SHA")
    command("git", "merge-base", "--is-ancestor", revision, "HEAD")
    return revision


def project_files(revision, number, schema=LOCK_SCHEMA):
    legacy = number == "0.0.0"
    source = command("git", "archive", "--format=zip", revision)
    with zipfile.ZipFile(io.BytesIO(source)) as archive:
        if legacy:
            names = set(archive.namelist())
            required = {"AGENTS.md", "tools/provider.py", "tools/setup.py", ".agents/.generated/manifest.json"}
            if not required <= names or names & {MANIFEST, LOCK, "tools/project.toml", "tools/setup_release.py", "tools/setup_update.py"}:
                fail("expected an unbound template commit from before versioned releases")
        data = (ROOT / MANIFEST).read_bytes() if legacy else archive.read(MANIFEST)
        rules = manifest(data)
        files = {}
        for entry in archive.infolist():
            name = entry.filename
            group = owner(rules, name)
            if entry.is_dir() or group in ("", "template") or (group == "generated" and not legacy):
                continue
            validate_path(name)
            if name.startswith(("tools/setup_release", "tools/setup_apply")):
                continue
            if name in (LOCK, "tools/project.toml"):
                fail(f"unexpected file in the project export: {name}")
            files[name] = archive.read(entry)
        if not legacy:
            files[UPDATE] = archive.read("tools/distribution/setup-update/SKILL.md")
            files["AGENTS.md"] = project_agents(files["AGENTS.md"])
            files.update({target: data for name, data in list(files.items()) if (target := starter_name(name))})
    files[LOCK] = f'schema = {1 if legacy else schema}\nrepository = "{REPOSITORY}"\nversion = "{number}"\nrevision = "{revision}"\n'.encode()
    if not legacy:
        digest = hashlib.sha256(files["README.md"]).hexdigest()
        files[LOCK] += f'readme_sha256 = "{digest}"\n'.encode()
    lock(files[LOCK])
    if legacy:
        files[MANIFEST] = data
        return files
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        unpack(files, root)
        tool(root, "provider")
        for path in root.rglob("*"):
            name = path.relative_to(root).as_posix()
            if path.is_file() and owner(rules, name) == "generated":
                files[name] = path.read_bytes()
    return files


def unpack(files, root):
    for name, data in files.items():
        write_bytes(root / name, data)


def package(files, path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    data = buffer.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    write_bytes(path, data)
    write(path.with_suffix(".sha256"), f"{digest}  {path.name}\n")
    return digest


def previous_tag(current=None):
    tags = command("git", "tag", "--list", "v*", "--merged", "HEAD").decode().splitlines()
    stable = []
    for tag in tags:
        if tag == current:
            continue
        try:
            stable.append((version(tag[1:]), tag))
        except Fail:
            continue
    return max(stable)[1] if stable else None


def suggest(previous, changes):
    if previous is None:
        return "1.0.0"
    major, minor, patch = version(previous[1:])
    if re.search(r"^(?:BREAKING[ -]CHANGE:|\w+(?:\([^)]+\))?!:)", changes, re.M | re.I):
        return f"{major + 1}.0.0"
    if re.search(r"^feat(?:\([^)]+\))?:", changes, re.M | re.I):
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def provenance(message):
    """The lines `Applied by` and `Reviewed by` of a commit message. A missing or malformed `Applied by` reads `unknown`."""
    lines = [line.strip() for line in message.splitlines()]
    applied = [line for line in lines if APPLIED.fullmatch(line)]
    reviewed = [line for line in lines if REVIEWED.fullmatch(line)]
    # a code span keeps a value from forming a link or a mention in the notes and the comments
    return [f"{label}: `{value}`" for label, _, value in (line.partition(": ") for line in applied + ([] if applied else ["Applied by: unknown"]) + reviewed)]


def history(span):
    """The provenance lines of each commit of a range, by abbreviated hash, and the full messages."""
    def read(*options):
        data = command("git", "log", *options, "--format=%h%x00%B%x01", span).decode("utf-8", errors="replace")
        return dict(entry.strip("\n").split("\x00", 1) for entry in data.split("\x01") if "\x00" in entry)

    # a merge joins commits that carry their own provenance
    return {name: provenance(text) for name, text in read("--no-merges").items()}, read()


def reporter(issue):
    """The validated Reported by value of a GitHub issue, `unknown` when GitHub gives none."""
    try:
        info = json.loads(command("gh", "issue", "view", str(issue), "--repo", GITHUB, "--json", "body"))
    except (Fail, OSError, ValueError):
        return "unknown"
    return issue_reporter(info.get("body") if isinstance(info, dict) else None)


def stored_reporters(path, issues, reuse):
    """The Reported by value of each issue. The check stores what it read, and the publication reuses it, so a later
    edit of an issue or a failed request cannot change the approved notes."""
    if reuse and path.is_file():
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(found, dict) and set(found) == {str(issue) for issue in issues}:
                return {issue: issue_reporter(f"### Reported by\n\n{found[str(issue)]}\n") for issue in issues}
        except (OSError, ValueError):
            pass
    reporters = {issue: reporter(issue) for issue in issues}
    write(path, json.dumps({str(issue): value for issue, value in reporters.items()}) + "\n")
    return reporters


def closing(tag, link, issue, reporters, messages, trailers):
    """The comment that closes an issue: the release link, its Reported by value and the commits that name the issue."""
    lines = [f"Released in {tag}: {link}", f"Reported by: `{reporters.get(issue, 'unknown')}`"]
    for name, text in messages.items():
        if re.search(rf"#{issue}(?!\d)", text):
            lines.extend(trailers.get(name, ()))
    return "\n".join(lines)


def notes(tag, commits, issues, reason=None, trailers=None, reporters=None):
    lines = [f"# AI template {tag}", "", "## Changes", ""]
    if tag == "v1.0.0":
        lines.extend([
            "- Includes setup changes A01-A226 and SETUP-001 to SETUP-012.",
            "- Report setup findings through GitHub issues.",
            "- Build and check releases locally. Upgrade projects from verified release archives.",
            f"- Initial release commit {commits.split(' ', 1)[0]}.",
        ])
    else:
        for line in commits.splitlines():
            lines.append(f"- {line}")
            lines.extend(f"  - {item}" for item in (trailers or {}).get(line.split(" ", 1)[0], ()))
    if tag == "v3.0.0":
        lines.extend([
            "", "## Upgrade from version 2", "",
            "Pi for Strata replaces Kilo. Before upgrading a bound project, use its existing `project-update` skill to remove "
            "Kilo model bindings and regenerate provider files. See [the upgrade guide](https://github.com/dskw/ai-template/blob/v3.0.0/tools/SETUP.md#upgrade-from-version-2).",
            "", "New projects get a project README during initialization. Upgrades keep the existing README.",
        ])
    if tag == "v4.5.0":
        lines.extend([
            "", "## Upgrade from versions below 4.5.0", "",
            "The installed updater refuses this release. Extract the verified ZIP into an empty folder outside the project. "
            "Run `python -m tools.setup_update apply --target PROJECT --zip ZIP` from that folder.",
        ])
    if reason:
        lines.extend(["", "## Migration", "", f"No migration: {reason}"])
    if issues:
        lines.extend(["", "## Issues", "", *(f"- #{issue}" + (f". Reported by: `{reporters[issue]}`" if reporters and issue in reporters else "")
                                                for issue in issues)])
    return "\n".join(lines) + "\n"


def migration_errors(files, published, number, reason):
    """The errors of the migrations of a release: a changed or dropped published file, a new file for another
    version, and a major version without a migration and without a reason."""
    errors = migrate.lint_errors(ROOT)
    found = {name: data for name, data in files.items() if name.startswith(migrate.FOLDER)}
    old = {name: data for name, data in (published or {}).items() if name.startswith(migrate.FOLDER)}
    errors += [f"{name}: a released migration never changes" for name, data in old.items() if found.get(name) != data]
    if old:
        errors += [f"{name}: a new migration names the release {number}" for name in found.keys() - old.keys()
                   if not name.startswith(f"{migrate.FOLDER}{number}.")]
    if not errors:
        rules = manifest((ROOT / MANIFEST).read_bytes())
        _, gone, _ = migrate.paths(migrate.chain(found, migrate.OLDEST, number), rules, rules)
        errors += [f"{name}: a migration takes this path away, so the release ships no file there" for name in sorted(gone & files.keys())]
    own = any(name.startswith(f"{migrate.FOLDER}{number}.") for name in found)
    if number.endswith(".0.0") and not own and not reason:
        errors.append(f"the major version {number} needs a migration, or --no-migration REASON for the release notes")
    if own and reason:
        errors.append(f"--no-migration contradicts the migration of {number}")
    return errors


def fixture(files, path):
    old = files.copy()
    old[LOCK] = re.sub(rb'version = "[^"]+"', b'version = "0.0.0"', files[LOCK])
    old["AGENTS.md"] += b"\n## Previous release\n"
    del old["tools/SETUP.md"]
    old["tools/retired.txt"] = b"old\n"
    previous = path.with_name("previous.zip")
    package(old, previous)
    return previous


def install(files, path, previous):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        base = load_zip(previous) if previous else files
        unpack(base, root)
        command("git", "init", "-b", "main", cwd=root)
        if (root / "tools/experiment.py").is_file():
            tool(root, "experiment", "create", "trial", "Trial", "What did the run show?")
        documents = {p: p.read_bytes() for p in (root / "experiments").rglob("*.md")}
        if previous:
            for name, data in (
                ("docs/milestones/tmp/logs/agent-runs.jsonl", b'{"agent":"reviewer","tokens":7}\n'),
                ("docs/milestones/tmp/logs/measurements/start.json", b'{"type":"start","plan":"M001-P001","step":"S01","at":1}\n'),
                ("docs/research/tmp/models/raw.jsonl", b'{"task":"local"}\n'),
                ("docs/reviews/20260101-1200-Workflow-Tuning.html", b"Prior report\n"),
                ("tools/benchmark_local.py", b"LOCAL = True\n"),
            ):
                documents[root / name] = data
                write_bytes(root / name, data)
            write(root / "README.md", "Project text\n")
            agents = root / "AGENTS.md"
            write_bytes(agents, b"# Local project\n\n" + agents.read_bytes())
            tool(root, "provider")
            tool(root, "build_wiki_bundle")
            viewer = root / "docs/wiki/index.html"
            custom = viewer.read_bytes() + b"<!-- Project viewer -->\n"
            write_bytes(viewer, custom)
            for key, value in [("user.name", "Setup"), ("user.email", "setup@example.invalid"), ("commit.gpgSign", "false")]:
                command("git", "config", "--local", key, value, cwd=root)
            command("git", "add", ".", cwd=root)
            command("git", "commit", "-m", "Install previous setup", cwd=root)
            tool(root, "setup", "hooks")
            update = ("setup_update", "apply", "--target", root, "--base", previous, "--zip", path)
            retired = [name for name in RETIRED_BENCHMARKS if name in base]
            if retired:
                name = retired[0]
                write_bytes(root / name, base[name] + b"\nLOCAL = True\n")
                command("git", "commit", "-am", "Customize retired source", cwd=root)
                before = command("git", "rev-parse", "HEAD", cwd=root)
                try:
                    tool(ROOT, *update)
                except Fail as error:
                    if "setup conflicts, no changes written:" not in str(error) or name not in str(error).splitlines():
                        raise
                else:
                    fail(f"upgrade overwrote a local edit to {name}")
                if dirty_files(root) or command("git", "rev-parse", "HEAD", cwd=root) != before:
                    fail("upgrade changed the project during a conflict")
                write_bytes(root / name, base[name])
                command("git", "commit", "-am", "Restore previous source", cwd=root)
            tool(ROOT, *update)
            while "pending" in lock((root / LOCK).read_bytes()):
                tool(ROOT, "setup_update", "resolve", "--target", root)
            tool(root, "migrate", "apply")
            if dirty_files(root):
                fail("a repeated migration changed the project")
            if (root / LOCK).read_bytes() != files[LOCK] or (root / "README.md").read_bytes() != b"Project text\n":
                fail("upgrade did not advance the lock and preserve the project README")
            if agents.read_bytes() != b"# Local project\n\n" + files["AGENTS.md"]:
                fail("upgrade did not preserve the local AGENTS.md edit")
            if (any((root / name).exists() for name in (*retired, "tools/retired.txt"))
                    or (root / "tools/SETUP.md").read_bytes() != files["tools/SETUP.md"]):
                fail("upgrade did not install the new setup files and remove retired files")
        else:
            tool(root, "setup", "hooks")
            if command(sys.executable, "-B", "-m", "tools.project", "readme", cwd=root).strip() != b"replace README.md":
                fail("project-init did not recognize the released README")
            tool(root, "provider", "check")
            tool(root, "provider")
        tool(root, "build_wiki_bundle")
        if previous and viewer.read_bytes() != custom:
            fail("upgrade changed the project wiki viewer")
        if any(path.read_bytes() != data for path, data in documents.items()):
            fail("installation changed project files or measurements")
        tool(root, "experiment", "check")
        if not all((root / "docs/wiki/assets" / name).is_file() for name in LIBRARIES):
            fail("the project needs the offline wiki assets")
        if any(not (root / STARTER / name).is_file() for name in ("WIKI_PLAN.md", "wiki/README.md", "wiki/_sidebar.md", "wiki/start/glossary.md")):
            fail("the project needs the starter wiki of the switch to off")
        tool(root, "build_wiki_bundle", "check")
        tool(root, "check")
        tool(root, "benchmark", "report")
        tool(root, "review_yield", "models")
        tool(root, "reports", "milestone")
    print("ok previous upgrade" if previous else "ok fresh install")


def check(path, previous, oldest=None, reason=None):
    files = load_zip(path)
    errors = migration_errors(files, load_zip(previous) if previous else None, lock(files[LOCK])["version"], reason)
    if errors:
        fail("\n".join(errors))
    if UPDATE not in files or UPDATE.replace(".agents/", ".claude/") not in files:
        fail("missing setup-update skill")
    for name in files:
        if (name in RETIRED_BENCHMARKS or name.startswith(("tools/benchmarks/", "tools/setup_release", ".github/", "tools/distribution/"))
                or "/skills/setup-apply/" in name or "/skills/setup-release/" in name):
            fail(f"maintainer file in the ZIP: {name}")
    tool(ROOT, "check")
    # one pass over each selftest, side by side
    if not selftests.recording():
        fail("the release check compares the selftest map: run it in the template with a Python that has sys.monitoring")
    tool(ROOT, "selftests")
    if "tools/selftests.toml" in dirty_files():
        fail("tools/selftests.toml is stale: the full run of the selftests changed it. Commit the file and check the release again")
    if not previous:
        print("No previous release. Check the first upgrade with a local fixture.")
        previous = fixture(files, path)
    # each installation works in its own folder, so the three run side by side
    with ThreadPoolExecutor(max_workers=3) as pool:
        for _ in pool.map(lambda base: install(files, path, base), [None, previous] + ([oldest] if oldest else [])):
            pass


def publish(tag, revision, path, text, issues, comments=None):
    url = command("git", "remote", "get-url", "--push", "--all", "origin").decode().strip()
    if url.removesuffix(".git") not in (f"https://{GITHUB}", f"git@github.com:{REPOSITORY}", f"ssh://git@{GITHUB}"):
        fail(f"origin must push to {GITHUB}")
    repo = ("--repo", GITHUB)
    to_close = []
    for issue in issues:
        info = json.loads(command("gh", "issue", "view", str(issue), *repo, "--json", "number,state"))
        if info["state"] == "OPEN":
            to_close.append(issue)
    refs = "refs/tags/" + tag
    if not command("git", "tag", "--list", tag):
        command("git", "tag", tag, revision)
    if command("git", "rev-parse", refs + "^{}").decode().strip() != revision:
        fail(f"{tag} names another revision")
    command("git", "push", "--atomic", "--no-follow-tags", "origin", f"{revision}:refs/heads/main", f"{refs}:{refs}")
    assets = [path, path.with_suffix(".sha256")]
    try:
        command("gh", "release", "create", tag, *assets, *repo, "--verify-tag", "--title", f"AI template {tag}",
                "--notes-file", "-", stdin=text.encode())
    except Fail as error:
        release = json.loads(command("gh", "release", "view", tag, *repo, "--json", "body,isDraft,assets"))
        found = {item["name"]: item.get("digest") for item in release["assets"]}
        expected = {asset.name: "sha256:" + hashlib.sha256(asset.read_bytes()).hexdigest() for asset in assets}
        if release["isDraft"] or release["body"].strip() != text.strip() or found != expected:
            raise error
    link = f"https://{GITHUB}/releases/tag/{tag}"
    print(link)
    for issue in to_close:
        command("gh", "issue", "close", str(issue), *repo, "--comment", (comments or {}).get(issue, f"Released in {tag}: {link}"))


def preview(tag, revision, digest, text):
    plan = f"Push {revision} to {GITHUB} main and tag {tag}\nPublish ai-template-{tag[1:]}.zip and its SHA256 {digest}\n"
    plan += "Close only the issues listed below after publication.\n\n" + text
    return plan, hashlib.sha256(plan.encode()).hexdigest()


def selftest():
    data = project_agents((ROOT / "AGENTS.md").read_bytes())
    rules = manifest((ROOT / MANIFEST).read_bytes())
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sample.zip"
        files = {"b": b"sample", "a": b"first"}
        digest = package(files, path)
        again = package(dict(reversed(list(files.items()))), path)
        with zipfile.ZipFile(path) as archive:
            checks = {
                "semver first release": suggest(None, "initial") == "1.0.0",
                "semver major": suggest("v1.2.3", "feat(api)!: removed") == "2.0.0",
                "semver minor": suggest("v1.2.3", "feat: added") == "1.3.0",
                "semver patch": suggest("v1.2.3", "fix: repaired") == "1.2.4",
                "project skills": b"setup-update" in data and b"setup-apply" not in data and b"setup-release" not in data,
                "ownership": owner(rules, UPDATE) == "setup" and owner(rules, "tools/setup_release.py") == "template",
                "benchmark ownership": owner(rules, "tools/benchmarks/trials.py") == "template"
                and all(owner(rules, name) == "setup" for name in (*RETIRED_BENCHMARKS, "tools/benchmark.py")),
                "wiki ownership": owner(rules, "vendor/mermaid.min.js") == "setup" and all(
                    owner(rules, "docs/wiki/" + name) == "project" for name in ("README.md", "index.html", "assets/theme.css", "assets/offline.js")
                ) and owner(rules, STARTER + "wiki/README.md") == "setup" and (starter_name("docs/wiki/README.md"), starter_name("docs/wiki/index.html"), starter_name("docs/WIKI_PLAN.md")) == (
                    STARTER + "wiki/README.md", None, STARTER + "WIKI_PLAN.md"
                ),
                "reproducible archive": digest == again and archive.namelist() == ["a", "b"] and archive.read("a") == b"first",
                "approval covers issues": preview("v1.0.1", "abc", digest, notes("v1.0.1", "", []))[1]
                != preview("v1.0.1", "abc", digest, notes("v1.0.1", "", [3]))[1],
                "approval covers assets": preview("v1.0.1", "abc", digest, "")[1] != preview("v1.0.1", "abc", "different", "")[1],
                "first release": "SETUP-012" in notes("v1.0.0", "abc", []),
                "release notes": "added" in notes("v1.0.1", "abc added", []) and "#12" in notes("v1.0.1", "", [12]),
                "a changed released migration": any("never changes" in line for line in migration_errors(
                    {migrate.FOLDER + "4.3.0.md": b"new"}, {migrate.FOLDER + "4.3.0.md": b"old"}, "4.6.0", None)),
                "a dropped released migration": any("never changes" in line for line in migration_errors({}, {migrate.FOLDER + "4.3.0.md": b"old"}, "4.6.0", None)),
                "a new migration for another version": any("names the release 4.6.0" in line for line in migration_errors(
                    {migrate.FOLDER + "4.3.0.md": b"old", migrate.FOLDER + "4.5.0.py": b""}, {migrate.FOLDER + "4.3.0.md": b"old"}, "4.6.0", None)),
                "the first migrations name earlier versions": not migration_errors({migrate.FOLDER + "4.3.0.md": b"old"}, {}, "4.5.0", None),
                "a major version needs a migration or a reason": any("major version 5.0.0" in line for line in migration_errors({}, {}, "5.0.0", None))
                and not migration_errors({}, {}, "5.0.0", "no file moves") and not migration_errors({migrate.FOLDER + "5.0.0.py": b""}, {}, "5.0.0", None),
                "a file at a path that a migration takes away": any("ships no file there" in line for line in migration_errors(
                    {"docs/IDEAS.md": b"", migrate.FOLDER + "4.5.0.py": MOVE}, {}, "4.5.0", None)),
                "a reason beside a migration": bool(migration_errors({migrate.FOLDER + "5.0.0.py": b""}, {}, "5.0.0", "none")),
                "provenance of a commit": provenance("x\n\nApplied by: human\nReviewed by: claude, m-1, effort high")
                == ["Applied by: `human`", "Reviewed by: `claude, m-1, effort high`"]
                and provenance("x\nApplied by: bad") == ["Applied by: `unknown`"]
                and provenance("x\nApplied by: claude, @victim, effort high") == ["Applied by: `unknown`"]
                and provenance("x\nApplied by: gpt, m, effort high") == ["Applied by: `unknown`"],
                "no mention and no link from an issue": all(issue_reporter(f"### Reported by\n\nclaude, {value}, effort high\n") == "unknown"
                                                            for value in ("@victim", "@org/team", "https://example.org/x", "a//b"))
                and issue_reporter("### Reported by\n\nclaude, model-1@20260101, effort high\n") != "unknown",
                "provenance in the notes": "  - Applied by: human" in notes("v1.0.1", "abc1234 sub", [], None, {"abc1234": ["Applied by: human"]})
                and "- #4. Reported by: `unknown`" in notes("v1.0.1", "abc sub", [4], None, {}, {4: "unknown"}),
                "closing comment": closing("v1.0.1", "L", 4, {4: "pi, m, effort low"}, {"a": "Refs #4", "b": "Refs #45"},
                                           {"a": ["Applied by: human"], "b": ["Applied by: unknown"]})
                == "Released in v1.0.1: L\nReported by: `pi, m, effort low`\nApplied by: human",
                "the reason in the notes": "No migration: no file moves" in notes("v5.0.0", "abc", [], "no file moves"),
            }
    for name, result in checks.items():
        if not result:
            fail(f"setup_release selftest failed: {name}")
    print(f"setup_release selftest passed: {len(checks)} checks")


def release(options):
    revision = head()
    if options.action == "suggest":
        previous = previous_tag()
        commits = command("git", "log", "--format=%B", f"{previous}..HEAD" if previous else "HEAD")
        print(suggest(previous, commits.decode("utf-8")))
        return
    if options.action == "baseline":
        revision = legacy_revision(options.revision)
        number = "0.0.0"
    else:
        number = options.version
        if number == "0.0.0":
            fail("version 0.0.0 is reserved for legacy baselines")
    target = version(number)
    tag = "v" + number
    path = options.out.resolve() / f"ai-template-{number}.zip"
    if options.action in ("baseline", "export"):
        digest = package(project_files(revision, number), path)
        print(f"{digest}  {path}")
        return
    if branch() != "main" or dirty_files():
        fail("release checks need a clean main branch")
    previous = previous_tag(tag)
    base = options.previous
    if previous:
        if target <= version(previous[1:]):
            fail(f"choose a version above {previous}")
        base = base or path.with_name(f"ai-template-{previous[1:]}.zip")
        info = lock(load_zip(base)[LOCK])
        if info["version"] != previous[1:] or info["revision"] != command("git", "rev-parse", previous + "^{}").decode().strip():
            fail(f"expected the previous release ZIP for {previous}")
    if base and base.resolve() == path:
        fail("the previous ZIP must differ from the new ZIP")
    issues = sorted(set(options.issue))
    if any(issue <= 0 or issue >= 2**31 for issue in issues):
        fail("invalid issue number")
    commits = command("git", "log", "--format=%h %s", f"{previous}..HEAD").decode("utf-8") if previous else revision
    if not commits.strip():
        fail("no new commits")
    trailers, messages = history(f"{previous}..HEAD") if previous else ({}, {})
    reporters = stored_reporters(path.with_suffix(".reporters.json"), issues, options.action == "publish")
    text = notes(tag, commits, issues, options.no_migration, trailers, reporters)
    with tempfile.TemporaryDirectory() as folder:
        candidate = Path(folder) / path.name
        digest = package(project_files(revision, number), candidate)
        oldest = None
        if previous and version(previous[1:]) > version(migrate.OLDEST):
            # the chain from the oldest supported version runs on a project ZIP that is built from its tag
            oldest = Path(folder) / f"ai-template-{migrate.OLDEST}.zip"
            start = command("git", "rev-parse", f"v{migrate.OLDEST}^{{}}").decode().strip()
            package(project_files(start, migrate.OLDEST, 1), oldest)
        check(candidate, base, oldest, options.no_migration)
        if revision != head() or dirty_files():
            fail("the release tree changed during the checks")
        plan, approval = preview(tag, revision, digest, text)
        print(plan)
        if options.action == "publish":
            if options.approve != approval:
                fail("approval does not match the release preview")
            link = f"https://{GITHUB}/releases/tag/{tag}"
            comments = {issue: closing(tag, link, issue, reporters, messages, trailers) for issue in issues}
            publish(tag, revision, candidate, text, issues, comments)
        else:
            write_bytes(path, candidate.read_bytes())
            write_bytes(path.with_suffix(".sha256"), candidate.with_suffix(".sha256").read_bytes())
            write(path.with_suffix(".md"), text)
            print(f"Artifacts: {path.parent}\nApproval digest: {approval}")


def run(args):
    parser = argparse.ArgumentParser(prog="python -m tools.setup_release")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("selftest")
    actions.add_parser("suggest")
    for action in ("baseline", "export", "check", "publish"):
        sub = actions.add_parser(action)
        sub.add_argument("revision" if action == "baseline" else "version")
        sub.add_argument("--out", type=Path, required=True)
        if action in ("check", "publish"):
            sub.add_argument("--previous", type=Path)
            sub.add_argument("--issue", action="append", type=int, default=[])
            sub.add_argument("--no-migration", metavar="REASON", help="why a major version ships no migration")
        if action == "publish":
            sub.add_argument("--approve", required=True)
    options = parser.parse_args(args)
    try:
        if options.action == "selftest":
            return selftest()
        release(options)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
        fail(f"setup_release: {error}")


if __name__ == "__main__":
    main(run)
