import hashlib
import re
import tomllib

from tools import review as reviews
from tools import agent_guard, audit, check_package, environment, licenses, pre_write, provider, security
from tools.review import text_files
from tools.setup_archive import LOCK, lock
from tools._lib import (
    DOCS,
    MILESTONES,
    PLANS,
    PROJECT_FILE,
    WIKI,
    ROOT,
    active_plans,
    branch,
    input_errors,
    load_project,
    commit,
    dirty_files,
    fail,
    git,
    git_ok,
    main,
    main_root,
    merging,
    read,
    read_table,
    rel,
    run as shell,
    tool,
    write,
)

REQUIRED = ["product_terms", "start_version", "main_branch", "ci", "test_suite", "test_command", "test_run_limit", "test_support"]
LANGUAGE = ["name", "extensions", "source", "tests", "format", "lint"]
LANGUAGE_HEADER = ["Language", "Formatter", "Linter", "Naming", "Source", "Tests"]
RUNNER_HEADER = ["Runner", "Support folder"]
PLACEHOLDER = "Not initialized."


def errors():
    if not PROJECT_FILE.exists():
        return ["tools/project.toml is missing"]
    try:
        project = tomllib.loads(read(PROJECT_FILE))
    except tomllib.TOMLDecodeError as error:
        return [f"tools/project.toml: {error}"]
    found = [f"tools/project.toml: the key '{key}' is missing" for key in REQUIRED if key not in project]
    if found:
        return found
    if not isinstance(project["product_terms"], list) or not project["product_terms"]:
        found.append("tools/project.toml: product_terms must be a list with the product name")
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(project["start_version"])):
        found.append("tools/project.toml: start_version must have the form 0.0.0")
    if "dependency_source" in project and not isinstance(project["dependency_source"], str):
        found.append("tools/project.toml: dependency_source must be one folder")
    languages = project.get("language")
    if not isinstance(languages, list) or not languages:
        found.append("tools/project.toml: one [[language]] entry is necessary")
        languages = []
    for entry in languages:
        for key in LANGUAGE:
            if key not in entry:
                found.append(f"tools/project.toml: [[language]] {entry.get('name', '')}: the key '{key}' is missing")
        if "comments" in entry and not isinstance(entry["comments"], str):
            found.append(f"tools/project.toml: [[language]] {entry.get('name', '')}: comments must be one command line")
    found += folder_errors(project, languages)
    if "{name}" not in project["test_command"] and "{names}" not in project["test_command"]:
        found.append("tools/project.toml: test_command must hold {name} or {names}")
    if "test_report" in project and not isinstance(project["test_report"], str):
        found.append("tools/project.toml: test_report must be the path of one report file")
    if "test_list" in project and not (isinstance(project["test_list"], str) and project["test_list"].strip()):
        found.append("tools/project.toml: test_list must be one command line that prints one line per test")
    if not isinstance(project["test_run_limit"], int) or isinstance(project["test_run_limit"], bool) or project["test_run_limit"] < 1:
        found.append("tools/project.toml: test_run_limit must be a number of seconds")
    if not is_text_list(project.get("test_binaries", [])):
        found.append("tools/project.toml: test_binaries must be a list of globs")
    busy = project.get("busy_programs", [])
    if not (isinstance(busy, list) and all(isinstance(rule, dict) and isinstance(rule.get("program"), str) and isinstance(rule.get("label"), str) and is_text_list(rule.get("flags", [])) and isinstance(rule.get("root_variable", ""), str) for rule in busy)):
        found.append("tools/project.toml: busy_programs must be a list of tables with program, label, optional flags and optional root_variable")
    own_tools = project.get("project_tools", "")
    if not (isinstance(own_tools, str) and re.fullmatch(r"\w*", own_tools) and own_tools not in ("tools", "experiments")):
        found.append("tools/project.toml: project_tools must name a root folder outside tools and experiments")
        own_tools = ""
    elif own_tools and not (ROOT / own_tools / "__init__.py").is_file():
        found.append(f"tools/project.toml: project_tools names {own_tools}, but {own_tools}/__init__.py does not exist")
    build_tools = project.get("build_tools", [])
    folders = ["tools", *([own_tools] if own_tools else [])]
    if not is_text_list(build_tools):
        found.append("tools/project.toml: build_tools must be a list of the names of tools that build")
    else:
        found += [
            f"tools/project.toml: build_tools names {name}, but {' or '.join(f'{folder}/{name}.py' for folder in folders)} does not exist"
            for name in build_tools
            if not re.fullmatch(r"\w+", name) or not any((ROOT / folder / f"{name}.py").is_file() for folder in folders)
        ]
    own = project.get("feature_tests", {})
    if not isinstance(own, dict) or not all(isinstance(value, str) and value.strip() for value in own.values()):
        found.append("tools/project.toml: feature_tests maps each test name to one command line")
    if not is_text_list(project.get("code_folders", [])):
        found.append("tools/project.toml: code_folders must be a list of the folders of source code and tools")
    if text_files(project) is None:
        found.append("tools/project.toml: defer_text_reviews must list exact document or UI paths under D1001")
    if project.get("confirm_step_close", "prompt") not in agent_guard.CONFIRM_STEP_CLOSE:
        found.append("tools/project.toml: confirm_step_close must be 'prompt' or 'agent'")
    found += reviews.binding_errors(project)
    if project.get("wiki", "on") not in WIKI:
        found.append("tools/project.toml: wiki must be 'on' or 'off'")
    if project.get("teams", "on") not in ("on", "off"):
        found.append("tools/project.toml: teams must be 'on' or 'off'")
    found += pre_write.design_binding_errors(project)
    limit = project.get("on_demand_run_limit", 1)
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        found.append("tools/project.toml: on_demand_run_limit must be a number of seconds")
    if not is_text_list(project.get("system_temp_files", [])):
        found.append("tools/project.toml: system_temp_files must be a list of globs")
    if not is_text_list(project.get("on_demand", [])):
        found.append("tools/project.toml: on_demand must be a list of check names")
    found += input_errors(project)
    review = project.get("review_commands", [])
    if not is_text_list(review) or any(name not in project.get("commands", {}) for name in review):
        found.append("tools/project.toml: review_commands must be a list of names of [commands]")
    cache = project.get("build_cache", {})
    if not isinstance(cache, dict) or not all(isinstance(value, str) for value in cache.values()):
        found.append("tools/project.toml: [build_cache] maps each environment variable of the shared build cache to its value")
    if not is_text_list(project.get("graphics_tests", [])):
        found.append("tools/project.toml: graphics_tests must be a list of globs of test and command names")
    slots = project.get("graphics_slots", 1)
    if not isinstance(slots, int) or isinstance(slots, bool) or slots < 1:
        found.append("tools/project.toml: graphics_slots must be a count of at least 1")
    manual = project.get("manual_check_folders", [])
    if not is_text_list(manual):
        found.append("tools/project.toml: manual_check_folders must be a list of folders")
    else:
        found += [f"tools/project.toml: the manual check folder {folder} does not exist" for folder in manual if "*" not in folder and not (ROOT / folder).is_dir()]
    start_script = project.get("start_script", {})
    if not isinstance(start_script, dict) or not all(isinstance(value, str) and value and "." not in value for value in start_script.values()):
        found.append("tools/project.toml: [start_script] maps each platform to a file type without dot, for example windows = \"bat\"")
    if not all(isinstance(value, str) for value in project.get("commands", {}).values()):
        found.append("tools/project.toml: each entry of [commands] must be one command line")
    if project["ci"] != "none" and not (ROOT / project["ci"]).is_file():
        found.append(f"tools/project.toml: ci must be 'none' or the path of the pipeline file, {project['ci']} is missing")
    found += licenses.binding_errors(project)
    found += check_package.binding_errors(project)
    found += environment.binding_errors(project)
    found += provider.binding_errors(project)
    found += security.binding_errors(project)
    found += audit.binding_errors(project)
    if not licenses.LICENSES.is_file():
        found.append(f"{licenses.LICENSES_NAME} is missing")
    if not (DOCS / "design" / "PROJECT.md").is_file():
        found.append("docs/design/PROJECT.md is missing")
    if PLACEHOLDER in read(ROOT / "AGENTS.md"):
        found.append("AGENTS.md: the Project section is not written")
    if not (ROOT / ".agents" / "mcp.yaml").is_file():
        found.append(".agents/mcp.yaml is missing")
    code = DOCS / "rulesets" / "CODE_RULES.md"
    named = {row["Language"] for row in read_table(read(code), "Languages", LANGUAGE_HEADER, "docs/rulesets/CODE_RULES.md")}
    for entry in languages:
        if entry.get("name") not in named:
            found.append(f"docs/rulesets/CODE_RULES.md: the Languages table has no row for {entry.get('name')}")
    test = DOCS / "rulesets" / "TEST_RULES.md"
    if not read_table(read(test), "Test runner", RUNNER_HEADER, "docs/rulesets/TEST_RULES.md"):
        found.append("docs/rulesets/TEST_RULES.md: the Test runner table is empty")
    return found


def is_text_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def folder_errors(project, languages):
    """The bound folders that do not exist. A project without a file of its languages has no folder yet."""
    code = False
    extensions = tuple(extension for entry in languages for extension in entry.get("extensions", []))
    if extensions and git_ok("rev-parse", "--is-inside-work-tree"):
        code = any(name.endswith(extensions) and not name.startswith("experiments/") for name in git("ls-files").splitlines())
    if not code:
        return []
    found = []
    for entry in languages:
        for key in ("source", "tests"):
            for folder in entry.get(key, []):
                if not (ROOT / folder).is_dir():
                    found.append(f"tools/project.toml: [[language]] {entry.get('name', '')}: the {key} folder {folder} does not exist")
    if not (ROOT / str(project["test_support"])).is_dir():
        found.append(f"tools/project.toml: the test_support folder {project['test_support']} does not exist")
    return found


def binding_paths(selected=None, generated=()):
    """The changed files that the binding commit takes. An untracked draft of a running plan or milestone creation
    belongs to its own tool and stays out of the commit."""
    changed = dirty_files(cwd=ROOT)
    if selected is not None:
        requested = []
        for name in selected:
            path = (ROOT / name).resolve()
            if not path.is_relative_to(ROOT.resolve()) or path.is_dir():
                fail(f"{name}: name one file inside the repository")
            requested.append(path.relative_to(ROOT.resolve()).as_posix())
        if not any(name in changed for name in requested):
            fail("none of the named binding files changed")
        return [name for name in changed if name in {*requested, *generated}]
    drafts = (rel(PLANS) + "/", rel(MILESTONES) + "/")
    return [name for name in changed if not name.startswith(drafts)]


def readme_action(root):
    path = root / "README.md"
    if path.is_symlink():
        return "keep"
    if not path.exists():
        return "create"
    if path.is_file() and (root / LOCK).is_file():
        digest = lock((root / LOCK).read_bytes()).get("readme_sha256")
        if digest == hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest():
            return "replace"
    return "keep"


def bind(mode, selected=None):
    if mode == "update" and not selected:
        fail("name the approved changed files: python -m tools.project update <file> [<file> ...]")
    if selected is not None:
        chosen = set(binding_paths(selected))
        unselected = [name for name in dirty_files(cwd=ROOT) if provider.source_input(name) and name not in chosen]
        if unselected:
            fail("unselected provider inputs changed; include their approved paths or commit them separately before this update: " + ", ".join(unselected))
    initialized = git_ok("cat-file", "-e", "HEAD:tools/project.toml")
    if mode == "init" and initialized:
        fail("the project is initialized, use project-update")
    if mode == "update" and not initialized:
        fail("not initialized, run project-init")
    if mode == "update" and active_plans():
        fail("a plan is active, close it before project-update")
    found = errors()
    if found:
        fail("\n".join(found))
    if merging() or not branch():
        fail("check out a branch and finish the open merge or rebase")
    project = tomllib.loads(read(PROJECT_FILE))
    if mode == "init" and project["main_branch"] != branch():
        fail(f"tools/project.toml: main_branch must be the checked out branch {branch()}")
    generated = {*provider.manifest()["files"], ".agents/.generated/manifest.json"}
    if mode == "init" and readme_action(ROOT) != "keep":
        name = project["product_terms"][0]
        if not isinstance(name, str) or not name.strip() or len(name.splitlines()) != 1:
            fail("tools/project.toml: start product_terms with the product name on one line")
        summary = ("\n" + read(ROOT / "AGENTS.md")).partition("\n## Project\n")[2].partition("\n## ")[0].strip()
        if not summary:
            fail("AGENTS.md: write the product summary under ## Project")
        write(ROOT / "README.md", (
            f"# {name.strip()}\n\n{summary}\n\n"
            "## Development\n\n"
            "See the [project design](docs/design/PROJECT.md) for the platforms and stack.\n"
            "The [developer wiki](docs/wiki/README.md) covers setup, builds and testing.\n\n"
            "Run these commands from the repository root.\n\n"
            "| Command | Purpose |\n|---|---|\n"
            "| `python -m tools.setup` | Install the development tools and Git hooks |\n"
            "| `python -m tools.check` | Check code and documents |\n"
            "| `python -m tools.test` | Run the test suite |\n"
        ))
        generated.add("README.md")
    for name in ("provider", "build_wiki_bundle", "check"):
        code, output = tool(name)
        if code != 0:
            fail(f"python -m tools.{name} failed:\n{output}")
    message = "Project initialized" if mode == "init" else "Project updated"
    paths = binding_paths(selected, generated | set(provider.manifest()["files"]))
    if not paths or not commit(message, paths):
        fail("no change to commit")
    print(message)


def source_path():
    """The absolute path of the dependency sources, resolved from the main repository, or `none`. A worktree of a
    plan holds no copy of them."""
    folder = load_project().get("dependency_source")
    return (main_root() / folder).resolve().as_posix() if folder else "none"


def run(args):
    if args == ["selftest"]:
        from tools.project_test import selftest
        return selftest()
    if args == ["readme"]:
        print(f"{readme_action(ROOT)} README.md")
        return
    command = args[0] if args else ""
    if command == "source":
        print(source_path())
    elif command == "check":
        found = errors()
        if found:
            fail("\n".join(found))
        print("project bindings ok")
    elif command in ("init", "update"):
        bind(command, args[1:] or None)
    else:
        fail("usage: python -m tools.project <init|check|readme|source|selftest> | update <file> [<file> ...]")


if __name__ == "__main__":
    main(run)
