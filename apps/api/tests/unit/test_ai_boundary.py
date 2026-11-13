"""The seam, checked statically: who may import what.

The swap test proves a new provider *works* with no change outside
``app/ai/``. These prove the code is *shaped* so that stays true — by reading
every import in the application, not by trusting a convention:

* nothing outside ``app/ai/`` imports a model library (backend invariant 4);
* nothing outside ``app/ai/`` imports a provider package — only the registry
  knows the mock exists, so nothing could come to depend on it being the mock;
* ``contracts.py`` and ``description.py`` import nothing but Pydantic, typing
  and ``labels.py``.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app"
AI = APP / "ai"

MODEL_LIBRARIES = frozenset({"torch", "transformers", "captum", "lime"})
PROVIDER_PACKAGES = ("app.ai.mock", "app.ai.mentalbert", "app.ai.bert")


def imports(path: Path) -> Iterator[str]:
    """Every module ``path`` imports, absolute, including deferred imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def modules(root: Path) -> list[Path]:
    return sorted(root.rglob("*.py"))


OUTSIDE_AI = [path for path in modules(APP) if AI not in path.parents]


def test_the_scan_actually_sees_the_application() -> None:
    """A boundary check over an empty file list passes forever."""
    assert len(OUTSIDE_AI) > 60
    assert any(path.name == "analysis_service.py" for path in OUTSIDE_AI)


@pytest.mark.parametrize("path", OUTSIDE_AI, ids=lambda p: str(p.relative_to(APP)))
def test_no_model_library_is_imported_outside_app_ai(path: Path) -> None:
    offending = {name for name in imports(path) if name.split(".")[0] in MODEL_LIBRARIES}
    assert not offending, f"{path} imports {offending}"


@pytest.mark.parametrize("path", OUTSIDE_AI, ids=lambda p: str(p.relative_to(APP)))
def test_no_provider_package_is_imported_outside_app_ai(path: Path) -> None:
    offending = {name for name in imports(path) if name.startswith(PROVIDER_PACKAGES)}
    assert not offending, f"{path} imports {offending}; ask the registry instead"


def test_only_the_registry_names_a_provider_inside_app_ai() -> None:
    importers = {
        path.relative_to(APP).as_posix()
        for path in modules(AI)
        if not path.is_relative_to(AI / "mock")
        and not path.is_relative_to(AI / "mentalbert")
        and not path.is_relative_to(AI / "bert")
        and any(name.startswith(PROVIDER_PACKAGES) for name in imports(path))
    }
    assert importers == {"ai/registry.py"}


def test_the_contract_depends_on_nothing_but_pydantic_typing_and_labels() -> None:
    allowed = {"__future__", "typing", "pydantic", "app.ai.labels"}
    assert set(imports(AI / "contracts.py")) <= allowed


def test_the_model_description_depends_on_nothing_but_pydantic_typing_and_labels() -> None:
    """Provider-neutral like the contract (ADR-080): the page reads it for any provider."""
    allowed = {"__future__", "typing", "pydantic", "app.ai.labels"}
    assert set(imports(AI / "description.py")) <= allowed
