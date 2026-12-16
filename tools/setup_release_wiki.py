import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from tools._lib import MILESTONES, fail, main, write, write_bytes
from tools.build_wiki_bundle import LIBRARIES, PARSER, WIKI, pages_text


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def fixture(root):
    texts = {
        "README.md": "# Overview\n\n[Guide](nested/guide.md)\n",
        "_sidebar.md": "- [Overview](/README.md)\n- [Guide](/nested/guide.md)\n- [Cards](/nested/read%20card.v1.md)\n",
        "nested/guide.md": (
            "# Guide\n\n[Back](../README.md#overview) [Sibling](read%20card.v1.md#_2-steps-1) [Here](#retry) [Picture](../assets/time.svg)\n\n"
            "![Clock at zero][clock]\n\n[clock]: ../assets/time.svg\n\nThe clock starts on release. Holding pauses it.\n\n"
            '<div style="height:100vh"></div>\n\n## Retry\n\nRelease again.\n\n<div style="height:100vh"></div>\n'
        ),
        "nested/read card.v1.md": '# Cards\n\n## 2 steps\n\nHold.\n\n<div style="height:100vh"></div>\n\n## 2 steps\n\nRelease.\n\n<div style="height:100vh"></div>\n',
    }
    for name, value in texts.items():
        write(root / name, value)
    write(root / "assets/pages.js", pages_text(texts))
    write(root / "assets/time.svg", '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="120" viewBox="0 0 800 120"><text x="12" y="80" font-size="64">0 s</text></svg>')
    for name in (*LIBRARIES, "theme.css", "offline.js"):
        write_bytes(root / "assets" / name, (PARSER if name == PARSER.name else WIKI / "assets" / name).read_bytes())
    write_bytes(root / "index.html", (WIKI / "index.html").read_bytes())


def exercise(browser, base, width):
    from playwright.sync_api import expect

    page = browser.new_page(viewport={"width": width, "height": 820})
    page.set_default_timeout(5000)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
    article = page.locator(".markdown-section")
    for label, title, heading in [("Back", "Overview", "overview"), ("Sibling", "Cards", "_2-steps-1"), ("Here", "Guide", "retry"), ("Picture", "", "")]:
        page.goto("about:blank")
        page.goto(base + "index.html#/nested/guide", wait_until="domcontentloaded")
        article.get_by_text("The clock starts", exact=False).wait_for()
        image = article.get_by_alt_text("Clock at zero")
        page.wait_for_function("() => document.querySelector('.markdown-section img')?.naturalWidth === 800")
        if image.evaluate("el => el.width <= 0 || el.getBoundingClientRect().right > innerWidth"):
            fail(f"{page.url}: figure does not fit at {width}")
        article.get_by_role("link", name=label, exact=True).click()
        for fresh in (False, True):
            if fresh:
                destination = page.url
                page.goto("about:blank")
                page.goto(destination, wait_until="domcontentloaded")
            if heading:
                article.locator("h1").get_by_text(title, exact=True).wait_for()
                page.wait_for_url("**?id=" + heading)
                expect(article.locator("#" + heading)).to_be_in_viewport()
            else:
                page.locator("svg text", has_text="0 s").wait_for()
    page.close()
    print(f"wiki viewer ok at {width} px over {base.split(':')[0]}")


def run(args):
    if args:
        fail("usage: python -m tools.setup_release_wiki")
    from playwright.sync_api import sync_playwright

    folder = MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp, sync_playwright() as playwright:
        root = Path(temp)
        fixture(root)
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=temp)) as server:
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                for base in (root.as_uri() + "/", f"http://127.0.0.1:{server.server_port}/"):
                    for width in (1280, 390):
                        exercise(browser, base, width)
            finally:
                server.shutdown()
                worker.join()
                browser.close()


if __name__ == "__main__":
    main(run)
