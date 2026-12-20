---
name: architecture-add
description: Adds or changes one layer row, or adds one structural dependency of the project, in the architecture file after a review and the approval of the user. Use it from milestone-create for a system of the design, and from plan-close for a failure topic that came back.
---
# architecture-add

The format and the rules of the file are in `docs/rulesets/ARCHITECTURE_RULES.md`, section Architecture file.

## Procedure
1. Work in the main repository. Read `docs/ARCHITECTURE.md`.
2. For a layer or group, show the user the name, type, modules, layers they use and responsibility under AR023. Ask for approval of the whole row. After a yes, run `python -m tools.architecture layer <name> <layer|group> "<modules>" "<uses>" "<owns>" "<source>"`. Stop here.
3. For a dependency, write the row as text: the two systems, the trigger, the action and the validation. Each cell is one sentence.
   The trigger names the kinds of change that meet it, not only the kinds of state that the row guards. Name each kind, for example an added part, a changed part, a part of one side only or a changed restore.
4. Check the row against the rules of the section. Stop and tell the caller the reason when one rule fails:
   - The row meets AR010: it names two systems, and a change of the first one needs a change of the second one.
   - Neither the compiler nor the tests of a step show a miss.
   - The row is no rule on how to work.
   - Each system is a row of the section Layers. Add a missing group row with step 2 first.
   - A refactor cannot remove the coupling with less work than the row costs.
   - The file has room for the row.
5. Write the validation as a check that a tool or the reviewer can run. When it is a test, the test compares the whole state that the dependency protects.
6. Start the `reviewer` agent with the effort `medium` and the scope document review. Give it the text of the row and the section of the conventions. For a topic that came back, also give it the steps of the earlier plans that missed it. The reviewer checks that each of these steps meets the new trigger.
7. Fix each problem in the text.
8. Show the user the row and the reason for it. Ask for the approval.
9. After a yes, run `python -m tools.architecture add "<systems>" "<trigger>" "<action>" "<validation>" "<source>"`. The systems are two names with a comma between them. The source is the milestone id or the plan id.

## Rules
- Never write the file by hand. The tool writes the row, the record line and the commit.
- Do not add a row during a step. A step names a candidate in `extensions.md`, and the plan close decides.
