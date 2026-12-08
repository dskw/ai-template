# Problem fix
The implementor follows this file for each review problem of its task.

1. For a problem, decide first if its trigger exists and if the design wants the behavior. When not, run `python -m tools.step_close answer-problem <problem> "closed <category> <reason>"` and change no code.
2. For a fix of a problem, run `python -m tools.step_close answer-problem <problem> --fixed-by HEAD` right after the commit of the fix. The tool writes `fixed <commit>` and commits the problems file. A fix in a repository of `[repositories]` in the project binding takes `"fixed <repository>:<commit>"`. The tool refuses a problem that has an answer and prints it. Check the id first. Add `--replace` only for a new answer to a re-raised problem. Never edit the problems file: the write hook refuses it. When the tool refuses a value, correct it as the tool names.
