import argparse
import json
import re
import os
import subprocess
import tomllib

from tools import _lib
from tools._lib import ROOT, Fail, fail, main, require_main, run as shell, write
from tools.setup_archive import LOCK, REPOSITORY, lock, version as archive_version

URL = f"https://github.com/{REPOSITORY}"
API = f"repos/{REPOSITORY}"
DRAFTS = ROOT / "docs/research/tmp/setup-findings"
CATEGORIES = ("skills", "agents", "hooks", "tools", "conventions", "bootstrap")
PROVIDERS = ("codex", "claude", "antigravity", "pi")
FIELDS = {
    "finding": "Finding",
    "evidence": "Evidence",
    "suggested_adjustment": "Suggested adjustment",
    "removes": "Removes",
    "verification": "Verification",
}
REVISION = re.compile(r"[0-9a-f]{40}")
MODEL = re.compile(_lib.ACTOR_MODEL)
EFFORT = re.compile(r"[a-z]{1,16}")
EFFORT_VARIABLES = ("CLAUDE_EFFORT", "CLAUDE_CODE_EFFORT_LEVEL")
REPORTED = re.compile(_lib.ACTOR)
PRIVATE = re.compile(
    r"\b(?:gh[pousr]_|github_pat_|sk-)[A-Z0-9_-]{12,}\b|\bAKIA[A-Z0-9]{16}\b"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b\w*(?:(?:api|secret|access|private)[_ -]?key|password|passwd|passphrase|pwd|token|secret|authorization)"
    r"['\"`]?\s*[:=]\s*\S"
    r"|(?<![\w/])(?:[A-Z]:[\\/]|\\\\[^\\\s]+\\|/[^/\s]+/)"
    r"|(?:[a-z][a-z0-9+.-]*://|(?<!\w)@[\w-]+|\bbearer\s+\S{8,}|~~~|```)"
    r"|\b(?:localhost|127\.0\.0\.1)(?=[:/\s]|$)"
    r"|\b[\w.+-]+@[\w.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)


def version(value):
    try:
        return archive_version(value.removeprefix("v")) if isinstance(value, str) else None
    except Fail:
        return None


def read_file(path, limit):
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except OSError:
        fail(f"Cannot read {path.name}.")
    if len(data) > limit:
        fail(f"{path.name} exceeds {limit} bytes.")
    return data


def installed(optional=False):
    lock_path = ROOT / LOCK
    if lock_path.exists():
        try:
            data = lock(read_file(lock_path, 4096))
        except Fail:
            fail("Invalid tools/setup.lock.")
        return data["revision"], data["version"]
    _, origin = shell(["git", "config", "--get", "remote.origin.url"])
    if origin.strip() in (URL, URL + ".git", f"git@github.com:{REPOSITORY}.git"):
        _, revision = shell(["git", "rev-parse", "HEAD"])
        revision = revision.strip()
        if REVISION.fullmatch(revision):
            _, tag = shell(["git", "describe", "--tags", "--exact-match", "HEAD"])
            tag = tag.strip()
            return revision, tag.removeprefix("v") if version(tag) else ""
    if optional:
        return "", ""
    fail("Record the installed template revision in the draft or use tools/setup.lock.")


def scaffold(path):
    if path.exists() or path.with_suffix(".toml.tmp").is_symlink():
        fail("The draft already exists.")
    revision, release = installed(optional=True)
    lines = [f'{field} = ""' for field in ("title", *FIELDS)]
    lines.extend(["providers = []", 'category = ""'])
    if revision:
        lines.append(f'installed_revision = "{revision}"')
    if release:
        lines.append(f'installed_version = "{release}"')
    provider = os.environ.get("SETUP_PROVIDER", "")
    # the effort variables belong to Claude Code, so another provider leaves the effort to the agent
    names = EFFORT_VARIABLES if provider == "claude" else ()
    effort = next((value for value in map(os.environ.get, names) if value and EFFORT.fullmatch(value.lower())), "")
    # an inline table, so a key that the agent appends stays at the top level
    lines.append(f'reported_by = {{ provider = "{provider if provider in PROVIDERS else ""}", model = "", effort = "{effort.lower()}" }}')
    try:
        write(path, "\n".join(lines) + "\n")
    except OSError:
        fail("Cannot write the draft.")
    print(f"Draft saved to {path}")


def public_text(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        fail(f"{field} must have 1 to {limit} characters.")
    if any(not char.isprintable() and char not in "\n\t" for char in value):
        fail(f"{field} contains a control character.")
    if PRIVATE.search(value):
        fail(f"{field} may contain private information. Replace it with a generic example.")
    return value.strip()


def reported_by(value):
    """The validated reporter of a draft table, or None."""
    if not isinstance(value, dict) or value.keys() != {"provider", "model", "effort"}:
        return None
    provider, model, effort = (value[key] for key in ("provider", "model", "effort"))
    if (provider not in PROVIDERS or not isinstance(model, str) or not MODEL.fullmatch(model)
            or not isinstance(effort, str) or not EFFORT.fullmatch(effort)):
        return None
    return f"{provider}, {model}, effort {effort}"


def issue_reporter(text):
    """The Reported by value of an issue body, or `unknown` when it is absent or invalid."""
    _, heading, section = ("\n" + (text or "").replace("\r\n", "\n")).partition("\n### Reported by\n\n")
    line = section.partition("\n")[0].strip() if heading else ""
    return line if REPORTED.fullmatch(line) and line.split(", ")[0] in PROVIDERS else "unknown"


def load_draft(data):
    try:
        draft = tomllib.loads(data.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        fail("The draft must use UTF-8 TOML.")
    if draft.keys() - {"title", "category", "providers", "installed_revision", "installed_version", "reported_by", *FIELDS}:
        fail("The draft contains an unknown field.")
    draft["title"] = public_text(draft.get("title"), "title", 120)
    if any(char in draft["title"] for char in "\n\t"):
        fail("The title must fit on one line.")
    for field in FIELDS:
        draft[field] = public_text(draft.get(field), field, 4000)
    if _lib.PROJECT_FILE.exists():
        named = draft["reported_by"].get("model") if isinstance(draft.get("reported_by"), dict) else ""
        content = "\n".join([*(draft[key] for key in ("title", *FIELDS)), named if isinstance(named, str) else ""])
        terms = _lib.load_project().get("product_terms")
        if not isinstance(terms, list) or not terms or not all(isinstance(term, str) and term.strip() for term in terms):
            fail("Check product_terms in tools/project.toml before reporting.")
        for term in terms:
            if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", content, re.I):
                fail("Remove project terms from the title and public text.")
    model = draft["reported_by"].get("model") if isinstance(draft.get("reported_by"), dict) else None
    if isinstance(model, str) and model.strip():
        public_text(model, "reported_by.model", 128)
    draft["reported_by"] = reported_by(draft.get("reported_by"))
    if draft["reported_by"] is None:
        fail("Fill [reported_by] with provider from " + ", ".join(PROVIDERS)
             + ", a model of 1 to 128 characters from a-z, A-Z, 0-9 and . _ : / @ + - that starts with a letter or a digit and an effort of 1 to 16 lowercase letters (unknown is allowed).")
    if draft.get("category") not in CATEGORIES:
        fail(f"Choose one category from {', '.join(CATEGORIES)}.")
    providers = draft.get("providers")
    if (
        not isinstance(providers, list) or len(providers) > len(PROVIDERS)
        or any(name not in PROVIDERS for name in providers) or len(set(providers)) != len(providers)
    ):
        fail(f"List distinct providers from {', '.join(PROVIDERS)} or use [].")
    draft["providers"] = [name for name in PROVIDERS if name in providers]
    revision = draft.get("installed_revision")
    release = draft.get("installed_version", "")
    if revision is None:
        if "installed_version" in draft:
            fail("An installed version needs its installed revision.")
        revision, release = installed()
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
        fail("Use the full installed template Git revision.")
    if release != "" and not version(release):
        fail("Use the installed template release version.")
    draft["installed_revision"], draft["installed_version"] = revision, release
    return draft


def body(draft):
    sections = {heading: draft[field] for field, heading in FIELDS.items()}
    sections["Providers"] = ", ".join(draft["providers"]) or "Provider-independent"
    sections["Category"] = draft["category"]
    sections["Reported by"] = draft["reported_by"]
    sections["Installed template revision"] = draft["installed_revision"]
    if draft["installed_version"]:
        sections["Installed template version"] = draft["installed_version"]
    return "\n".join(f"### {heading}\n\n{value}\n" for heading, value in sections.items())


def github(endpoint, payload=None):
    command = ["gh", "api", "--hostname", "github.com", f"{API}/{endpoint}"]
    data = None
    if payload is not None:
        command.extend(["--method", "POST", "--input", "-"])
        data = json.dumps(payload).encode("utf-8")
    try:
        status, output = shell(command, stdin=data, env={"GH_PROMPT_DISABLED": "1"}, timeout=30)
    except subprocess.TimeoutExpired:
        fail("GitHub timed out. Check earlier submissions on retry.")
    except OSError:
        fail("GitHub CLI is unavailable.")
    if status:
        error = output.lower()
        if endpoint == "releases/latest" and "http 404" in error:
            return {"tag_name": ""}
        if "http 401" in error or "auth login" in error or "authentication" in error:
            fail("GitHub CLI needs authentication for github.com.")
        if "rate limit" in error:
            fail("GitHub rate limit reached.")
        if payload and "labels" in payload and "label" in error and re.search(r"http (403|422)\b", error):
            return None
        if "http 403" in error or "denied" in error:
            fail("GitHub denied access to the template repository.")
        fail("GitHub request failed. Check connectivity and GitHub CLI access.")
    if len(output) > 16 * 1024 * 1024:
        fail("GitHub response exceeds the page limit.")
    try:
        result = json.loads(output)
    except (ValueError, RecursionError):
        fail("Invalid GitHub response.")
    if not isinstance(result, list if "per_page=" in endpoint else dict):
        fail("Unexpected GitHub response.")
    return result


def pages(endpoint):
    separator = "&" if "?" in endpoint else "?"
    for page in range(1, 101):
        items = github(f"{endpoint}{separator}per_page=100&page={page}")
        if len(items) > 100 or not all(isinstance(item, dict) for item in items):
            fail("Unexpected GitHub page.")
        yield from items
        if len(items) < 100:
            return
    fail("Incomplete GitHub search. Check the page limit.")


def issue_number(issue):
    number = issue.get("number")
    if (type(number) is not int or not 1 <= number <= 2**31 - 1 or "pull_request" in issue
            or issue.get("html_url") != f"{URL}/issues/{number}" or issue.get("state") not in ("open", "closed")
            or not isinstance(issue.get("title"), str) or "body" not in issue or (issue["body"] is not None and not isinstance(issue["body"], str))):
        fail("Unexpected GitHub issue or destination.")
    return number


def latest_release(draft):
    tag = github("releases/latest").get("tag_name")
    latest = version(tag)
    if latest:
        print(f"Latest release: {URL}/releases/tag/{tag}")
        current = version(draft["installed_version"])
        if current is None:
            print("The installed release version is unknown.")
        elif latest > current:
            print(f"Newer than the installed release {draft['installed_version']}.")
        elif latest < current:
            print(f"The installed release {draft['installed_version']} is newer.")
        else:
            print(f"The installed release {draft['installed_version']} is current.")
    elif tag == "":
        print("No release published.")
    else:
        fail("GitHub returned an unexpected release version.")


def search(draft, show):
    expected = body(draft).splitlines()
    duplicate = None
    for issue in pages("issues?state=all"):
        if "pull_request" in issue:
            continue
        number = issue_number(issue)
        if show:
            print(f"{issue['state']} {URL}/issues/{number}  {json.dumps(issue['title'])}")
        if issue["title"].casefold() == draft["title"].casefold() or (issue["body"] or "").splitlines() == expected:
            duplicate = issue
    return duplicate


def check_labels(issue, labels):
    applied = issue.get("labels", [])
    if not isinstance(applied, list) or not all(isinstance(label, dict) for label in applied):
        fail("Unexpected issue labels.")
    missing = [name for name in labels if not any(item.get("name") == name for item in applied)]
    if missing:
        print(f"Ask a maintainer to add these missing labels to #{issue['number']}: {', '.join(missing)}. Do not file again.")


def create(draft, labels):
    payload = {"title": draft["title"], "body": body(draft)}
    issue = search(draft, False)
    if issue is None:
        issue = github("issues", {**payload, "labels": labels})
        if issue is None:
            issue = search(draft, False) or github("issues", payload)
    number = issue_number(issue)
    if (issue["body"] or "").splitlines() != payload["body"].splitlines():
        fail(f"Check {URL}/issues/{number} before creating an issue. Use --reuse or --comment if it covers this finding.")
    check_labels(issue, labels)
    return number


def has_evidence(text, evidence):
    content = "\n" + text.replace("\r\n", "\n")
    _, heading, section = content.partition(f"\n### {FIELDS['evidence']}\n")
    if heading:
        text = section.partition(f"\n### {FIELDS['suggested_adjustment']}\n")[0]
    return text.split() == evidence


def existing(draft, options, number, labels):
    issue = github(f"issues/{number}")
    if issue_number(issue) != number:
        fail("GitHub returned another issue.")
    description = issue["body"] or ""
    if options.inspect:
        print(json.dumps({"title": issue["title"], "body": description, "state": issue["state"]}))
    elif description.splitlines() == body(draft).splitlines():
        check_labels(issue, labels)
    endpoint = f"issues/{number}/comments"
    evidence = draft["evidence"].split()
    known = has_evidence(description, evidence)
    for comment in pages(endpoint):
        if not isinstance(comment.get("body"), str) or comment.get("issue_url") != f"https://api.github.com/{API}/issues/{number}":
            fail("Unexpected GitHub comment.")
        if options.inspect:
            print(json.dumps(comment["body"]))
        if has_evidence(comment["body"], evidence):
            known = True
    if options.comment and not known:
        text = f"## {draft['title']}\n\n{body(draft)}"
        result = github(endpoint, {"body": text})
        if (not re.fullmatch(rf"{re.escape(URL)}/issues/{number}#issuecomment-[1-9][0-9]*", str(result.get("html_url")))
                or result.get("issue_url") != f"https://api.github.com/{API}/issues/{number}"
                or str(result.get("body")).splitlines() != text.splitlines()):
            fail("GitHub did not confirm the comment destination and text.")
        print(result["html_url"])
    return number


def run(args, folder=DRAFTS):
    parser = argparse.ArgumentParser(prog="python -m tools.setup_finding")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest", help="Run the offline selftest")
    commands.add_parser("pending", help="List temporary drafts")
    commands.add_parser("draft").add_argument("id")
    report = commands.add_parser("report", help="Check all issues and the latest release, or complete a shared report")
    report.add_argument("id")
    action = report.add_mutually_exclusive_group()
    action.add_argument("--create", action="store_true")
    for option in ("inspect", "reuse", "comment"):
        action.add_argument(f"--{option}", type=int)
    options = parser.parse_args(args)
    if options.command == "selftest":
        from tools.setup_finding_test import selftest

        return selftest(run)
    require_main()
    if folder.resolve() != folder:
        fail("Use a local draft folder without links.")
    if options.command == "pending":
        for draft in sorted(folder.glob("*.toml")):
            print(f"Pending: {draft.stem}")
        return
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?", options.id):
        fail("Use a short lowercase draft id.")
    path = folder / f"{options.id}.toml"
    if path.is_symlink():
        fail("Use a local draft without links.")
    if options.command == "draft":
        return scaffold(path)
    try:
        destination = next((value for value in (options.inspect, options.reuse, options.comment) if value is not None), None)
        if destination is not None and not 1 <= destination <= 2**31 - 1:
            fail("Use a positive GitHub issue number.")
        data = read_file(path, 64 * 1024)
        draft = load_draft(data)
        labels = [draft["category"], *draft["providers"]]
        latest_release(draft)
        if options.create:
            number = create(draft, labels)
        elif destination is not None:
            number = existing(draft, options, destination, labels)
            if options.inspect:
                return
        else:
            search(draft, True)
            return
    except Fail as error:
        fail(f"Pending {options.id}. {error}")
    print(f"finding #{number} {URL}/issues/{number}")
    try:
        if read_file(path, 64 * 1024) == data:
            path.unlink()
    except (OSError, Fail):
        print("Could not remove the temporary draft. Use the verified issue on retry.")


if __name__ == "__main__":
    main(run)
