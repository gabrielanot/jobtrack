"""
Frontend logic tests.

app.js is plain JavaScript with no build step, so these run it in Node with
a minimal stand-in for the page: just enough to check what the AI status
code shows. The AI-off messages are built from the real index.html, so the
tests also cover the markup. Where Node is not installed they are skipped,
except in CI (the CI variable is set), where that is a failure: CI must run them.
"""

import json
import os
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from backend.app.config import FRONTEND_DIR

NODE = shutil.which("node")

# Loads app.js into a sandbox whose document hands out stand-in elements by
# selector, runs the test's code there, and prints what it returns as JSON.
# build() turns a tree parsed from index.html into stand-in elements that
# support querySelector('[data-...]') and textContent; writing innerHTML
# throws, since server text must never be parsed as markup.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const [appPath, testCode] = process.argv.slice(1);

function element(text = '') {
    return { hidden: false, disabled: false, dataset: {}, textContent: text };
}

function build(node) {
    if (typeof node === 'string') return node;
    const built = {
        tag: node.tag,
        attrs: node.attrs,
        hidden: 'hidden' in node.attrs,
        dataset: {},
        children: node.children.map(build),
        get textContent() {
            return this.children.map(c => typeof c === 'string' ? c : c.textContent).join('');
        },
        set textContent(text) { this.children = [text]; },
        get innerHTML() { throw new Error('innerHTML read'); },
        set innerHTML(html) { throw new Error('innerHTML written'); },
        querySelector(selector) {
            const name = selector.slice(1, -1);  // '[data-x]' -> 'data-x'
            for (const child of this.children) {
                if (typeof child === 'string') continue;
                if (name in child.attrs) return child;
                const found = child.querySelector(selector);
                if (found) return found;
            }
            return null;
        },
    };
    return built;
}

// What a reader sees: hidden parts left out, links as [text](href).
function visible(node) {
    if (typeof node === 'string') return node;
    if (node.hidden) return '';
    const text = node.children.map(visible).join('');
    return node.tag === 'a' ? `[${text}](${node.attrs.href})` : text;
}

const elements = {};
const document = {
    addEventListener() {},
    querySelector(selector) { return (elements[selector] ||= [element()])[0]; },
    querySelectorAll(selector) { return elements[selector] || []; },
};
const context = vm.createContext({ document, elements, element, build, visible, console });
vm.runInContext(fs.readFileSync(appPath, 'utf8'), context);
const result = vm.runInContext(`(() => { ${testCode} })()`, context);
process.stdout.write(JSON.stringify(result));
"""


def when_node_is_missing(environ) -> str:
    """What a test that needs Node does without it: "fail" in CI, else "skip"."""
    in_ci = environ.get("CI", "").strip().lower() in {"true", "1", "yes"}
    return "fail" if in_ci else "skip"


def require_node() -> str:
    if NODE is None:
        message = "Node.js is not installed; the frontend tests need it"
        if when_node_is_missing(os.environ) == "fail":
            pytest.fail(f"{message} (and CI must run them)")
        pytest.skip(message)
    return NODE


MODEL_PROBLEM = (
    "The AI features are off because ANTHROPIC_MODEL is set to 'foo', which JobTrack does "
    "not support. Set ANTHROPIC_MODEL to one of claude-opus-5-5, ..."
)
BANNER = "The AI features are off. Add your Anthropic API key in Settings to use this page."
IMPORT_HINT = (
    "To fill in a job from its link, turn on the AI features in [Settings](#/settings). "
    "You can type the details below."
)


def run(code: str):
    result = subprocess.run(
        [require_node(), "-e", HARNESS, str(FRONTEND_DIR / "app.js"), code],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def saved(ai, verified=True):
    return run(f"return keySavedToast({json.dumps({'verified': verified, 'ai': ai})});")


# ---------- Saving a key (B1) ----------


def test_saving_a_key_that_turns_the_ai_on_says_so():
    assert saved({"configured": True, "problem": None}) == {
        "message": "Key saved. The AI features are on.",
        "type": "success",
    }


def test_saving_a_key_that_could_not_be_checked_says_so():
    toast = saved({"configured": True, "problem": None}, verified=False)

    assert toast["type"] == "info"
    assert "couldn't be reached" in toast["message"]


def test_saving_a_key_while_the_model_is_unsupported_says_the_ai_is_still_off():
    toast = saved({"configured": False, "problem": MODEL_PROBLEM})

    assert toast == {
        "message": f"Key saved, but the AI features are still off. {MODEL_PROBLEM}",
        "type": "error",
    }


# ---------- Banners and hints (R1, N5) ----------


class AiOffMessages(HTMLParser):
    """The elements of index.html marked data-ai-off, as trees of tags, attributes and text."""

    VOID = frozenset({"input", "br", "img", "use", "meta", "link"})

    def __init__(self):
        super().__init__()
        self.found = []
        self._open = []

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        node = {"tag": tag, "attrs": dict(attrs), "children": []}
        if self._open:
            self._open[-1]["children"].append(node)
        elif "data-ai-off" in node["attrs"]:
            self.found.append(node)
        else:
            return
        self._open.append(node)

    def handle_endtag(self, tag):
        if self._open and self._open[-1]["tag"] == tag:
            self._open.pop()

    def handle_data(self, data):
        if self._open:
            self._open[-1]["children"].append(data)


def ai_off_messages():
    parser = AiOffMessages()
    parser.feed((FRONTEND_DIR / "index.html").read_text(encoding="utf-8"))
    return parser.found


def shown_after(*calls) -> list[list[str]]:
    """
    What each AI-off message of index.html shows after each setAiAvailability call.

    Every message is shown as if it were visible itself (its own hidden flag
    is the page's business), so only the parts inside it count.
    """
    script = f"""
        const messages = {json.dumps(ai_off_messages())}.map(build);
        messages.forEach(message => {{ message.hidden = false; }});
        elements['[data-ai-off]'] = messages;
        return {json.dumps(calls)}.map(args => {{
            setAiAvailability(...args);
            return messages.map(message => {{ message.hidden = false; return visible(message); }});
        }});
    """
    return run(script)


def test_every_ai_off_message_in_the_page_is_marked():
    # The two page banners (resume match, cover letter) and the job import hint.
    ids = [message["attrs"].get("id") for message in ai_off_messages()]

    assert ids == [None, None, "job-import-off"]


def test_banners_and_the_import_hint_show_an_unsupported_model_and_keep_their_links():
    (shown,) = shown_after([False, "unsupported_model", MODEL_PROBLEM])

    assert shown == [
        MODEL_PROBLEM,
        MODEL_PROBLEM,
        f"{MODEL_PROBLEM} See [Settings](#/settings). You can type the details below.",
    ]


def test_banners_and_the_import_hint_keep_their_wording_for_a_missing_key():
    # Also after a model problem was shown: the page's own wording comes back.
    for shown in shown_after(
        [False, "unsupported_model", MODEL_PROBLEM],
        [False, "no_key", "AI features are not set up yet. Add your key."],
        [True, None, None],
    )[1:]:
        assert shown == [BANNER, BANNER, IMPORT_HINT]


def test_server_text_is_never_parsed_as_markup():
    (shown,) = shown_after([False, "unsupported_model", "<a href='https://evil.example'>x</a>"])

    assert shown[0] == "<a href='https://evil.example'>x</a>"


# ---------- Settings page ----------


@pytest.mark.parametrize(
    ("code", "problem", "expected"),
    [
        ("unsupported_model", MODEL_PROBLEM, MODEL_PROBLEM),
        ("no_key", "AI features are not set up yet.", "The AI features are off"),
        (None, None, "The AI features are on"),
    ],
)
def test_settings_page_says_why_the_ai_is_off(code, problem, expected):
    ai = {"configured": code is None, "problem": problem, "problem_code": code, "source": None}

    shown = run(
        f"renderSettings({json.dumps({'ai': ai, 'data_folder': '/data'})});"
        "return document.querySelector('#settings-ai-text').textContent;"
    )

    assert shown == expected


# ---------- Running these tests ----------


@pytest.mark.parametrize("value", ["true", "TRUE", "True", "1", "yes", "Yes"])
def test_missing_node_fails_in_ci(value):
    assert when_node_is_missing({"CI": value}) == "fail"


@pytest.mark.parametrize("value", [None, "", "false", "FALSE", "0", "no", "off"])
def test_missing_node_is_skipped_outside_ci(value):
    environ = {} if value is None else {"CI": value}
    assert when_node_is_missing(environ) == "skip"
