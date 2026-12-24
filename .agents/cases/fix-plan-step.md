# Fix plan step
The implementor follows this file in a step of a fix plan. The step gate needs the failing run before the passing run in the evidence.

1. For a fix plan step, write the regression test first. Run it with `python -m tools.test <name> --step <step> --fails` on the code without the fix. Then fix the code, commit the fix and run it with `python -m tools.test <name> --step <step>`. The step gate needs the failing run before the passing run in the evidence.
2. A bug can sit in the test, so the old test passes on correct code. Then use a mutation run as the failing run. For a mutation run, write the patch into the folder `tmp/` of the plan and run `python -m tools.test <name> --step <step> --mutation <patch>`. It is the only way of a mutation run. Never take a change back with a checkout of a file.
