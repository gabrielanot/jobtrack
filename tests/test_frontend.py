"""
Frontend logic tests.

app.js is plain JavaScript with no build step, so these run it in Node with
a minimal stand-in for the page: just enough to check what the AI status
code shows. Skipped where Node is not installed.
"""

import json
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from backend.app.config import FRONTEND_DIR

NODE = shutil.which("node")

# Loads app.js into a sandbox whose document hands out stand-in elements by
# selector, runs the test's code there, and prints what it returns as JSON.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const [appPath, testCode] = process.argv.slice(1);

function element(html = '') {
    return { hidden: false, disabled: false, dataset: {}, innerHTML: html,
             get textContent() { return this.innerHTML; },
             set textContent(text) { this.innerHTML = text; } };
}
const elements = {};
const document = {
    addEventListener() {},
    querySelector(selector) { return (elements[selector] ||= [element()])[0]; },
    querySelectorAll(selector) { return elements[selector] || []; },
};
const context = vm.createContext({ document, elements, element, console });
vm.runInContext(fs.readFileSync(appPath, 'utf8'), context);
const result = vm.runInContext(`(() => { ${testCode} })()`, context);
process.stdout.write(JSON.stringify(result));
"""

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

MODEL_PROBLEM = (
    "The AI features are off because ANTHROPIC_MODEL is set to 'foo', which JobTrack does "
    "not support. Set ANTHROPIC_MODEL to one of claude-opus-5-5, ..."
)
BANNER = "<strong>The AI features are off.</strong> Add your Anthropic API key in Settings."


def run(code: str):
    result = subprocess.run(
        [NODE, "-e", HARNESS, str(FRONTEND_DIR / "app.js"), code],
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


# ---------- Banners and hints (R1) ----------


def availability(enabled, code, problem) -> dict:
    """Run setAiAvailability on a banner and the import hint, and return their text."""
    return run(
        f"""
        const banner = element({json.dumps(BANNER)});
        const hint = element('To fill in a job, turn on the AI in <a>Settings</a>.');
        hint.dataset.aiProblemSuffix = ' You can type the details below.';
        elements['[data-ai-problem]'] = [banner, hint];
        setAiAvailability({json.dumps(enabled)}, {json.dumps(code)}, {json.dumps(problem)});
        const shown = {{ banner: banner.innerHTML, hint: hint.innerHTML }};
        setAiAvailability(false, 'no_key', 'AI features are not set up yet.');
        shown.bannerAfterwards = banner.innerHTML;
        shown.hintAfterwards = hint.innerHTML;
        return shown;
        """
    )


def test_banners_and_hints_show_an_unsupported_model():
    shown = availability(False, "unsupported_model", MODEL_PROBLEM)

    assert shown["banner"] == MODEL_PROBLEM
    assert shown["hint"] == f"{MODEL_PROBLEM} You can type the details below."
    # Once the problem is only the key again, the page's own wording comes back.
    assert shown["bannerAfterwards"] == BANNER
    assert shown["hintAfterwards"] == "To fill in a job, turn on the AI in <a>Settings</a>."


def test_banners_keep_their_wording_for_a_missing_key():
    shown = availability(False, "no_key", "AI features are not set up yet. Add your key.")

    assert shown["banner"] == BANNER


def test_every_ai_off_message_in_the_page_can_show_the_reason():
    class Finder(HTMLParser):
        def __init__(self):
            super().__init__()
            self.found = []

        def handle_starttag(self, tag, attrs):
            attributes = dict(attrs)
            if "data-ai-problem" in attributes:
                self.found.append(attributes.get("id") or tag)

    finder = Finder()
    finder.feed((FRONTEND_DIR / "index.html").read_text(encoding="utf-8"))

    # The two page banners (resume match, cover letter) and the job import hint.
    assert finder.found == ["p", "p", "job-import-off"]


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
