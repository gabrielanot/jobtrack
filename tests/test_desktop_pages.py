"""The desktop window check must recognise the pages of the real frontend."""

from html.parser import HTMLParser

from backend.app.config import FRONTEND_DIR
from backend.app.desktop import PAGE_SELECTOR


class PageCounter(HTMLParser):
    """Count the elements matching section.page[id^="page-"]."""

    def __init__(self):
        super().__init__()
        self.pages = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "section" and "page" in classes and attributes.get("id", "").startswith("page-"):
            self.pages.append(attributes["id"])


def test_the_window_check_finds_the_app_pages():
    assert PAGE_SELECTOR == 'section.page[id^="page-"]', "update PageCounter to match"

    counter = PageCounter()
    counter.feed((FRONTEND_DIR / "index.html").read_text(encoding="utf-8"))

    assert "page-dashboard" in counter.pages
    assert "page-jobs" in counter.pages
