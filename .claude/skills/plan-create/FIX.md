# Fix plan steps
The steps of a fix plan of `plan-create`.

Each bug has one step. The verification of the step is the acceptance check of the bug.
1. Search the ideas file and the research files for the topic of each bug. Name each match in the step text of its bug.
2. When a bug has no cause in its row, write a diagnosis as the first step. It is a research step with the question `What causes these bugs, and which bugs share a cause?` and the first such bug as its id. Its step text names the evidence file of each bug from the `Evidence` cell of its row. A bug with a cause needs none.
3. After the diagnosis, the research file names per bug the cause and the section that the fix follows. Show the user the old and new texts. After approval, run `python -m tools.step_close set-text <step> "<text>" --answer yes` alone.
4. Bugs with one cause share one fix. The step of the first bug of the group fixes the cause. Each further step of the group adds its regression test and shows its failing run with a mutation run.
