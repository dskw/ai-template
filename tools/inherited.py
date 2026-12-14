import re
from functools import cached_property
from pathlib import PurePosixPath

from tools._lib import GENERATED, ROOT, SHARED, TOOL_OWNED, any_match, approval_patterns, git, git_ok, run, setup_patterns


class History:
    def __init__(self):
        self.files = {}

    @cached_property
    def revision(self):
        revision = git("--no-replace-objects", "rev-parse", "--verify", "-q", "refs/tags/template-takeover^{commit}", check=False)
        if re.fullmatch(r"[a-f0-9]{40,64}", revision) and git_ok("--no-replace-objects", "merge-base", "--is-ancestor", revision, "HEAD"):
            return revision

    @cached_property
    def protected(self):
        return setup_patterns() + approval_patterns() + GENERATED + SHARED + TOOL_OWNED + ["docs/plans/**", ".gitattributes", ".gitignore"]

    def spans(self, name):
        path = PurePosixPath(name)
        if not self.revision or path.is_absolute() or ".." in path.parts or path.as_posix() != name or ":" in name or "\\" in name:
            return []
        if any_match(name, self.protected) or (ROOT / name).is_symlink():
            return []
        code, output = run(["git", "--no-replace-objects", "--literal-pathspecs", "-c", "core.quotePath=false",
                            "blame", "--incremental", "--first-parent", "--no-textconv", "--ignore-revs-file=",
                            "^" + self.revision, "--", name])
        if code:
            return []
        headers = rf"^{self.revision} (\d+) (\d+) (\d+)\n(?:.*\n)*?filename (.+)$"
        return [(int(start), int(start) + int(count), old, int(source)) for source, start, count, old in re.findall(headers, output, re.M)
                if not old.startswith('"') and not any_match(old, self.protected)]

    def position(self, name, first, last=None):
        if name not in self.files:
            self.files[name] = self.spans(name)
        for start, stop, old, source in self.files[name]:
            if start <= first and (last or first) < stop:
                return old, source + first - start
        return None, None

    def origin(self, name, first, last=None):
        return self.position(name, first, last)[0]
