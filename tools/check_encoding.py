import re
from pathlib import PurePosixPath

from tools._lib import DOCS, PROJECT_FILE, ROOT, any_match, fail, load_project, main, read, read_table, tree_files
from tools.inherited import History

BOM = bytes([0xEF, 0xBB, 0xBF])
REPLACEMENT = chr(0xFFFD)
A_TILDE = chr(0xC3)
A_CIRCUMFLEX_EURO = chr(0xE2) + chr(0x20AC)
MOJIBAKE = re.compile(f"{REPLACEMENT}|{A_TILDE}[^\t -~]|{A_CIRCUMFLEX_EURO}")
CONTROL = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
TEXT_EXTENSIONS = {
    ".bat", ".cmd", ".css", ".csv", ".html", ".ini", ".js", ".json", ".jsonc", ".lock", ".md", ".ps1",
    ".py", ".ron", ".rs", ".sh", ".svg", ".toml", ".ts", ".txt", ".wesl", ".wgsl", ".xml", ".yaml", ".yml",
}
TEXT_NAMES = {".editorconfig", ".gitattributes", ".gitignore", ".gitkeep"}


def text_extensions():
    languages = load_project().get("language", []) if PROJECT_FILE.exists() else []
    return TEXT_EXTENSIONS | {extension for entry in languages for extension in entry["extensions"]}


def is_text(name, extensions):
    path = PurePosixPath(name)
    return path.suffix in extensions or path.name in TEXT_NAMES


def control_lines(data):
    return sorted({line_of(data, match.start()) for match in CONTROL.finditer(data)})


def allowlist():
    path = DOCS / "rulesets" / "CODE_RULES.md"
    return [row["Path"] for row in read_table(read(path), "Non-ASCII allowlist", ["Path"], "docs/rulesets/CODE_RULES.md")]


def line_of(data, offset):
    return data[:offset].count(bytes([10])) + 1


def data_errors(name, data, allowed, extensions, history=None):
    text = is_text(name, extensions)
    if not text and 0 in data[:8192]:
        return []
    errors = []
    if text and not any_match(name, allowed):
        for number in control_lines(data):
            errors.append(f"{name}:{number}: control byte, write it as an escape, such as \\0")
    if data.startswith(BOM):
        errors.append(f"{name}: byte order mark")
    if 13 in data:
        errors.append(f"{name}:{line_of(data, data.index(13))}: CR byte, the line ending must be LF")
    try:
        decoded = data.decode("utf-8")
    except UnicodeDecodeError as error:
        return errors + [f"{name}:{line_of(data, error.start)}: invalid UTF-8"]
    if any_match(name, allowed):
        return errors
    for number, line in enumerate(decoded.split("\n"), 1):
        if MOJIBAKE.search(line):
            errors.append(f"{name}:{number}: mojibake")
        elif not line.isascii():
            old = history and history.origin(name, number)
            if not old or any_match(old, allowed):
                errors.append(f"{name}:{number}: non-ASCII character, the file is not on the allowlist")
    return errors


def errors(files=None, history=None):
    allowed = allowlist()
    extensions = text_extensions()
    history = history or History()
    found = []
    for name in files if files is not None else tree_files():
        if (ROOT / name).is_file():
            found += data_errors(name, (ROOT / name).read_bytes(), allowed, extensions, history)
    return found


SELFTEST_CASES = [
    ("a NUL byte in a Rust literal", "src/glb.rs", b"fn tag() {\r\n    b\"BIN\x00\";\r\n}\r\n", ["src/glb.rs:2: control byte", "CR byte"]),
    ("an escaped NUL byte", "src/glb.rs", b"fn tag() {\n    b\"BIN\\0\";\n}\n", []),
    ("a form feed in a document", "docs/page.md", b"# Page\n\x0c\n", ["docs/page.md:2: control byte"]),
    ("a NUL byte in an image", "assets/icon.png", b"\x89PNG\r\n\x00\x01", []),
    ("a control byte on the allowlist", "docs/design/raw.md", b"# Raw\n\x01\n", []),
]
FIX_CASES = [
    ("CRLF after the escape", "src/glb.rs", b"b\"BIN\\0\";\r\n", b"b\"BIN\\0\";\n"),
    ("CRLF while the control byte stays", "src/glb.rs", b"b\"BIN\x00\";\r\n", b"b\"BIN\x00\";\r\n"),
    ("an image", "assets/icon.png", b"\x89PNG\r\n\x00", b"\x89PNG\r\n\x00"),
]


def selftest():
    from tools.fix_encoding import fixed_data

    allowed, extensions = ["docs/design/**"], TEXT_EXTENSIONS
    failures = []
    for title, name, data, wanted in SELFTEST_CASES:
        found = data_errors(name, data, allowed, extensions)
        if len(found) != len(wanted) or not all(part in line for part, line in zip(wanted, found)):
            failures.append(f"check, {title}: {found or 'no error'}")
    for title, name, data, wanted in FIX_CASES:
        if fixed_data(name, data, allowed, extensions) != wanted:
            failures.append(f"fix, {title}")
    if failures:
        fail("check_encoding selftest failed:\n" + "\n".join(failures))
    print(f"check_encoding selftest passed: {len(SELFTEST_CASES) + len(FIX_CASES)} cases")


def run(args):
    if args == ["selftest"]:
        return selftest()
    found = errors(args or None)
    if found:
        fail("\n".join(found))
    print("encoding ok")


if __name__ == "__main__":
    main(run)
