---
name: setup-finding
description: Prepare a public issue about the shared AI setup. Use when a setup problem can affect other projects.
---
# setup-finding

## Procedure

```mermaid
flowchart TD
    draft[Write a local draft] --> search[Preview the issue search]
    search --> online{Search approved and online?}
    online -->|no| keep[Keep the local draft]
    online -->|yes| lookup[Check issues and the latest release]
    lookup --> new{New finding or new evidence?}
    new -->|no| record[Record the existing issue]
    new -->|yes| preview[Preview the issue or comment]
    preview --> approved{Submission approved?}
    approved -->|no| keep
    approved -->|yes| submit[Submit and record the issue]
```

1. Choose a stable ID of up to 32 lowercase letters, digits or hyphens. Start and end it with a letter or digit.
2. Set `<path>` to `docs/research/tmp/setup-findings/<id>.toml`. Run `python -m tools.setup_finding draft <path>`.
3. Describe a generic project. Remove product names, private paths, internal links, user names, credentials and raw logs.
4. Give the observed result, suggested adjustment, what it removes and a verification check. Use `none` when the adjustment removes nothing.
5. Choose one category. List the affected providers or use `[]` for a provider-independent finding.
6. Run `python -m tools.setup_finding lookup <path>` to preview the search terms. Ask the user to approve sending them to GitHub.
7. With approval, run the lookup again with `--approve <digest>`. Check open and closed issues and the latest release.
8. Use the existing issue when it already covers the finding. Prepare a comment when there is new evidence for that issue.
9. Run `python -m tools.setup_finding preview <path> [--issue <number>]` to show the public body. Ask the user to approve the exact destination and text.
10. With approval, run `python -m tools.setup_finding submit <path> --approve <digest> [--issue <number>]`. Use the same issue number as the preview for a comment.
11. Record the issue as `finding #<number>` in the plan or report. If submission waits, keep the draft and record it as `finding draft-<id>`.

Use the preview again after an edit or change of destination. Keep the draft local when GitHub is unavailable.
