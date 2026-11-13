"""The report's seams, checked by reading every import (backend invariant 18).

* Only ``app/reporting/renderer.py`` imports Playwright: the browser is one
  replaceable module (ADR-017, ADR-070).
* Only ``app/reporting/html.py`` imports Jinja2: everything a report says is
  decided in ``document.py`` before any markup exists (ADR-068).
* Nothing in ``app/reporting`` imports SQLAlchemy or a repository: a report
  takes its figures from the services and reads nothing itself (ADR-054).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.reporting import check
from tests.unit.test_ai_boundary import APP, imports, modules

ALL = modules(APP)
REPORTING = [path for path in ALL if path.parent.name == "reporting"]


def test_the_scan_sees_the_reporting_package() -> None:
    assert {p.name for p in REPORTING} >= {"renderer.py", "html.py", "document.py", "charts.py"}


@pytest.mark.parametrize(
    ("library", "allowed"), [("playwright", "renderer.py"), ("jinja2", "html.py")]
)
def test_one_module_imports_each_library(library: str, allowed: str) -> None:
    importers = sorted(
        path.relative_to(APP).as_posix()
        for path in ALL
        if any(name.split(".")[0] == library for name in imports(path))
    )
    assert importers == [f"reporting/{allowed}"]


@pytest.mark.parametrize("path", REPORTING, ids=lambda p: p.name)
def test_reporting_reads_nothing_itself(path: Path) -> None:
    offending = {
        name
        for name in imports(path)
        if name.startswith(("sqlalchemy", "app.repositories."))
        and name != "app.repositories.protocols"
    }
    assert not offending, f"{path} imports {offending}"


def test_the_check_says_how_to_install_the_browser(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(check, "chromium_executable", lambda: None)
    assert check.main() == 1
    assert "python -m playwright install chromium" in capsys.readouterr().out

    monkeypatch.setattr(check, "chromium_executable", lambda: "/browsers/chrome")
    assert check.main() == 0
    assert "/browsers/chrome" in capsys.readouterr().out
