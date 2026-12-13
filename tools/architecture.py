"""Keeps the architecture file: adds or changes a layer row, adds a structural dependency with the next id, changes the
cells of one and removes a row after a refactor. Each dependency names two systems of the section Layers."""

import re

from tools._lib import (
    DEPENDENCY_HEADER,
    DOCS,
    OLD_DEPENDENCY_HEADER,
    Fail,
    active_plans,
    commit,
    fail,
    main,
    merged,
    read,
    read_table,
    require_branch,
    require_main,
    split_row,
    table_lines,
    table_span,
    today,
    words,
    write,
    write_table,
)

FILE = DOCS / "ARCHITECTURE.md"
NAME = "docs/ARCHITECTURE.md"
MAX_ROWS = 9
OLD_LAYER_HEADER = ["Name", "Type", "Modules", "Uses"]
LAYER_HEADER = [*OLD_LAYER_HEADER, "Owns"]
PENDING = "pending approval"
OWN_WORDS = 12
LAYER_TYPES = ("layer", "group")
SYSTEM = r"[a-z][a-z0-9_]*"
RECORD = re.compile(rf"^- (added|changed|removed) (DEP-\d{{2}}|layer {SYSTEM}) (.+) (\d{{4}}-\d{{2}}-\d{{2}})$")
LAYERS_SECTION = """## Layers
| Name | Type | Modules | Uses | Owns |
|---|---|---|---|---|

"""
TEMPLATE = f"""# Architecture

The layers and the structural dependencies of the project. A step names each dependency whose trigger it meets.

{LAYERS_SECTION}## Dependencies
| ID | Systems | Trigger | Action | Validation |
|---|---|---|---|---|

## Records
"""
USAGE = (
    'usage: python -m tools.architecture add "<systems>" "<trigger>" "<action>" "<validation>" "<source>"'
    ' | change <id> "<systems>" "<trigger>" "<action>" "<validation>" "<source>"'
    ' | layer <name> <layer|group> "<modules>" "<uses>" "<owns>" "<source>" | remove <id or name> "<reason>" | check | selftest'
)


def uses(row):
    return {item.strip() for item in row["Uses"].split(",")} if row["Uses"] != "none" else set()


def diagram(layers):
    if not layers:
        return []
    lines = ["", "```mermaid", "flowchart LR"]
    for row in sorted(layers, key=lambda row: row["Name"]):
        name = row["Name"]
        label = f'["{name}"]' if row["Type"] == "layer" else f'("{name}")'
        targets = " & ".join(f"n_{target}" for target in sorted(uses(row)))
        lines.append(f"    n_{name}{label}" + (f" --> {targets}" if targets else ""))
    return lines + ["```"]


def parse(text):
    """The layer rows, the dependency rows and the record lines of the text. A text without the section Layers gets it
    before the section Dependencies."""
    if "## Layers" not in text.split("\n"):
        text = text.replace("## Dependencies\n", LAYERS_SECTION + "## Dependencies\n", 1)
    lines = text.split("\n")
    if "## Records" not in lines:
        fail(f"{NAME}: section '## Records' is missing")
    records = [line for line in lines[lines.index("## Records") + 1 :] if line.strip()]
    layers = read_table(text, "Layers", LAYER_HEADER, NAME, OLD_LAYER_HEADER)
    first, last = table_span(lines, "Layers", NAME)
    legacy = split_row(lines[first]) == OLD_LAYER_HEADER
    if legacy:
        for row in layers:
            row["Owns"] = PENDING
    expected = [] if legacy else diagram(layers)
    if lines[last:last + len(expected)] != expected or lines.count("```mermaid") != expected.count("```mermaid"):
        fail(f"{NAME}:{last + 1}: the Mermaid diagram must match the Layers table")
    dependencies = read_table(text, "Dependencies", DEPENDENCY_HEADER, NAME, OLD_DEPENDENCY_HEADER)
    return text, layers, dependencies, records


def text_errors(text):
    """The errors of the text: a record line out of form, a layer row out of form, a `Uses` name that is no layer, and a
    dependency that does not name two systems of the section Layers."""
    try:
        _, layers, dependencies, records = parse(text)
    except Fail as error:
        return [str(error)]
    found = [f"{NAME}: not a record line of the form - <added|changed|removed> <id or layer name> <source or reason> <date>: {line}" for line in records if not RECORD.match(line)]
    names = [row["Name"] for row in layers]
    levels = {row["Name"] for row in layers if row["Type"] == "layer"}
    for row in layers:
        if not re.fullmatch(SYSTEM, row["Name"]) or names.count(row["Name"]) > 1:
            found.append(f"{NAME}: the layer name {row['Name']} must be one unique lower case word")
        if row["Type"] not in LAYER_TYPES:
            found.append(f"{NAME}: the type of {row['Name']} must be layer or group")
        if not uses(row) <= levels:
            found.append(f"{NAME}: the Uses cell of {row['Name']} must be none or names of layer rows")
        try:
            owns(row["Owns"], row["Name"], allow_pending=True)
        except Fail as error:
            found.append(f"{NAME}: {error}")
    if len(dependencies) > MAX_ROWS:
        found.append(f"{NAME}: the file holds more than {MAX_ROWS} dependencies")
    for row in dependencies:
        systems = [item.strip() for item in row["Systems"].split(",")]
        if len(systems) != 2 or len(set(systems)) != 2 or any(item not in names for item in systems):
            found.append(f"{row['ID']}: the Systems cell must name two systems of the section Layers")
    return found


def load():
    return parse(read(FILE) if FILE.exists() else TEMPLATE)


def saved_text(text, layers, dependencies, record):
    """The text with the tables and one more record line. It fails when the result breaks a rule of the file."""
    lines = text.split("\n")
    first, last = table_span(lines, "Layers", NAME)
    end = lines.index("```", last + 2) + 1 if lines[last:last + 2] == ["", "```mermaid"] else last
    lines[first:end] = table_lines(LAYER_HEADER, layers) + diagram(layers)
    text = "\n".join(lines)
    text = write_table(text, "Dependencies", DEPENDENCY_HEADER, dependencies, NAME)
    text = text.rstrip("\n") + "\n" + record + "\n"
    errors = text_errors(text)
    if errors:
        fail("\n".join(errors))
    return text


def cell(text, name, limit):
    if not 1 <= words(text) <= limit:
        fail(f"the {name} must have 1 to {limit} words")
    if "|" in text or "\n" in text or "\r" in text:
        fail(f"the {name} must be one line without '|'")
    return text.strip()


def owns(value, name, allow_pending=False):
    label = f"Owns cell of {name}"
    value = cell(value, label, OWN_WORDS)
    if value == PENDING and allow_pending:
        return value
    if value.lower() in ("none", PENDING) or not re.search("[a-zA-Z]", value):
        fail(f"the {label} must name a responsibility")
    return value


def cells(systems, trigger, action, validation):
    return {
        "Systems": cell(systems, "systems", 4),
        "Trigger": cell(trigger, "trigger", 25),
        "Action": cell(action, "action", 25),
        "Validation": cell(validation, "validation", 25),
    }


def next_id(dependencies, records):
    # an id is never used again, so the records of removed rows count too
    used = [int(row["ID"][4:]) for row in dependencies]
    used += [int(RECORD.match(line).group(2)[4:]) for line in records if RECORD.match(line) and RECORD.match(line).group(2).startswith("DEP-")]
    return f"DEP-{max(used, default=0) + 1:02d}"


def with_layer(text, name, layer_type, modules, uses, responsibility, source, day):
    """The text with the layer row of `name` added or changed in place, and the verb of its record line."""
    text, layers, dependencies, _ = parse(text)
    row = {"Name": name, "Type": layer_type, "Modules": cell(modules, "modules", 25),
           "Uses": cell(uses, "uses", 12), "Owns": owns(responsibility, name)}
    found = [item for item in layers if item["Name"] == name]
    verb = "changed" if found else "added"
    if found:
        found[0].update(row)
    else:
        layers.append(row)
    return saved_text(text, layers, dependencies, f"- {verb} layer {name} {cell(source, 'source', 12)} {day}"), verb


def without(text, target, reason, day):
    """The text without the dependency or the layer row `target`. A layer row that another row names stays."""
    text, layers, dependencies, _ = parse(text)
    kept = [row for row in dependencies if row["ID"] != target]
    kept_layers = [row for row in layers if row["Name"] != target]
    if len(kept) == len(dependencies) and len(kept_layers) == len(layers):
        fail(f"{target} is not in {NAME}")
    named = [row["ID"] for row in dependencies if target in [item.strip() for item in row["Systems"].split(",")]]
    named += [row["Name"] for row in kept_layers if target in uses(row)]
    if len(kept_layers) != len(layers) and named:
        fail(f"{' '.join(named)} name {target}. Change them first")
    label = target if target.startswith("DEP-") else f"layer {target}"
    return saved_text(text, kept_layers, kept, f"- removed {label} {reason} {day}")


def add(systems, trigger, action, validation, source):
    text, layers, dependencies, records = load()
    if len(dependencies) >= MAX_ROWS:
        fail(f"the file holds the maximum of {MAX_ROWS} dependencies. Remove one after a refactor first")
    row = {"ID": next_id(dependencies, records), **cells(systems, trigger, action, validation)}
    source = cell(source, "source", 12)
    write(FILE, saved_text(text, layers, dependencies + [row], f"- added {row['ID']} {source} {today()}"))
    commit(f"Dependency added: {row['ID']}", [FILE])
    print(f"added {row['ID']}")


def change(dependency_id, systems, trigger, action, validation, source):
    """Writes new cells into a row. The row keeps its id and its place."""
    text, layers, dependencies, _ = load()
    found = [row for row in dependencies if row["ID"] == dependency_id]
    if not found:
        fail(f"{dependency_id} is not in {NAME}")
    found[0].update(cells(systems, trigger, action, validation))
    source = cell(source, "source", 12)
    write(FILE, saved_text(text, layers, dependencies, f"- changed {dependency_id} {source} {today()}"))
    commit(f"Dependency changed: {dependency_id}", [FILE])
    print(f"changed {dependency_id}")


def layer(name, layer_type, modules, uses, responsibility, source):
    text, verb = with_layer(load()[0], name, layer_type, modules, uses, responsibility, source, today())
    write(FILE, text)
    commit(f"Layer {verb}: {name}", [FILE])
    print(f"{verb} layer {name}")


def remove(target, reason):
    closing = [plan for plan in active_plans() if merged(plan["id"]) and plan["meta"]["type"] == "refactor"]
    if not closing:
        fail("a row leaves the file only in the close of a refactor plan, after its merge")
    reason = cell(reason, "reason", 12)
    write(FILE, without(load()[0], target, f"{closing[0]['id']} {reason}", today()))
    subject = "Dependency" if target.startswith("DEP-") else "Layer"
    commit(f"{subject} removed: {target} {closing[0]['id']}", [FILE])
    print(f"removed {target}")


def check_errors():
    return text_errors(read(FILE)) if FILE.exists() else []


SAMPLE = """# Architecture

## Layers
| Name | Type | Modules | Uses |
|---|---|---|---|
| core | layer | `a`, `b` | core |
| app | layer | each other module | core, app |
| sync | group | `b`, `c` | core, app |

## Dependencies
| ID | Systems | Trigger | Action | Validation |
|---|---|---|---|---|
| DEP-02 | sync, app | A step adds state | Keep it | TEST keep passes |

## Records
- added DEP-01 template 2026-11-08
- removed DEP-01 A1 merged into a rule 2026-11-09
- added DEP-02 M003 2026-11-10
"""
OLD = """# Dependencies

## Dependencies
| ID | Trigger | Action | Validation |
|---|---|---|---|
| DEP-02 | A step adds state | Keep it | TEST keep passes |

## Records
- added DEP-02 M003 2026-11-10
"""


def selftest():
    failures, checks = [], []

    def expect(title, condition):
        checks.append(title)
        if not condition:
            failures.append(title)

    def failed(function, *args):
        try:
            function(*args)
        except Fail:
            return True
        return False

    expect("an empty table needs no diagram", text_errors(TEMPLATE) == [])
    expect("a four-column table needs no approval or diagram to read", text_errors(SAMPLE) == [])
    expect("a dependency with an unknown system fails", len(text_errors(SAMPLE.replace("| sync, app |", "| sync, wiki |"))) == 1)
    expect("a dependency with one system fails", len(text_errors(SAMPLE.replace("| sync, app |", "| sync |"))) == 1)
    expect("a dependency with the same system twice fails", len(text_errors(SAMPLE.replace("| sync, app |", "| sync, sync |"))) == 1)
    expect("a Uses cell that names a group fails", len(text_errors(SAMPLE.replace("| core, app |\n|", "| core, sync |\n|", 1))) == 1)
    expect("a wrong layer type fails", len(text_errors(SAMPLE.replace("| group |", "| part |"))) == 1)
    expect("a record line out of form fails", len(text_errors(SAMPLE + "- moved DEP-02 x 2026-11-11\n")) == 1)
    expect("an old file without Layers and Systems names no system", text_errors(OLD) == ["DEP-02: the Systems cell must name two systems of the section Layers"])
    expect("the next id counts a removed row", next_id(parse(SAMPLE)[2][:0], parse(SAMPLE)[3]) == "DEP-03")
    added, verb = with_layer(SAMPLE, "view", "layer", "`d`", "core", "Draw routes", "user", "2026-11-12")
    expect("a new layer row comes last with an added record", verb == "added" and "| view | layer | `d` | core | Draw routes |\n\n```mermaid" in added and added.endswith("- added layer view user 2026-11-12\n"))
    expect("old rows keep their data without inferred responsibilities", added.count("| pending approval |") == 3 and "| core | layer | `a`, `b` | core | pending approval |" in added)
    graph = """```mermaid
flowchart LR
    n_app["app"] --> n_app & n_core
    n_core["core"] --> n_core
    n_sync("sync") --> n_app & n_core
    n_view["view"] --> n_core
```"""
    expect("the graph orders names and uses", graph in added and text_errors(added) == [])
    for bad in ("", graph + "\n" + graph, graph.replace(" --> n_core", " --> n_app")):
        expect("a missing, repeated or stale diagram fails", bool(text_errors(added.replace(graph, bad))))
    changed, verb = with_layer(added, "core", "layer", "`a`", "none", "Validate stops", "user", "2026-11-12")
    expect("a changed layer keeps its place and updates its links", verb == "changed" and "| core | layer | `a` | none | Validate stops |\n| app |" in changed and "- changed layer core user" in changed and 'n_core["core"]\n' in changed)
    expect("a layer row with a Uses name that is no layer fails", failed(with_layer, SAMPLE, "view", "layer", "`d`", "web", "Draw routes", "user", "2026-11-12"))
    for invalid in ("", "none", "pending approval", "x " * 13, "one|two", "one\ntwo"):
        expect(f"reject invalid responsibility {invalid!r}", failed(with_layer, SAMPLE, "view", "group", "`d`", "core", invalid, "user", "2026-11-12"))
    for invalid in (" ", "none", "x " * 13):
        expect("check responsibilities on disk", bool(text_errors(added.replace("Draw routes", invalid))))
    removed = without(changed, "view", "P1 gone", "2026-11-13")
    expect("removal updates the graph and keeps responsibilities", "n_view" not in removed and "Validate stops" in removed and text_errors(removed) == [])
    single, _ = with_layer(TEMPLATE, "end", "layer", "`a`", "end", "Validate stops", "user", "2026-11-12")
    expect("a reserved name is a label", 'n_end["end"] --> n_end' in single)
    expect("no graph remains after the last removal", "```mermaid" not in without(single, "end", "P1 gone", "2026-11-13"))
    expect("an old file gets the section Layers before the section Dependencies", "|---|---|---|---|---|\n\n## Dependencies" in parse(OLD)[0])
    expect("a removed dependency writes its record", without(SAMPLE, "DEP-02", "P1 no trigger", "2026-11-12").endswith("- removed DEP-02 P1 no trigger 2026-11-12\n"))
    expect("a layer that a dependency names stays", failed(without, SAMPLE, "sync", "P1 gone", "2026-11-12"))
    expect("a layer that another row uses stays", failed(without, SAMPLE.replace("| sync, app |", "| sync, core |"), "app", "P1 gone", "2026-11-12"))
    if failures:
        fail("architecture selftest failed:\n" + "\n".join(failures))
    print(f"architecture selftest passed: {len(checks)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if args == ["check"]:
        errors = check_errors()
        if errors:
            fail("\n".join(errors))
        print("architecture ok")
        return
    require_main()
    require_branch()
    if len(args) == 6 and args[0] == "add":
        add(*args[1:])
    elif len(args) == 7 and args[0] == "change":
        change(*args[1:])
    elif len(args) == 7 and args[0] == "layer":
        layer(*args[1:])
    elif len(args) == 3 and args[0] == "remove":
        remove(args[1], args[2])
    else:
        fail(USAGE)


if __name__ == "__main__":
    main(run)
