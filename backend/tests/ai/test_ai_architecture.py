"""Architecture rules from CLAUDE.md, checked automatically.

1. Only app/ai/llm.py imports a model SDK.
2. No model name is hardcoded: names come from configuration.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"
SDK_ROOTS = {
    "google",
    "vertexai",
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
    "ollama",
    "litellm",
}
MODEL_NAME = re.compile(r"\b(gemini|gpt|claude|llama|mistral)[-_ ]?[0-9a-z.\-]*\d", re.IGNORECASE)


def _py_files():
    return [p for p in APP.rglob("*.py")]


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def test_only_the_gateway_imports_a_model_sdk():
    offenders = []
    for p in _py_files():
        if p.name == "llm.py" and p.parent.name == "ai":
            continue
        for mod in _imports(p):
            if mod.split(".")[0] in SDK_ROOTS:
                offenders.append(f"{p.relative_to(APP)} imports {mod}")
    assert not offenders, "Only app/ai/llm.py may import a model SDK:\n" + "\n".join(offenders)


def test_no_model_names_are_hardcoded_in_app_code():
    offenders = []
    for p in _py_files():
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if MODEL_NAME.search(code):
                offenders.append(f"{p.relative_to(APP)}:{n}: {line.strip()}")
    assert not offenders, "Model names must come from env config:\n" + "\n".join(offenders)


def test_the_sdk_is_imported_lazily_so_tests_and_ci_do_not_need_credentials():
    src = (APP / "ai" / "llm.py").read_text(encoding="utf-8")
    top_level = [ln for ln in src.splitlines() if ln.startswith(("import ", "from "))]
    assert not [ln for ln in top_level if "google" in ln]
