import re
from copy import copy
from dataclasses import dataclass

from tools._lib import MODEL_TIERS, RUN_SUBJECT, SUITE_TESTS, Fail, clean_tree, commit, dirty_files, fail, git, head, read, subjects, unclean, write

REVIEW_MODES = ("step", "plan")

BOUNDARIES = ("fix added", "plan stopped", "review passed")
TEXT_FILE = re.compile(r"(?:[\w-][\w.-]*/)*[\w-][\w.-]*\.(?:md|json|gd|tscn|cs|js|ts)", re.ASCII)
DEFER_REASON = "isolated plain text replacements in".split()
MODE_REASON = "review_mode plan".split()


def binding_errors(project):
    """The errors of the bindings `review_mode` and `max_review_rounds`."""
    found = []
    if project.get("review_mode", "step") not in REVIEW_MODES:
        found.append("tools/project.toml: review_mode must be 'step' or 'plan'")
    rounds = project.get("max_review_rounds", 3)
    if not isinstance(rounds, int) or isinstance(rounds, bool) or rounds < 1:
        found.append("tools/project.toml: max_review_rounds must be a count of at least 1")
    return found


def text_files(project):
    files = project.get("defer_text_reviews", [])
    if isinstance(files, list) and all(isinstance(path, str) and TEXT_FILE.fullmatch(path) for path in files):
        return files
    return None


def text_change(path, patch):
    lines = patch.splitlines()
    if len(lines) < 7 or not lines[1].endswith(" 100644") or not lines[4].startswith("@@ "):
        return False
    prose = r"[A-Za-z][A-Za-z ,.'!?-]{0,159}"
    if path.endswith(".md"):
        pattern = rf"(#{{1,4}} |- |){prose}"
    elif path.endswith(".json"):
        pattern = rf'([ \t]*"[\w.-]+": *)"{prose}"(,?)'
    else:
        receiver = "" if path.endswith(".tscn") else r"(?:[a-zA-Z_]\w*\.)+"
        pattern = rf'([ \t]*{receiver}(?:text|Text|tooltip_text|placeholder_text|textContent|innerText) *= *)"{prose}"(;?)'
    old, new = [], []
    for line in lines[4:]:
        if line.startswith("@@ ") and old == new:
            continue
        if line[:1] not in ("+", "-") or not (match := re.fullmatch(pattern, line[1:], re.ASCII)):
            return False
        (old if line.startswith("-") else new).append(match.groups())
    return 0 < len(old) <= 8 and old == new


def deferral(problems, target):
    last = problems.last(("step started", "step reverted", "step unblocked", "step reviewed", "review deferred"), target)
    return last if last and last["type"] == "review deferred" else None


def deferred_lines(problems):
    return ["deferred to plan review: " + " ".join(record["ids"]) for record in problems.records
            if record["type"] == "review deferred" and record["ids"] and deferral(problems, record["ids"][0]) is record]


def defer(plan, problems, target, paths, path=None):
    """Records the deferral of a step review: a text file for an isolated text change, else `review_mode = "plan"`."""
    problems.record("review deferred", target, head(), *(DEFER_REASON + [path] if path else MODE_REASON))
    save(problems, f"Review deferred: {plan['id']} {target}", paths, verify=True)
    print(deferred_lines(problems)[-1])


def rounds(problems, target):
    if target == "plan":
        return problems.count_since("plan reviewed", BOUNDARIES)
    count, blocked = 0, False
    for record in problems.records:
        if record["ids"][:1] != [target]:
            continue
        if record["type"] in ("step started", "step reverted") or (record["type"] == "step unblocked" and blocked):
            count, blocked = 0, False
        elif record["type"] == "step blocked":
            blocked = True
        elif record["type"] == "step reviewed":
            count += 1
    return count


def subject(plan, target):
    return f"Plan reviewed: {plan['id']}" if target == "plan" else f"Step reviewed: {plan['id']} {target}"


def save(problems, title, paths=None, verify=False):
    before = read(problems.path)
    problems.save()
    try:
        commit(title, paths or [problems.path], verify=verify)
    except Fail:
        write(problems.path, before)
        git("add", "--", problems.rel)
        raise


def begin(plan, problems, target, number, scope, restart, paths=None, tier=None):
    scopes = ["review", "security"] if scope and scope.startswith("security review: yes") else ["review"]
    fields = [str(len(problems.rows)), *scopes, *([f"tier={tier}"] if tier else [])]
    if restart:
        problems.record("review restarted", target, str(number), *fields)
    elif target == "plan":
        problems.record("plan reviewed", *fields)
    else:
        problems.record("step reviewed", target, *fields)
    save(problems, subject(plan, target), paths, verify=target != "plan")
    print(f"review revision: {head()}")
    print("required verdicts: " + " ".join(scopes))


@dataclass
class Round:
    target: str
    number: int
    revision: str
    scopes: list
    verdicts: dict
    unclaimed: list
    tier: str = None

    def missing(self):
        return [scope for scope in self.scopes if scope not in self.verdicts]

    def error(self):
        if not self.scopes:
            return f"restart {self.target} review round {self.number} to record its scope"
        if missing := self.missing():
            return f"missing review verdict for {self.target} round {self.number} at {self.revision}: {' '.join(missing)}"
        if self.unclaimed:
            return "review verdicts do not cover problems " + " ".join(self.unclaimed)
        return None

    def stale(self, plan, problems):
        if not self.scopes or (self.missing() and dirty_files()):
            return True
        excluded = [problems.rel, f"{plan['rel']}/evidence/N*", f"{plan['rel']}/evidence/{SUITE_TESTS}"]
        fixes = []
        if not self.missing():
            excluded.append(f"{plan['rel']}/evidence/*-test.txt")
            fixes = [row["Answer"].split()[1] for row in problems.rows if row["Step"] == self.target and re.fullmatch(r"fixed [0-9a-f]{7,64}", row["Answer"])]
        paths = [":(exclude)" + name for name in excluded]
        changes = git("log", "--first-parent", "--format=%H%x09%s", f"{self.revision}..HEAD", "--", *paths).splitlines()
        metadata = {f"Plan {action}: {plan['id']}" for action in ("blocked", "unblocked")}
        for change in changes:
            revision, _, title = change.partition("\t")
            if revision.startswith(tuple(fixes)):
                continue
            if (title in metadata or title.startswith(f"Step changed: {plan['id']} ")) and not self.missing():
                files = git("diff", "--name-only", revision + "^", revision).splitlines()
                if set(files) <= {problems.rel, f"{plan['rel']}/plan.md"} and title != f"Step changed: {plan['id']} {self.target}":
                    continue
            return True
        return False


def current(plan, problems, target, history=None):
    number = rounds(problems, target)
    if not number:
        fail(f"{target} has no review round")
    marker = "plan reviewed" if target == "plan" else "step reviewed"
    first = [] if target == "plan" else [target]
    for index in reversed(range(len(problems.records))):
        record = problems.records[index]
        ids = record["ids"]
        if record["type"] == marker and ids[:len(first)] == first:
            fields = ids[len(first):]
            break
        if record["type"] == "review restarted" and ids[:2] == [target, str(number)]:
            fields = ids[2:]
            break
    title = subject(plan, target)
    history = subjects() if history is None else history
    revision = next((rev for rev, name in history if name == title), "")
    if not revision:
        fail(f"missing review commit for {target} round {number}")
    if not fields:
        return Round(target, number, revision, [], {}, [])
    tier = None
    if len(fields) > 1 and fields[-1].startswith("tier="):
        tier = fields.pop().removeprefix("tier=")
        if tier not in MODEL_TIERS:
            fail(f"invalid review start for {target} round {number}")
    if not fields[0].isdigit() or int(fields[0]) > len(problems.rows) or fields[1:] not in (["review"], ["review", "security"]):
        fail(f"invalid review start for {target} round {number}")
    rows = problems.rows[int(fields[0]):]
    if any(row["Step"] != target or row["Round"] != str(number) for row in rows):
        fail(f"problem outside {target} round {number}")
    pending = [row["ID"] for row in rows]
    verdicts = {}
    for record in problems.records[index + 1:]:
        ids = record["ids"]
        if record["type"] != "review completed" or ids[:1] != [target]:
            continue
        if len(ids) < 5 or ids[1:3] != [str(number), revision] or ids[3] not in fields[1:] or ids[3] in verdicts:
            fail(f"invalid review verdict for {target} round {number}")
        scope, count, posted = ids[3], ids[4], ids[5:]
        if count != str(len(posted)) or pending[:len(posted)] != posted:
            fail(f"invalid review problem count for {scope}")
        verdicts[scope] = count
        del pending[:len(posted)]
    return Round(target, number, revision, fields[1:], verdicts, pending, tier)


def recorded_tier(problems, target):
    """The tier of the last review start record of a target, or None."""
    for record in reversed(problems.records):
        ids = record["ids"]
        if (record["type"] == "plan reviewed" and target == "plan") or (record["type"] in ("step reviewed", "review restarted") and ids[:1] == [target]):
            tier = ids[-1].removeprefix("tier=") if ids and ids[-1].startswith("tier=") else None
            return tier if tier in MODEL_TIERS else None
    return None


def restart_tier(problems, target, tier):
    """The tier of a restarted round: never below the tier of the round that it replaces. The restart measures only the
    change that made the round stale."""
    stale = recorded_tier(problems, target)
    return max(tier, stale, key=MODEL_TIERS.index) if stale else tier


def routed_tier(active):
    """The tier of a review round for the routing: the tier of its start record. A record without it gives deep in round 1
    and standard in a later round."""
    return active.tier or ("deep" if active.number == 1 else "standard")


def security_reviewed(problems):
    """Whether a round of the last plan review holds the security scope. A plan review reaches back to the record of
    `BOUNDARIES` before its first round, and a recorded pass covers each scope of each round."""
    started = False
    for record in reversed(problems.records):
        if record["type"] in BOUNDARIES:
            if started:
                break
        elif record["type"] == "plan reviewed" or (record["type"] == "review restarted" and record["ids"][:1] == ["plan"]):
            if "security" in record["ids"]:
                return True
            started = True
    return False


def passed(plan, problems, history):
    record = problems.last(("review passed",))
    if not record or len(record["ids"]) != 2:
        return False
    before = copy(problems)
    before.records = problems.records[:len(problems.records) - 1]
    if problems.records[-1] is not record or not rounds(before, "plan"):
        return False
    active = current(plan, before, "plan", history)
    return not active.error() and active.revision == record["ids"][1]


def prepare(plan, problems, target):
    if not clean_tree():
        fail(unclean())
    count = rounds(problems, target)
    if count:
        active = current(plan, problems, target)
        if active.stale(plan, problems):
            return count - 1, True
        if error := active.error():
            fail(error + ". Resume with python -m tools.progress status")
    return count, False


def changed_files(revision):
    return set(git("diff", "--name-only", "--no-renames", revision + "^", revision).splitlines())


def below_records(plan, problems):
    revision, own = "HEAD", {problems.rel, f"{plan['rel']}/evidence/{SUITE_TESTS}"}
    while git("log", "-1", "--format=%s", revision) == RUN_SUBJECT + plan["id"] and changed_files(revision) <= own:
        revision += "^"
    return revision


def gate(plan, problems, target):
    if not rounds(problems, target):
        if target != "plan" and (record := deferral(problems, target)):
            ids, last = record["ids"], below_records(plan, problems)
            by_text = ids[2:-1] == DEFER_REASON and TEXT_FILE.fullmatch(ids[-1])
            if ((by_text or ids[2:] == MODE_REASON)
                    and not dirty_files() and git("log", "-1", "--format=%P %s", last) == f"{ids[1]} Review deferred: {plan['id']} {target}"
                    and {problems.rel} <= changed_files(last) <= {problems.rel, f"{plan['rel']}/evidence/{target}-test.txt"}):
                return []
            return [f"{target} changed after deferral, run a full step review"]
        return [f"{target} has no review"]
    active = current(plan, problems, target)
    if error := active.error():
        return [error]
    if not clean_tree() or active.stale(plan, problems):
        return [f"{target} changed after review, restart the review of this revision"]
    return []


def submission(plan, problems, target, number):
    active = current(plan, problems, target)
    if str(active.number) != number or not active.missing() or active.stale(plan, problems):
        fail("no pending verdict for this revision and round. Check python -m tools.progress status")
    return active


def complete(plan, problems, target, number, revision, scope, count):
    active = current(plan, problems, target)
    if number != str(active.number) or revision != active.revision or scope not in active.scopes:
        fail("wrong round, review revision or scope. Check python -m tools.progress status")
    if dirty_files() or active.stale(plan, problems):
        fail("the review revision changed. Check python -m tools.progress status")
    if scope in active.verdicts:
        if active.verdicts[scope] != count:
            fail(f"a different {scope} verdict already exists")
    else:
        if count != str(len(active.unclaimed)):
            fail(f"expected {len(active.unclaimed)} problems for {scope}. Check imported rows before recording the verdict")
        problems.record("review completed", target, number, revision, scope, count, *active.unclaimed)
        save(problems, f"Review completed: {plan['id']} {target} {number} {scope}")
    print(f"{target} round {number} {scope} completed: {count} problems")
