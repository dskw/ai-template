---
name: idea-add
description: Records an idea for a feature of a later milestone in the ideas file. Use it when the user or the agent has an idea that fits neither the open milestone nor a planned one.
---
# idea-add

The ideas file and its rules are in `docs/rulesets/MILESTONE_RULES.md`, section Ideas file.

## Procedure
1. Write the idea in max 100 words. Name what the user sees.
2. Use `user` or `agent` for whoever first proposed a new idea. For an extension, pass its id so the tool copies its source from the closing plan.
3. Run `python -m tools.ideas add "<idea>" <user|agent|extension-id>`. It takes the next id and commits the file.

## Rules
- Never save an idea as a memory.
- An idea that extends an existing idea changes its text with `idea-edit`. It gets no new row.
- An idea that fits the open milestone becomes a feature or an extension, not an idea.
