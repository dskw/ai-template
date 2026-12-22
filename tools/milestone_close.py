import datetime
import os
import shutil

from tools import licenses, milestone_create, progress, reports, security, team, test, wiki_write
from tools._lib import (
    CHANGELOG,
    Fail,
    LOG_FOLDER,
    MILESTONES,
    Problems,
    active_plans,
    add_milestone_record,
    ask,
    asked,
    git_ok,
    require_main,
    branch,
    commit,
    current_version,
    dirty_files,
    manual_pass,
    fail,
    find_milestone,
    git,
    git_dir,
    load_project,
    main,
    main_root,
    milestone_branch,
    milestones,
    open_milestone,
    parse_check,
    plans,
    read,
    rel,
    stop_package,
    require_branch,
    run as shell,
    save_milestone,
    subjects,
    take_option,
    tool_git,
    today,
    tool,
    write,
)

MANUAL = ("milestone manual passed", "milestone manual failed")
TMP = MILESTONES / "tmp"


def done_plan(milestone, feature_id):
    for plan in plans():
        if plan["archived"] and plan["meta"]["milestone"] == milestone["id"] and feature_id in plan["meta"]["done"]:
            return plan
    return None


def milestone_problems(milestone):
    return [Problems(plan) for plan in plans() if plan["meta"]["milestone"] == milestone["id"]]


def check(args, answer):
    milestone = open_milestone()
    if not milestone:
        fail("no open milestone")
    require_branch()
    code = 0
    for row in milestone["features"]:
        if row["State"] != "done" or (args and row["ID"] not in args):
            continue
        check_type, name = parse_check(row["Acceptance"])
        note = ""
        if check_type == "MANUAL":
            record, changed = manual_pass(milestone_problems(milestone), name, answer)
            if answer is None:
                if record and not changed:
                    passed, note = True, f" (the pass at {record['ids'][-1]} holds, no product file changed since)"
                elif not os.isatty(0):
                    stale = f". The pass at {record['ids'][-1]} no longer holds, these files changed since: {' '.join(changed)}" if record else ""
                    print(f"{row['ID']} MANUAL {name}: ask the user, then run python -m tools.milestone_close check {row['ID']} --answer yes|no{stale}")
                    code = 1
                    continue
            if not note:
                passed = ask(f"Manual check {name} for {row['ID']}: did it pass?", answer)
            problems = Problems(done_plan(milestone, row["ID"]))
            problems.record(MANUAL[0] if passed else MANUAL[1], row["ID"], name, git("rev-parse", "--short=12", "HEAD"))
            problems.save()
            commit(f"Manual check recorded: {milestone['id']} {row['ID']}", [problems.path], verify=False)
        elif target := test.demand_target(check_type, name):
            own = milestone_problems(milestone)
            problems = Problems(done_plan(milestone, row["ID"]))
            passed, text = test.on_demand_check(own, problems, row["ID"], target, check_type)
            note = f"\n{text}"
            problems.save()
            commit(f"On demand check recorded: {milestone['id']} {row['ID']}", [problems.path], verify=False)
        else:
            passed = test.execute(check_type, name)[0] == 0
        print(f"{row['ID']} {row['Acceptance']}: {'pass' if passed else 'fail'}{note}")
        code = code if passed else 1
    return code


def reviewed(record_type="milestone reviewed", subject="Milestone reviewed"):
    """Records the milestone review, the review of the sum of the plans against the design, or the pass of the
    security review of the milestone."""
    milestone = open_milestone()
    if not milestone:
        fail("no open milestone")
    require_branch()
    add_milestone_record(milestone, record_type, git("rev-parse", "--short=12", "HEAD"))
    save_milestone(milestone)
    commit(f"{subject}: {milestone['id']}", [milestone["path"]], verify=False)
    print(f"{subject}: {milestone['id']}")


def security_inputs(milestone):
    """The binding, the source extensions, the records and the start commit of the milestone for its security scope."""
    code, start = shell(["git", "merge-base", load_project()["main_branch"], "HEAD"])
    if code != 0:
        fail("milestone security: the milestone branch shares no commit with the main branch")
    return security.project_binding(), security.extensions(), milestone["records"], start.strip()


def security_scope():
    """Prints the inputs of the security review of the open milestone, the recorded paths of the skipped plans first."""
    milestone = open_milestone()
    if not milestone:
        fail("no open milestone")
    require_branch()
    print(security.milestone_scope(*security_inputs(milestone)))
    print("\n".join(line + " --task security" if line.startswith("python ") else line for line in asked(None, "reviewer", "deep")))


def gate(milestone, migrate):
    errors = []
    if security.bound(security.project_binding()):
        errors += security.milestone_errors(*security_inputs(milestone))
    if not migrate and not any(record["type"] == "milestone reviewed" for record in milestone["records"]):
        errors.append("the milestone has no review, run the milestone review of milestone-close")
    pending = [p["id"] for p in plans() if p["meta"]["milestone"] == milestone["id"] and not p["archived"]]
    if pending:
        errors.append("plans are not archived: " + " ".join(pending))
    allowed = ("done", "dropped", "open", "in progress") if migrate else ("done", "dropped")
    for row in milestone["features"]:
        if row["State"] not in allowed:
            errors.append(f"{row['ID']} has state {row['State']}")
    if milestone["bugs"] and not migrate:
        errors.append("open bugs: " + " ".join(row["ID"] for row in milestone["bugs"]))
    errors += progress.check_errors()
    errors += licenses.errors()
    errors += security.audit_errors(security.project_binding())
    if errors:
        fail("milestone gate:\n" + "\n".join(errors))
    for row in milestone["features"]:
        if row["State"] != "done":
            continue
        check_type, name = parse_check(row["Acceptance"])
        if check_type == "MANUAL":
            record = Problems(done_plan(milestone, row["ID"])).last(MANUAL, row["ID"])
            if not record or record["type"] != MANUAL[0]:
                errors.append(f"{row['ID']}: the manual check {name} has no pass, run python -m tools.milestone_close check")
        elif target := test.demand_target(check_type, name):
            own = milestone_problems(milestone)
            passed, note = test.recorded_pass(own, target)
            if not passed:
                errors.append(f"{row['ID']}: {note}, run python -m tools.milestone_close check {row['ID']}")
        elif test.execute(check_type, name)[0] != 0:
            errors.append(f"{row['ID']}: the acceptance check '{row['Acceptance']}' fails")
    if errors:
        fail("milestone gate:\n" + "\n".join(errors))


def fixed_bugs(milestone):
    code, output = shell(["git", "log", "--format=%s%x00%b%x01", f"--grep=^Bug fixed: {milestone['id']} "])
    bugs = []
    for entry in output.split("\x01"):
        subject, _, body = entry.strip().partition("\x00")
        if subject.startswith(f"Bug fixed: {milestone['id']} ") and body.strip():
            bugs.append(body.strip().splitlines()[0])
    return bugs


def released(milestone_id, ref="HEAD"):
    code, output = shell(["git", "log", "--format=%s", ref])
    for subject in output.splitlines() if code == 0 else []:
        if subject.startswith("Version: "):
            return subject[len("Version: ") :]
        if subject.startswith("Plan closed: ") or subject == f"Milestone created: {milestone_id}":
            return None
    return None


def release(milestone):
    version = released(milestone["id"])
    if version:
        return version
    # a refactor changes no behavior, so it gives no changelog line and no version
    done = [row for row in milestone["features"] if row["State"] == "done" and row["Type"] != "refactor"]
    bugs = fixed_bugs(milestone)
    if not done and not bugs:
        return None
    numbers, previous = current_version()
    numbers = [numbers[0], numbers[1] + 1, 0] if done else [numbers[0], numbers[1], numbers[2] + 1]
    version = ".".join(str(number) for number in numbers)
    lines = [f"- New feature: {row['Feature']}" for row in done if row["Type"] == "new"]
    lines += [f"- Update: {row['Feature']}" for row in done if row["Type"] != "new"]
    lines += [f"- Bugfix: {text}" for text in bugs]
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"# v{version} - {stamp}\n" + "\n".join(lines) + "\n"
    write(CHANGELOG, entry + ("\n" + previous.strip("\n") + "\n" if previous.strip() else ""))
    try:
        commit(f"Version: {version}", [CHANGELOG])
    except Fail:
        git("restore", "--source=HEAD", "--staged", "--worktree", "--", rel(CHANGELOG))
        raise
    print(f"Version: {version}")
    return version


def clear_tmp():
    stop_package(TMP)
    shutil.rmtree(TMP, ignore_errors=True)
    # a hook of the session can write a new log at once; only the package blocks the close
    if TMP.exists() and any(path.name != LOG_FOLDER for path in TMP.iterdir()):
        fail(f"{rel(TMP)} is in use: close the manual check package, then run the close again")


def archive(milestone):
    milestone["meta"]["status"] = "closed"
    milestone["meta"]["closed"] = today()
    files = reports.milestone_files(milestone)
    other = set(dirty_files()) - {rel(path) for path in files}
    if other:
        fail("commit other changes before the milestone close: " + ", ".join(sorted(other)))
    source = milestone["path"]
    target = MILESTONES / "archive" / source.name
    before = read(source)
    reports.publish(files)
    clear_tmp()
    release(milestone)
    save_milestone(milestone)
    os.rename(source, target)
    progress.regenerate()
    subject = f"Milestone closed: {milestone['id']}"
    state = [source, target, progress.PROGRESS]
    try:
        commit(subject, [*state, *files])
    except Fail as error:
        os.rename(target, source)
        write(source, before)
        progress.regenerate()
        git("reset", "-q", "--", *(rel(path) for path in state))
        fail(f"the close commit failed, and the milestone is open again:\n{error}")
    print(subject)


def closed_branch():
    current = branch()
    if current.startswith("milestone/") and subjects()[0][1].startswith("Milestone closed: "):
        return current
    return None


def squash_marker():
    return git_dir() / "MILESTONE_SQUASH"


def summary(name):
    milestone = next(m for m in milestones() if m["archived"] and milestone_branch(m) == name)
    version = released(milestone["id"], name)
    title = f"Milestone closed: {milestone['id']}" + (f" {version}" if version else "")
    lines = [title, "", milestone_create.section(milestone["text"], "Goal") or ""]
    for state, label in (("done", "Done"), ("dropped", "Dropped"), ("migrated", "Migrated")):
        rows = [row["Feature"] for row in milestone["features"] if row["State"] == state]
        if rows:
            lines += ["", f"{label}:"] + [f"- {text}" for text in rows]
    return "\n".join(lines)


def merge():
    conflicts_file = git_dir() / "MILESTONE_CONFLICTS"
    marker = squash_marker()
    main_branch = load_project()["main_branch"]
    if not marker.exists():
        name = closed_branch()
        if not name:
            return
        git("checkout", main_branch)
        write(marker, name + "\n")
        code, output = shell(["git", "merge", "--squash", name])
        conflicts = git("diff", "--name-only", "--diff-filter=U").splitlines()
        if conflicts:
            write(conflicts_file, "\n".join(conflicts) + "\n")
            fail(
                "merge conflict in:\n" + "\n".join(conflicts) + "\nResolve the files and run git add."
                " Then run the same command again"
            )
        if code != 0:
            fail(f"git merge failed:\n{output}")
    name = read(marker).strip()
    if git("diff", "--name-only", "--diff-filter=U"):
        fail("the merge has files with a conflict, resolve them and run git add")
    message = summary(name)
    if conflicts_file.exists():
        errors = security.audit_errors(security.project_binding())
        if errors:
            fail("\n".join(errors))
        for check in ("check", "test"):
            code, output = tool(check)
            if code != 0:
                fail(f"python -m tools.{check} fails after the conflict resolution:\n{output}")
        message += "\n\nConflicts resolved in:\n" + read(conflicts_file)
        conflicts_file.unlink()
    tool_git("commit", "-m", message)
    # the tag keeps the commits of the milestone branch that the archived plans name
    tag = "milestone/" + name.split("/", 1)[1].split("-", 1)[0]
    if not git_ok("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}"):
        git("tag", tag, name)
    git("branch", "-D", name)
    marker.unlink()
    # the last check of the close ran, so its logs go
    shutil.rmtree(TMP / LOG_FOLDER, ignore_errors=True)
    print(f"merged {name} into {main_branch} as one commit")


def close():
    if squash_marker().exists():
        return merge()
    milestone = open_milestone()
    if milestone:
        require_branch(milestone_branch(milestone))
        wiki_write.require_closed()
        works = [name for name, *_ in team.opened(main_root())]
        if works:
            fail(f"close or drop each team work first: {', '.join(works)}. The close of the milestone squashes its branch")
        gate(milestone, False)
        archive(milestone)
    elif not closed_branch():
        require_branch()
        print("no open milestone")
    merge()


def migrate(new_id):
    old = None if squash_marker().exists() else open_milestone()
    new = find_milestone(new_id)
    if old and old["id"] != new_id:
        require_branch(milestone_branch(old))
        wiki_write.require_closed()
        if active_plans():
            fail(f"plan {active_plans()[0]['id']} is active, close it first")
        if new["meta"]["status"] != "draft":
            fail(f"{new['rel']} must have status draft")
        if not git_ok("cat-file", "-e", f"HEAD:{new['rel']}") or git("status", "--porcelain", "--", new["rel"]):
            fail(f"the draft has changes without a commit, run python -m tools.milestone_create commit {new_id}")
        moving = [row for row in old["features"] if row["State"] in ("open", "in progress")]
        errors = milestone_create.validate(new, milestones())
        for number, row in enumerate(moving):
            if number >= len(new["features"]) or new["features"][number]["Feature"] != row["Feature"]:
                errors.append(f"{new['rel']}: feature row {number + 1} must be the migrated feature '{row['Feature']}'")
        for number, row in enumerate(old["bugs"]):
            if number >= len(new["bugs"]) or new["bugs"][number]["Bug"] != row["Bug"]:
                errors.append(f"{new['rel']}: bug row {number + 1} must be the migrated bug '{row['Bug']}'")
        if errors:
            fail("\n".join(errors))
        gate(old, True)
        for number, row in enumerate(moving, 1):
            row["State"], row["Plans"] = "migrated", f"{new_id}-F{number:02d}"
        old["bugs"] = []
        archive(old)
    merge()
    if find_milestone(new_id)["meta"]["status"] == "draft":
        milestone_create.open_draft(new_id)


def run(args):
    answer = take_option(args, "--answer")
    require_main()
    if not args:
        return close()
    if args[0] == "check":
        return check(args[1:], answer)
    if args == ["reviewed"]:
        return reviewed()
    if args == ["security"]:
        return security_scope()
    if args == ["security-reviewed"]:
        return reviewed(security.REVIEWED, "Milestone security reviewed")
    if args[0] == "migrate" and len(args) == 2:
        return migrate(args[1])
    fail("usage: python -m tools.milestone_close [reviewed | security | security-reviewed | check [<feature> --answer yes|no] | migrate <new milestone id>]")


if __name__ == "__main__":
    main(run)
