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
- The routing table of the section Memory in `AGENTS.md` decides what an idea is. A decided change of the product goes to the design, not to the ideas.
- An idea that extends an existing idea changes its text with `idea-edit`. It gets no new row.
