"""
Dependency list tests.

requirements.txt is what the launchers, the Docker image and the desktop app
install, so test and lint tools must stay out of it, in requirements-dev.txt.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV_TOOLS = {"pytest", "pytest-asyncio", "httpx", "httpx2", "ruff"}


def requirements(name: str) -> dict[str, str]:
    """Package name -> version specifier for each requirement line of a file."""
    found = {}
    for line in (ROOT / name).read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = re.match(r"([A-Za-z0-9_.-]+)(\[[^\]]*\])?\s*(.*)", line)
        found[match.group(1).lower()] = match.group(3)
    return found


def test_runtime_requirements_leave_out_test_and_lint_tools():
    assert DEV_TOOLS.isdisjoint(requirements("requirements.txt"))


def test_dev_requirements_add_the_tools_to_the_runtime_ones():
    lines = (ROOT / "requirements-dev.txt").read_text().splitlines()
    first = next(line for line in lines if line.strip() and not line.startswith("#"))

    assert first == "-r requirements.txt"
    assert {"pytest", "ruff", "httpx2"} <= requirements("requirements-dev.txt").keys()


def test_anthropic_sdk_is_capped_below_the_next_major_version():
    assert requirements("requirements.txt")["anthropic"] == ">=2.17.0,<3"


def test_the_app_does_not_import_dev_only_packages():
    imported = set()
    for path in (ROOT / "backend").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                imported.add(node.module.split(".")[0])

    assert imported.isdisjoint({tool.replace("-", "_") for tool in DEV_TOOLS})
