"""``python -m app.reporting.check``: can this machine make PDF reports?

Exits 0 when Playwright's Chromium is installed and 1 when it is not, with the
command that installs it. ``dev.ps1`` and ``doctor.ps1`` run it: a module, not a
``-c`` one-liner, because Windows PowerShell 5.1 strips the quotes from a native
call's arguments and a probe with a string in it then fails on a machine that
is fine (START-HERE §6: a diagnostic that invents failures is worse than none).
"""

from __future__ import annotations

import sys

from app.reporting.renderer import chromium_executable

INSTALL = "python -m playwright install chromium"


def main() -> int:
    path = chromium_executable()
    if path is None:
        print(f"Chromium for PDF reports is not installed. Run, in the API's venv: {INSTALL}")
        return 1
    print(f"Chromium for PDF reports: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
