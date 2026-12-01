from tools._lib import ROOT, any_match, main, tree_files
from tools.check_encoding import BOM, allowlist, control_lines, is_text, text_extensions


def fixed_data(name, data, allowed, extensions):
    text = is_text(name, extensions)
    if not text and b"\0" in data[:8192]:
        return data
    if text and not any_match(name, allowed) and control_lines(data):
        return data
    fixed = data[len(BOM) :] if data.startswith(BOM) else data
    try:
        fixed.decode("utf-8")
    except UnicodeDecodeError:
        fixed = fixed.decode("cp1252", errors="replace").encode("utf-8")
    return fixed.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def fix(name, allowed, extensions):
    path = ROOT / name
    data = path.read_bytes()
    fixed = fixed_data(name, data, allowed, extensions)
    if fixed == data:
        return False
    path.write_bytes(fixed)
    return True


def run(args):
    allowed, extensions = allowlist(), text_extensions()
    for name in args or tree_files():
        if not (ROOT / name).is_file():
            continue
        if fix(name, allowed, extensions):
            print(f"fixed {name}")
        elif is_text(name, extensions) and not any_match(name, allowed):
            for number in control_lines((ROOT / name).read_bytes()):
                print(f"kept {name}: control byte in line {number}, write it as an escape first")


if __name__ == "__main__":
    main(run)
