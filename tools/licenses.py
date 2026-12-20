import re
import subprocess
import sys

from tools._lib import DOCS, ROOT, fail, glob_match, load_project, main, read, read_table, split_row, table_span

LICENSES = DOCS / "LICENSES.md"
LICENSES_NAME = "docs/LICENSES.md"
OLD_HEADER = ["Item", "Source", "License", "Author", "Attribution", "Condition"]
LICENSES_HEADER = OLD_HEADER + ["Version", "Scope", "Use", "Paid"]
CHOICES = {"Scope": ("game", "development", "generator"), "Use": ("evaluation", "commercial"), "Paid": ("yes", "no")}
BINDING = "tools/project.toml: [licenses]"
TOKEN = re.compile(r"\(|\)|[^\s()]+")
OPERATORS = ("AND", "OR", "WITH")


def binding_errors(project):
    """The errors of the binding `[licenses]`: the answers of the user and the list of free licenses."""
    binding = project.get("licenses")
    if not isinstance(binding, dict):
        return [f"{BINDING} is missing"]
    found = [f"{BINDING}: {key} must be true or false" for key in ("commercial", "paid") if not isinstance(binding.get(key), bool)]
    for key in ("held", "free", "assets"):
        value = binding.get(key, [] if key == "assets" else None)
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
            found.append(f"{BINDING}: {key} must be a list of names")
    if "dependencies" in binding and not (isinstance(binding["dependencies"], str) and binding["dependencies"].strip()):
        found.append(f"{BINDING}: dependencies must be one command line")
    return found


def allowed(expression, free):
    """Whether a license expression holds a choice whose licenses are all on the free list. `A OR B` is a choice,
    `A AND B` needs both, and `A WITH B` is one license with its own name. A slash is an old form of `OR`."""
    tokens = TOKEN.findall(expression.replace("/", " OR "))
    position = 0

    def word():
        return tokens[position].upper() if position < len(tokens) else ""

    def license_name():
        nonlocal position
        if position >= len(tokens) or tokens[position] == ")" or word() in OPERATORS:
            raise ValueError(expression)
        if tokens[position] == "(":
            position += 1
            result = choice()
            if position >= len(tokens) or tokens[position] != ")":
                raise ValueError(expression)
            position += 1
            return result
        name = tokens[position]
        position += 1
        if word() == "WITH" and position + 1 < len(tokens):
            name = f"{name} WITH {tokens[position + 1]}"
            position += 2
        return name in free

    def chain(part, operator, join):
        nonlocal position
        results = [part()]
        while word() == operator:
            position += 1
            results.append(part())
        return join(results)

    def choice():
        return chain(lambda: chain(license_name, "AND", all), "OR", any)

    try:
        result = choice()
    except ValueError:
        return False
    return result and position == len(tokens)


def command_output(command, label):
    result = subprocess.run(command, cwd=ROOT, shell=isinstance(command, str), capture_output=True)
    if result.returncode:
        fail(f"{BINDING}: {label} failed with exit code {result.returncode}")
    try:
        return result.stdout.decode("utf-8")
    except UnicodeDecodeError:
        fail(f"{BINDING}: {label} needs UTF-8 output")


def dependencies(command):
    output = command_output(command, "dependencies")
    found = set()
    for number, line in enumerate(output.splitlines(), 1):
        if not line:
            continue
        fields = [field.strip() for field in line.split("\t")]
        if len(fields) not in (2, 3) or not all(fields):
            fail(f"{BINDING}: dependencies line {number} needs a name, license and optional version separated by tabs")
        found.add((fields[0], fields[1], fields[2] if len(fields) == 3 else ""))
    return sorted(found)


def inventory(binding, text, packages, files):
    lines = text.split("\n")
    first, last = table_span(lines, None, LICENSES_NAME)
    for index, line in enumerate(lines):
        if not first <= index < last and line.lstrip().startswith("|"):
            fail(f"{LICENSES_NAME}:{index + 1}: row outside the inventory table")
    old = split_row(lines[first]) == OLD_HEADER
    table = read_table(text, None, LICENSES_HEADER, LICENSES_NAME, OLD_HEADER)
    if first + 1 >= last or not re.fullmatch(r"\|(?: *:?-+:? *\|)+ *", lines[first + 1]):
        fail(f"{LICENSES_NAME}:{first + 2}: missing table separator")
    found, report, notices = [], [], []
    mode = "commercial" if binding["commercial"] else "noncommercial"
    report.append(f"License inventory for a {mode} project. This check gives no legal clearance.")
    if old:
        report.append("Six-column inventory: scope, use and payment unknown. Review these items before distribution.")
    listed = {}
    for number, row in enumerate(table, first + 3):
        if span := re.fullmatch(r"`([^`]*)`", row["Item"]):
            row["Item"] = span[1].strip()
        name, expression, version = row["Item"], row["License"], row["Version"]
        label = f"{LICENSES_NAME}:{number}: {name or '<empty>'}"
        found += [f"{label} needs a value in {key}" for key in ("Item", "Source", "License") if not row[key]]
        if expression.upper() in ("UNKNOWN", "NOASSERTION", "NONE"):
            found.append(f"{label} needs a known license")
        listed.setdefault(name, set()).add((expression, version))
        if old:
            report.append(f"{name}: {expression}, conditions: {row['Condition'] or 'none recorded'}")
            continue
        for key, choices in CHOICES.items():
            if row[key] not in choices:
                found.append(f"{label} needs {key} from {', '.join(choices)}")
        if row["Use"] == "evaluation" and binding["commercial"]:
            found.append(f"{label} has evaluation only terms that conflict with commercial use")
        if row["Paid"] == "yes" and name not in binding["held"]:
            if not binding["paid"]:
                found.append(f"{label} needs a paid license that project policy forbids")
            else:
                report.append(f"{label} needs a paid license outside the held list")
        item = f"{name} {version}".rstrip()
        condition = row["Condition"] or "none recorded"
        report.append(f"{item}: {expression}, {row['Scope']}, {row['Use']}, paid {row['Paid']}, conditions: {condition}")
        if row["Scope"] == "game":
            notices.append("\n".join(filter(None, (f"{item} ({expression})", row["Source"], row["Author"], row["Attribution"]))))
    if "dependencies" not in binding:
        report.append("Dependency coverage unconfigured. Set [licenses].dependencies to check manifests.")
    elif not packages:
        report.append("Dependency command returned no items. Check its coverage.")
    else:
        report.append(f"Dependencies reported: {len(packages)}. Versions missing: {sum(not v for _, _, v in packages)}.")
    free = set(binding["free"])
    unlisted_free = 0
    for name, expression, version in packages:
        if name not in listed and allowed(expression, free):
            unlisted_free += 1
        elif not any(term == expression and (not version or version == v) for term, v in listed.get(name, ())):
            item = f"{name} {version}".rstrip()
            found.append(f"{item}: {LICENSES_NAME} has no matching row for {expression}")
    if unlisted_free:
        report.append(f"Free-list matches without inventory rows: {unlisted_free}. Their scope and conditions remain unknown.")
    if not binding.get("assets"):
        report.append("Asset coverage unconfigured. Check outside assets and generator inputs by hand.")
    for pattern in binding.get("assets", []):
        matches = [path for path in files if glob_match(path, pattern)]
        report.append(f"Assets matching {pattern}: {len(matches)}")
        if not matches:
            report.append(f"No files match {pattern}. Check asset coverage.")
        found += [f"{path}: {LICENSES_NAME} has no asset row" for path in matches if path not in listed]
    return found, report, notices


def errors(notices=False):
    project = load_project()
    found = binding_errors(project)
    if found:
        return found
    if not LICENSES.is_file():
        fail(f"{LICENSES_NAME} is missing")
    binding = project["licenses"]
    packages = dependencies(binding["dependencies"]) if "dependencies" in binding else []
    files = []
    if binding.get("assets"):
        output = command_output(["git", "ls-files", "-co", "--exclude-standard", "-z"], "git ls-files")
        files = sorted({path for path in output.split("\0") if path and (ROOT / path).is_file()})
    found, report, entries = inventory(binding, read(LICENSES), packages, files)
    print("\n".join(report), file=sys.stderr if notices else sys.stdout)
    if notices and not found:
        print(f"Draft notices for {len(entries)} game rows. Check missing credits and full license texts.", file=sys.stderr)
        if entries:
            print("\n\n".join(sorted(entries)))
    return found


def run(args):
    if args == ["selftest"]:
        from tools.licenses_test import selftest

        return selftest()
    if args not in ([], ["notices"]):
        fail("usage: python -m tools.licenses [notices | selftest]\nnotices prints draft credits of the game rows to standard output and the report to standard error. An inventory error stops the draft. The draft omits unknown scopes and items without rows.")
    found = errors(notices=args == ["notices"])
    if found:
        fail("\n".join(found))


if __name__ == "__main__":
    main(run)
