import re
from pathlib import Path

from tools._lib import ROOT, Fail, fail, main, read, read_table, split_row

PLAN = "docs/WIKI_PLAN.md"
RULES = "docs/rulesets/PROJECT_RULES.md"
EXAMPLE = "tools/wiki/example-system-page.md"
GLOSSARY = "start/glossary.md"
GROUPS = ("start", "architecture", "systems", "working")
SYSTEM = ["What it does", "How it works", "Invariants", "Where the code is", "How to change or extend it", "Gotchas"]
INTERFACE = ["Purpose", "Screens and flow", "Rules", "Where the code is"]
PAGE_TYPES = ("overview", "glossary", "how-to", "system", "interface")
SETTINGS = ("Reader", "Extra groups", "Long pages", "Screenshot surfaces", "Capture command", "Page budget")
# the words of the development process that a page never holds; a name of `wiki_names` is a word of the product
PROCESS = ("milestone", "review round", "plan step", "fix step", "subagent", "sub-agent", "implementor", "AGENTS.md", "acceptance criter", "setup finding")
MAX_SENTENCES, MAX_ITEMS, MIN_GROUP = 4, 5, 3
TOPICS, PARAGRAPHS, SYMBOLS = (3, 6), 3, 15

FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*(\w*)")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
ITEM = re.compile(r"^(\s*)(?:[-*+]|(\d+)[.)])\s+(.*)$")
CAPTION = re.compile(r"^([*_])[^*_\s](?:.*[^*_\s])?\1$")
IMAGE = re.compile(r"^!\[([^\]]*)\]\([^)]+\)$")
LINK = re.compile(r"(?<!!)\[([^\]\n]+)\]\(\s*<?([^)\s>]+)>?[^)]*\)")
CODE = re.compile(r"`[^`\n]+`")
END = re.compile(r"""[.!?]["')\]*_]*(?=\s+["'(\[*_]*[A-Z0-9]|\s*$)""")
SYMBOL = re.compile(r"^[A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)*(?:\(\))?$")
# a file name such as `guns.toml` is no symbol
FILE = re.compile(r"^[\w-]+\.[a-z0-9]{1,5}$")
COMMIT = re.compile(r"\b[0-9a-f]{7,40}\b")
SCREENSHOT = re.compile(r"\.(?:png|jpe?g|webp|gif|avif)$", re.I)


def blocks(text):
    """The blocks of a page as (type, line, value): a heading holds (level, title), a fence (language, body), an item
    (ordered, text), a table its rows, an image its alternative text, a caption and a paragraph their text."""
    found, lines, number = [], text.split("\n"), 0
    while number < len(lines):
        line = lines[number]
        start = number + 1
        fence = FENCE.match(line)
        if fence:
            body = []
            number += 1
            while number < len(lines) and not re.fullmatch(re.escape(fence[1][0]) + "{%d,}" % len(fence[1]), lines[number].strip()):
                body.append(lines[number])
                number += 1
            found.append(("fence", start, (fence[2], "\n".join(body))))
            number += 1
            continue
        plain = re.sub(r"<!--.*?-->", "", line).strip()
        if not plain:
            if "<!--" in line and "-->" not in line:
                while number < len(lines) and "-->" not in lines[number]:
                    number += 1
            number += 1
            continue
        heading = HEADING.match(plain)
        if heading:
            found.append(("heading", start, (len(heading[1]), heading[2])))
            number += 1
            continue
        if plain.startswith("|"):
            rows = []
            while number < len(lines) and lines[number].strip().startswith("|"):
                rows.append(split_row(lines[number].strip()))
                number += 1
            found.append(("table", start, rows))
            continue
        item = ITEM.match(line)
        parts = [item[3] if item else plain]
        number += 1
        while number < len(lines) and lines[number].strip() and not IMAGE.match(parts[0]) and not (
                FENCE.match(lines[number]) or HEADING.match(lines[number].strip()) or lines[number].strip().startswith("|") or ITEM.match(lines[number])):
            parts.append(lines[number].strip())
            number += 1
        value = re.sub(r"\s*<!--.*?-->", "", " ".join(parts)).strip()
        if item:
            found.append(("item", start, (item[2] is not None, value, len(item[1]))))
        elif IMAGE.match(value):
            found.append(("image", start, (IMAGE.match(value)[1], value)))
        elif CAPTION.match(value):
            found.append(("caption", start, value))
        else:
            found.append(("paragraph", start, value))
    return found


def sentences(text):
    text = re.sub(r"^\*\*[^*]+\*\*\s*", "", text)
    text = re.sub(r"\b(e\.g|i\.e|etc|vs)\.", r"\1", LINK.sub(r"\1", CODE.sub("X", text)))
    return max(1, len(END.findall(text)))


def plan_rows(text):
    """The rows of the page plan: the page from the wiki root, its type and the questions that it answers."""
    return [(row["Page"].strip("`"), row["Type"], row["Questions"]) for row in read_table(text, "Pages", ["Page", "Type", "Questions"], PLAN)]


def settings(text):
    """The settings of the section Wiki of the project rules."""
    return {row["Setting"]: row["Value"] for row in read_table(text, "Wiki", ["Setting", "Value"], RULES)}


def terms(text):
    """The terms of the glossary in lower case. A cell can hold several names of one term, separated by commas."""
    found = set()
    for block_type, _, rows in blocks(text):
        if block_type == "table" and rows and rows[0][:1] == ["Term"]:
            found |= {name.strip().strip("`*").lower() for row in rows[2:] for name in row[0].split(",") if name.strip()}
    return found


def plan_errors(texts, rows, values):
    errors = []
    pages = [page for page, _, _ in rows]
    for page, page_type, questions in rows:
        if page_type not in PAGE_TYPES:
            errors.append(f"{PLAN}: {page} needs a type of {', '.join(PAGE_TYPES)} (D2417)")
        if page not in texts and page_type in ("overview", "glossary"):
            errors.append(f"{PLAN}: no page docs/wiki/{page}. The overview and the glossary come first (D2417)")
        group = page.split("/")[0] if "/" in page else ""
        if group in ("start", "working") and page_type not in ("how-to", "glossary"):
            errors.append(f"{PLAN}: {page} in {group} is a how-to page or the glossary (D2447)")
        if group and group not in ("start", "working") and page_type not in ("system", "interface"):
            errors.append(f"{PLAN}: {page} in {group} is a system page or an interface page (D2421)")
        if not questions.strip() and page_type not in ("overview", "glossary"):
            errors.append(f"{PLAN}: {page} names no question that the page answers (D2417)")
    errors += [f"{PLAN}: {page} has two rows (D2417)" for page in sorted({page for page in pages if pages.count(page) > 1})]
    errors += [f"docs/wiki/{name}: the page plan has no row for this page. Change the approved plan first (D2418)"
               for name in sorted(texts.keys() - set(pages)) if not name.rsplit("/", 1)[-1].startswith("_")]
    page_types = {page: page_type for page, page_type, _ in rows}
    if page_types.get("README.md") != "overview" or list(page_types.values()).count("overview") != 1:
        errors.append(f"{PLAN}: README.md is the one page of the type overview (D2407)")
    if page_types.get(GLOSSARY) != "glossary" or list(page_types.values()).count("glossary") != 1:
        errors.append(f"{PLAN}: {GLOSSARY} is the one page of the type glossary (D2419)")
    errors += [f"{RULES}: the section Wiki needs the setting {name} (D2418)" for name in SETTINGS if name not in values]
    budget = values.get("Page budget", "")
    if "Page budget" in values and not budget.isdigit():
        errors.append(f"{RULES}: the section Wiki needs a number for Page budget (D2418)")
    elif len(rows) > int(budget):
        errors.append(f"{PLAN}: {len(rows)} pages exceed the page budget of {budget} in {RULES} (D2418)")
    extra = {name.strip().strip("`") for name in values.get("Extra groups", "").split(",")} - {"", "none"}
    groups = [page.split("/")[0] for page in pages if "/" in page]
    for group in sorted(set(groups) - set(GROUPS)):
        if group not in extra:
            errors.append(f"{PLAN}: the group {group} needs an entry in Extra groups of {RULES} (D2402)")
        if groups.count(group) < MIN_GROUP:
            errors.append(f"{PLAN}: the group {group} has {groups.count(group)} pages, an own group needs {MIN_GROUP} (D2402)")
    side = [link.split("#")[0].split("?")[0].removeprefix("./").lstrip("/") for _, link in LINK.findall(texts.get("_sidebar.md", ""))]
    side = [link for link in side if link.endswith(".md") and "://" not in link]
    if "_sidebar.md" in texts and side != [page for page in pages if page in texts]:
        errors.append(f"docs/wiki/_sidebar.md: list the pages in the order of {PLAN} (D2408)")
    return errors


def figure_errors(name, found):
    """Each diagram and each image needs a caption in italics below it, an image also an alternative text, and a
    screenshot the commit of its capture."""
    errors = []
    for index, (block_type, line, value) in enumerate(found):
        figure = block_type == "image" or (block_type == "fence" and value[0] == "mermaid")
        if not figure:
            continue
        after = found[index + 1] if index + 1 < len(found) else ("", 0, "")
        if after[0] != "caption":
            errors.append(f"{name}:{line}: add a one-line caption in italics below the figure (D2426)")
        if block_type == "image":
            if not value[0].strip():
                errors.append(f"{name}:{line}: the image needs an alternative text (D2411)")
            target = re.search(r"\]\(\s*<?([^)\s>]+)", value[1])[1]
            if SCREENSHOT.search(target) and after[0] == "caption" and not COMMIT.search(after[2]):
                errors.append(f"{name}:{line}: the caption of a screenshot names the commit of its capture (D2411)")
    return errors


def text_errors(name, found, allowed):
    errors = []
    for block_type, line, value in found:
        text = value if block_type in ("paragraph", "caption") else value[1] if block_type == "item" else ""
        if block_type in ("paragraph", "item") and sentences(text) > MAX_SENTENCES:
            errors.append(f"{name}:{line}: {sentences(text)} sentences in one paragraph, the limit is {MAX_SENTENCES} (D2437)")
        if block_type == "heading":
            text = value[1]
        elif block_type == "table":
            text = " ".join(cell for row in value for cell in row)
        low = re.sub(r"\]\([^)]*\)", "]", text).lower()
        for word in PROCESS:
            if re.search(rf"(?<![\w/.-]){re.escape(word.lower())}", low) and word not in allowed and word.lower() not in allowed:
                errors.append(f"{name}:{line}: '{word}' is a word of the development process. List a product word in wiki_names (D2443)")
    return errors


def sections(found):
    """The blocks of each H2 section in the order of the page."""
    result, current = [], None
    for block in found:
        if block[0] == "heading" and block[2][0] == 2:
            current = (block[2][1], block[1], [])
            result.append(current)
        elif current:
            current[2].append(block)
    return result


def order_errors(name, found, wanted):
    titles = [title for title, _, _ in sections(found)]
    if titles == wanted:
        return []
    return [f"{name}: the H2 sections must be {', '.join(wanted)} in this order, found {', '.join(titles) or 'none'} (D2421)"]


def system_errors(name, found):
    errors, warnings = order_errors(name, found, SYSTEM), []
    parts = {title: (line, body) for title, line, body in sections(found)}
    if "How it works" in parts:
        line, body = parts["How it works"]
        if not body or body[0][0] != "fence" or body[0][2][0] != "mermaid":
            errors.append(f"{name}:{line}: start How it works with one overview Mermaid diagram (D2423)")
        topics, count, items = [], 0, 0
        for block_type, at, value in body:
            if block_type == "heading" and value[0] == 3:
                topics.append((value[1], at))
                count = 0
            elif block_type == "paragraph" and topics:
                count += 1
                if count == PARAGRAPHS + 1 and not topics[-1][0].startswith("Worked example"):
                    warnings.append(f"{name}:{topics[-1][1]}: the topic {topics[-1][0]} has more than {PARAGRAPHS} paragraphs (D2424)")
            if block_type == "item" and not value[0] and value[2] < 2:
                items += 1
                if items == MAX_ITEMS + 1:
                    errors.append(f"{name}:{at}: a list under How it works has max {MAX_ITEMS} items. Use prose or a table (D2438)")
            elif block_type != "item":
                items = 0
            elif value[0]:
                items = 0
        last = topics[-1] if topics else ("", line)
        steps = [block for block in body if block[1] > last[1] and block[0] == "item" and block[2][0]]
        if not last[0].startswith("Worked example") or not steps:
            errors.append(f"{name}:{last[1]}: end How it works with the topic 'Worked example: ...' as numbered steps (D2427)")
        plain = len([topic for topic in topics if not topic[0].startswith("Worked example")])
        if not TOPICS[0] <= plain <= TOPICS[1]:
            warnings.append(f"{name}:{line}: How it works has {plain} topics, the guidance is {TOPICS[0]} to {TOPICS[1]} (D2423)")
    if "Where the code is" in parts:
        errors += code_table_errors(name, parts["Where the code is"])
    symbols = set()
    for title, _, body in sections(found):
        if title != "Where the code is":
            for block_type, _, value in body:
                text = value if block_type == "paragraph" else value[1] if block_type == "item" else " ".join(cell for row in value for cell in row) if block_type == "table" else ""
                symbols |= {span.strip("`") for span in CODE.findall(text) if SYMBOL.match(span.strip("`")) and not FILE.match(span.strip("`"))}
    if len(symbols) > SYMBOLS:
        warnings.append(f"{name}: {len(symbols)} symbol names outside the code table, the guidance is about {SYMBOLS} (D2441)")
    return errors, warnings


def code_table_errors(name, part):
    line, body = part
    tables = [rows for block_type, _, rows in body if block_type == "table"]
    if not tables or tables[0][0] != ["Role", "Path"] or len(tables[0]) < 3:
        return [f"{name}:{line}: Where the code is holds one table with the header | Role | Path | (D2429)"]
    return []


def page_errors(name, text, page_type, allowed, glossary):
    """The errors and the warnings of one page of a type. `glossary` holds the terms, and is None without a glossary."""
    found = blocks(text)
    errors, warnings = [], []
    heads = [(line, value) for block, line, value in found if block == "heading"]
    if not heads or heads[0][1][0] != 1 or sum(1 for _, value in heads if value[0] == 1) != 1 or found[0][0] != "heading":
        errors.append(f"{name}: the page starts with its one H1 title (D2447)")
    errors += figure_errors(name, found) + text_errors(name, found, allowed)
    if page_type == "system":
        more, warnings = system_errors(name, found)
        errors += more
    elif page_type == "interface":
        errors += order_errors(name, found, INTERFACE)
        parts = {title: (line, body) for title, line, body in sections(found)}
        if "Where the code is" in parts:
            errors += code_table_errors(name, parts["Where the code is"])
    elif page_type == "how-to" and len(sections(found)) < 2:
        errors.append(f"{name}: a how-to page has one H2 section per task, two or more (D2433)")
    term_tables = [line for block, line, rows in found if block == "table" and rows and rows[0][:1] == ["Term"]]
    if page_type == "glossary":
        if not term_tables or any(len(rows[0]) != 2 or rows[0][1] != "Meaning" for block, _, rows in found if block == "table"):
            errors.append(f"{name}: the glossary holds its terms in tables with the header | Term | Meaning | (D2419)")
    else:
        errors += [f"{name}:{line}: move the term table to the glossary page and link each term there (D2419)" for line in term_tables]
        for label, target in LINK.findall(CODE.sub(lambda match: match[0].strip("`"), text)):
            if target.split("#")[0].split("?")[0].endswith("glossary.md") and glossary is not None:
                word = label.strip("*_ ").lower()
                if "glossary" not in word and not {word, word.removesuffix("s"), word.removesuffix("es"), word.removesuffix("ies") + "y"} & glossary:
                    errors.append(f"{name}: the glossary has no entry for the linked term '{label}' (D2420)")
    return errors, warnings


def check(texts, plan, rules, allowed=()):
    """The errors and the warnings of the pages of a wiki. `texts` maps each page from the wiki root to its text,
    `plan` is the text of the page plan and `rules` the text of the project rules, each None when the file is missing."""
    if plan is None:
        return [f"{PLAN}: missing page plan. Write it and have the user approve it before the pages (D2417)"], []
    try:
        rows = plan_rows(plan)
        values = settings(rules or "")
    except Fail as error:
        return [str(error)], []
    errors = plan_errors(texts, rows, values)
    warnings = [f"{PLAN}: {page} is planned and not written" for page, _, _ in rows if page not in texts]
    glossary = terms(texts[GLOSSARY]) if GLOSSARY in texts else None
    if "README.md" in texts and GLOSSARY not in [target.split("#")[0].lstrip("./") for _, target in LINK.findall(texts["README.md"])]:
        errors.append(f"docs/wiki/README.md: link the glossary page {GLOSSARY} (D2407)")
    for page, page_type, _ in rows:
        if page in texts and page_type in PAGE_TYPES:
            found, more = page_errors(f"docs/wiki/{page}", texts[page], page_type, set(allowed), glossary)
            errors += found
            warnings += more
    return errors, warnings


def wiki_check(allowed=()):
    """The check of the wiki folder of this repository."""
    from tools import build_wiki_bundle

    plan, rules = ROOT / PLAN, ROOT / RULES
    return check(build_wiki_bundle.pages(), read(plan) if plan.is_file() else None, read(rules) if rules.is_file() else None, allowed)


SAMPLE_PLAN = """# Wiki page plan

## Pages
| Page | Type | Questions |
|---|---|---|
| README.md | overview | |
| start/glossary.md | glossary | |
| start/setup.md | how-to | How do I reach the first result? |
| systems/orders.md | system | How does an order reach the kitchen? |
"""
SAMPLE_RULES = """## Wiki
| Setting | Value |
|---|---|
| Reader | A junior developer. |
| Extra groups | none |
| Long pages | none |
| Screenshot surfaces | none |
| Capture command | none |
| Page budget | 4 |
"""
SAMPLE_SYSTEM = """# Orders

## What it does
A guest sends an order. The kitchen sees it at once.

## How it works
```mermaid
sequenceDiagram
    Guest->>Kitchen: order
```

*An order goes from the guest to the kitchen.*

### Sending
The app sends the [order](../start/glossary.md) once. A second send would cook the meal twice.

### Worked example: one soup
1. The guest taps the soup.
2. The kitchen shows the soup.

## Invariants
- One order has one ticket. Two tickets cook the meal twice.

## Where the code is
| Role | Path |
|---|---|
| Sending | `src/orders.py` |

## How to change or extend it
**Add a dish.** Edit `menu.toml` and run `test_menu`.

## Gotchas
- A closed kitchen drops the order, because nobody reads the queue.
"""
SAMPLE_TEXTS = {
    "README.md": "# Wiki\n\nSee the [glossary](start/glossary.md).\n\n## Page map\n",
    "start/glossary.md": "# Glossary\n\n| Term | Meaning |\n|---|---|\n| Order, ticket | One meal request. |\n",
    "start/setup.md": "# Setup\n\n## Install\nRun `make`.\n\n## First run\nRun `make run`.\n",
    "systems/orders.md": SAMPLE_SYSTEM,
    "_sidebar.md": "- **Start**\n  - [Overview](/README.md)\n  - [Glossary](/start/glossary.md)\n  - [Setup](/start/setup.md)\n- **Systems**\n  - [Orders](/systems/orders.md)\n",
}


def selftest():
    def run(page=None, old="", new="", plan=SAMPLE_PLAN, rules=SAMPLE_RULES, allowed=(), extra=None, drop=None):
        texts = dict(SAMPLE_TEXTS, **(extra or {}))
        texts.pop(drop, None)
        if page:
            if old not in texts[page]:
                fail(f"wiki_check selftest: {old!r} is not in the sample {page}")
            texts[page] = texts[page].replace(old, new)
        return check(texts, plan, rules, allowed)

    def fails(part, **options):
        return any(part in error for error in run(**options)[0])

    def warns(part, **options):
        found = run(**options)
        return not found[0] and any(part in warning for warning in found[1])

    system = "systems/orders.md"
    long_paragraph = "The app sends the order once. One. Two. Three. Four."
    topics = "".join(f"### Topic {number}\nText.\n\n" for number in range(7))
    cases = {
        "the sample wiki passes": run() == ([], ["docs/wiki/systems/orders.md:6: How it works has 1 topics, the guidance is 3 to 6 (D2423)"]),
        "a missing plan fails": check(SAMPLE_TEXTS, None, SAMPLE_RULES)[0] != [],
        "a page without a plan row fails": fails("no row for this page", extra={"working/build.md": "# Build\n\n## A\n\n## B\n"}),
        "a planned page without a file warns": warns("working/x.md is planned and not written", plan=SAMPLE_PLAN + "| working/x.md | how-to | Q? |\n", rules=SAMPLE_RULES.replace("| 4 |", "| 5 |")),
        "a plan without the glossary page fails": fails("come first", extra={"systems/orders.md": SAMPLE_SYSTEM.replace("[order](../start/glossary.md)", "order")}, drop="start/glossary.md"),
        "a plan above the budget fails": fails("exceed the page budget", rules=SAMPLE_RULES.replace("| 4 |", "| 3 |")),
        "an unknown type fails": fails("needs a type", plan=SAMPLE_PLAN.replace("| how-to |", "| guide |")),
        "a row without a question fails": fails("names no question", plan=SAMPLE_PLAN.replace("How do I reach the first result?", "")),
        "a small own group fails": fails("an own group needs 3", plan=SAMPLE_PLAN.replace("systems/orders.md", "kitchen/orders.md"), extra={"kitchen/orders.md": SAMPLE_SYSTEM}),
        "a sidebar in another order fails": fails("in the order of", page="_sidebar.md", old="  - [Glossary](/start/glossary.md)\n", new=""),
        "a missing glossary link in the overview fails": fails("link the glossary page", page="README.md", old="[glossary](start/glossary.md)", new="glossary"),
        "a system page in another order fails": fails("H2 sections must be", page=system, old="## Invariants", new="## Rules"),
        "a system page without an overview diagram fails": fails("overview Mermaid diagram", page=system, old="## How it works\n", new="## How it works\nFirst a sentence.\n\n"),
        "a diagram without a caption fails": fails("caption in italics", page=system, old="*An order goes from the guest to the kitchen.*\n", new=""),
        "a paragraph of six sentences fails": fails("6 sentences in one paragraph", page=system, old="The app sends the [order](../start/glossary.md) once.", new=long_paragraph),
        "a list of six facts under How it works fails": fails("max 5 items", page=system, old="### Worked example", new="- a\n- b\n- c\n- d\n- e\n- f\n\n### Worked example"),
        "a missing worked example fails": fails("Worked example", page=system, old="### Worked example: one soup", new="### One soup"),
        "a code table with another header fails": fails("| Role | Path |", page=system, old="| Role | Path |", new="| File | Use |"),
        "a term table outside the glossary fails": fails("move the term table", page=system, old="## Invariants", new="| Term | Meaning |\n|---|---|\n| A | B |\n\n## Invariants"),
        "a glossary link without an entry fails": fails("no entry for the linked term 'stove'", page=system, old="[order]", new="[stove]"),
        "a plural of a term passes": not fails("no entry", page=system, old="[order]", new="[orders]"),
        "a process word fails": fails("'milestone' is a word", page=system, old="A second send", new="Since the last milestone a second send"),
        "a product word of wiki_names passes": not fails("'milestone' is a word", page=system, old="A second send", new="Since the last milestone a second send", allowed=["milestone"]),
        "a how-to page with one task fails": fails("two or more", page="start/setup.md", old="## First run\n", new=""),
        "an image without an alternative text fails": fails("alternative text", page=system, old="## Invariants", new="![](../assets/a.svg)\n\n*A view.*\n\n## Invariants"),
        "a screenshot without a commit fails": fails("names the commit", page=system, old="## Invariants", new="![The list](../assets/a.png)\n\n*The list.*\n\n## Invariants"),
        "a screenshot with a commit passes": not fails("names the commit", page=system, old="## Invariants", new="![The list](../assets/a.png)\n\n*The list at commit 1a2b3c4.*\n\n## Invariants"),
        "eight topics warn": warns("has 8 topics", page=system, old="### Sending", new=topics + "### Sending"),
        "four paragraphs in a topic warn": warns("more than 3 paragraphs", page=system, old="A second send would cook the meal twice.", new="A.\n\nB.\n\nC.\n\nD."),
        "many symbols warn": warns("17 symbol names", page=system, old="A second send would", new=" ".join(f"`name_{number}`" for number in range(16)) + " would"),
        "a caption on the line below its image passes": not fails("caption in italics", page=system, old="## Invariants", new="![The list](../assets/a.svg)\n_The list._\n\n## Invariants"),
        "a word that only holds a process word passes": not fails("word of the development process", page=system, old="A second send", new="The prefix step and [docs](https://example.org/milestone) of a second send"),
        "nested items count once": not fails("max 5 items", page=system, old="### Worked example", new="- a\n  - b\n  - c\n- d\n  - e\n  - f\n- g\n\n### Worked example"),
        "a fence inside a longer fence stays text": len(blocks("````\n```python\nx\n```\n````\n\nText.")) == 2,
        "a bold label is no sentence": sentences("**Add a dish.** Edit the menu. Run the test.") == 2,
        "a how-to page in systems fails": fails("is a system page or an interface page", plan=SAMPLE_PLAN.replace("| systems/orders.md | system |", "| systems/orders.md | how-to |")),
        "a missing setting fails": fails("needs the setting Reader", rules=SAMPLE_RULES.replace("| Reader | A junior developer. |\n", "")),
        "a plural in ies passes": not fails("no entry", page=system, old="[order]", new="[tickets]") and "enemy" in {"enemies".removesuffix("ies") + "y"},
        "abbreviations end no sentence": sentences("Use a table, e.g. for states. It is short (0.1 s) here.") == 2,
    }
    example = ROOT / EXAMPLE
    if example.is_file():
        found = page_errors(EXAMPLE, read(example), "system", set(), None)
        cases["the shipped example page passes as a system page"] = found == ([], [])
        if found != ([], []):
            print("\n".join(found[0] + found[1]))
    failed = [title for title, passed in cases.items() if not passed]
    if failed:
        fail("wiki_check selftest failed:\n" + "\n".join(failed))
    print(f"wiki_check selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    if len(args) in (2, 3) and args[0] == "page" and args[-1] in (*PAGE_TYPES, args[1]):
        errors, warnings = page_errors(args[1], read(Path(args[1])), args[2] if len(args) == 3 else "system", set(), None)
        print("\n".join([f"warning: {line}" for line in warnings] + errors) or "ok")
        return
    fail("usage: python -m tools.wiki_check selftest | page FILE [TYPE]. Without a type the page is a system page")


if __name__ == "__main__":
    main(run)
