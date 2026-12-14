import argparse
import hashlib
import json
import re
import subprocess
import tomllib
from pathlib import Path

from tools._lib import ROOT, Fail, fail, main, run as shell, write
from tools.setup_archive import LOCK, REPOSITORY, lock, version as archive_version

REMOTE = f"github.com/{REPOSITORY}"
URL = f"https://{REMOTE}"
CATEGORIES = ("skills", "agents", "hooks", "tools", "conventions", "bootstrap")
PROVIDERS = ("codex", "claude", "kilo", "antigravity", "pi")
FIELDS = {
    "finding": "Finding",
    "evidence": "Evidence",
    "suggested_adjustment": "Suggested adjustment",
    "removes": "Removes",
    "verification": "Verification",
}
REVISION = re.compile(r"[0-9a-f]{40}")
PRIVATE = re.compile(
    r"\b(?:gh[pousr]_|github_pat_|sk-)[A-Z0-9_-]{12,}\b|\bAKIA[A-Z0-9]{16}\b"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b(?:api[_ -]?key|password|token|secret)\s*[:=]\s*['\"]?[^\s'\"`]{8,}"
    r"|(?<![\w/])(?:[A-Z]:[\\/]|\\\\[^\\\s]+\\|/(?:Users|home|root|tmp|private|mnt|var)/)"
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
    if path.exists() or path.is_symlink():
        fail("The draft already exists.")
    revision, release = installed(optional=True)
    lines = [f'{field} = ""' for field in ("title", *FIELDS)]
    lines.extend(["providers = []", 'category = ""'])
    if revision:
        lines.append(f'installed_revision = "{revision}"')
    if release:
        lines.append(f'installed_version = "{release}"')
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


def load_draft(path):
    try:
        draft = tomllib.loads(read_file(path, 64 * 1024).decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        fail("The draft must use UTF-8 TOML.")
    if draft.keys() - {"title", "category", "providers", "installed_revision", "installed_version", *FIELDS}:
        fail("The draft contains an unknown field.")
    draft["title"] = public_text(draft.get("title"), "title", 120)
    if any(char in draft["title"] for char in "\n\t"):
        fail("The title must fit on one line.")
    for field in FIELDS:
        draft[field] = public_text(draft.get(field), field, 4000)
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
    sections["Installed template revision"] = draft["installed_revision"]
    if draft["installed_version"]:
        sections["Installed template version"] = draft["installed_version"]
    return "\n".join(f"### {heading}\n\n{value}\n" for heading, value in sections.items())


def approval(action, payload):
    data = json.dumps([action, REMOTE, *payload], ensure_ascii=True).encode("ascii")
    return hashlib.sha256(data).hexdigest()


def gh(*args, body_text=None):
    command = ["gh", *args]
    env = {"GH_PROMPT_DISABLED": "1"}
    try:
        status, output = shell(command, stdin=body_text.encode("utf-8") if body_text else None, env=env, timeout=30)
    except subprocess.TimeoutExpired:
        if body_text:
            fail("GitHub did not confirm the submission. Check the issue list before retrying.")
        fail("GitHub lookup timed out. The draft stays local.")
    except OSError:
        fail("GitHub CLI is unavailable. The draft stays local.")
    if status:
        if args[:2] == ("release", "view") and output.strip().lower() in {"release not found", "no releases found"}:
            return ""
        if args[:2] in {("issue", "create"), ("issue", "comment")}:
            fail("GitHub did not confirm the submission. Check the issue list before retrying.")
        fail("GitHub lookup failed. Check connectivity and GitHub CLI authentication.")
    return output.strip()


def lookup(draft, approved):
    terms = " ".join(re.findall(r"[^\W_]+", draft["title"]))
    if not terms:
        fail("Use words in the title for duplicate lookup.")
    query = f"in:title {terms}"
    token = approval("lookup", [query])
    if approved is None:
        print(f"Public repository: {URL}\nIssue search: {query}\nApproval digest: {token}")
        return
    if approved != token:
        fail("The search approval does not match the preview.")
    issues = gh(
        "issue", "list", "--repo", REMOTE, "--state", "all", "--search", query,
        "--limit", "20", "--json", "number,state,title",
    )
    release = gh("release", "view", "--repo", REMOTE, "--json", "tagName")
    try:
        matches = json.loads(issues)
        if not isinstance(matches, list) or len(matches) > 20:
            raise ValueError
        for issue in matches:
            number, state, title = issue["number"], issue["state"], issue["title"]
            if type(number) is not int or number < 1 or state not in ("OPEN", "CLOSED") or not isinstance(title, str):
                raise ValueError
            print(f"{state.lower()} {URL}/issues/{number}  {json.dumps(title, ensure_ascii=True)}")
        if not matches:
            print("No matching issues.")
        tag = json.loads(release)["tagName"] if release else ""
    except (KeyError, TypeError, ValueError):
        fail("GitHub returned an unexpected lookup result.")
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
    elif not tag:
        print("No release published.")
    else:
        fail("GitHub returned an unexpected release version.")


def publication(draft, issue, approved=None):
    title = draft["title"]
    text = body(draft)
    if issue is not None:
        text = f"## {title}\n\n{text}"
    token = approval("submit", [issue, title, text])
    if approved is None:
        if issue is None:
            print(f"New public issue in {URL}\nTitle: {title}")
        else:
            print(f"Public comment on {URL}/issues/{issue}")
        print(f"\n{text}\nApproval digest: {token}")
        return
    if approved != token:
        fail("The submission approval does not match the preview.")
    if issue is None:
        result = gh("issue", "create", "--repo", REMOTE, "--title", title, "--body-file", "-", body_text=text)
    else:
        result = gh("issue", "comment", str(issue), "--repo", REMOTE, "--body-file", "-", body_text=text)
    destination = rf"{issue}#issuecomment-[1-9][0-9]*" if issue else r"[1-9][0-9]*"
    if not re.fullmatch(rf"{re.escape(URL)}/issues/{destination}", result):
        fail("GitHub returned an unexpected submission result. Check the issue before retrying.")
    print(result)


def issue_number(value):
    if not value.isascii() or not value.isdecimal() or len(value) > 10 or not 1 <= int(value) <= 2**31 - 1:
        raise argparse.ArgumentTypeError("Use a positive GitHub issue number.")
    return int(value)


def run(args):
    parser = argparse.ArgumentParser(prog="python -m tools.setup_finding")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest", help="Run the offline selftest")
    for command in ("draft", "lookup", "preview", "submit"):
        sub = commands.add_parser(command)
        sub.add_argument("path", type=Path)
        if command in ("lookup", "submit"):
            sub.add_argument("--approve", required=command == "submit")
        if command in ("preview", "submit"):
            sub.add_argument("--issue", type=issue_number)
    options = parser.parse_args(args)
    if options.command == "selftest":
        from tools.setup_finding_test import selftest

        selftest(run)
    elif options.command == "draft":
        scaffold(options.path)
    else:
        draft = load_draft(options.path)
        if options.command == "lookup":
            lookup(draft, options.approve)
        else:
            publication(draft, options.issue, getattr(options, "approve", None))


if __name__ == "__main__":
    main(run)
