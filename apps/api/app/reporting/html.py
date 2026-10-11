"""The report as HTML, before Chromium prints it (ADR-070).

**Autoescaping is on for everything**, and undefined names are errors. A report
prints what people typed — message text, reviewer notes, tag names, a
conversation title — and every one of those reaches the page through Jinja's
escaping. The renderer runs the page with JavaScript off and the network
blocked as well (``renderer.py``), and the page carries a Content Security
Policy that allows nothing but inline styles and ``data:`` fonts: three
independent layers, so no one of them is load-bearing alone.

**The typeface travels inside the page.** Geist, the web app's face, is
embedded as ``data:`` URIs (SIL Open Font License, ``fonts/OFL.txt``), so the
PDF looks the same on Raman's Windows machine, in the workspace and on Render,
whatever fonts each has installed, and no request ever leaves the page.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from importlib.resources import files
from typing import Final

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

from app.core.constants import APP_NAME, DECISION_SUPPORT_DISCLAIMER
from app.reporting import charts
from app.reporting.document import TOKEN_LEGEND, ConversationReport, PersonReport

#: The templates and the typeface are package resources, read through
#: ``importlib.resources`` and never as filesystem paths: backend invariant 5
#: keeps paths inside ``app/storage``.
_FONTS: Final = files("app.reporting") / "fonts"

#: Static weights, not the variable font: Chromium embeds a variable font as
#: Type 3 glyphs, which made a three-page report 300 KB and renders softly in
#: some viewers. Three static weights embed as ordinary outline fonts.
_WEIGHTS: Final = (
    ("Geist-Regular.woff2", 400),
    ("Geist-Medium.woff2", 500),
    ("Geist-SemiBold.woff2", 600),
)

#: Nothing may load: no script, no image, no request. Inline styles and the
#: embedded fonts are all a report is made of.
CONTENT_SECURITY_POLICY: Final = (
    "default-src 'none'; style-src 'unsafe-inline'; font-src data:; img-src data:"
)


@lru_cache(maxsize=1)
def _environment() -> Environment:
    environment = Environment(
        loader=PackageLoader("app.reporting", "templates"),
        autoescape=select_autoescape(enabled_extensions=("html", "j2"), default=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    environment.globals.update(
        app_name=APP_NAME,
        disclaimer=DECISION_SUPPORT_DISCLAIMER,
        token_legend=TOKEN_LEGEND,
        risk_ink=charts.RISK_INK,
        csp=CONTENT_SECURITY_POLICY,
    )
    return environment


@lru_cache(maxsize=1)
def font_faces() -> Markup:
    """``@font-face`` rules for the embedded typeface, built once per process."""
    faces = []
    for file, weight in _WEIGHTS:
        data = base64.b64encode((_FONTS / file).read_bytes()).decode("ascii")
        faces.append(
            f"@font-face{{font-family:'Geist';font-style:normal;font-weight:{weight};"
            f"font-display:block;src:url(data:font/woff2;base64,{data}) format('woff2');}}"
        )
    return Markup("".join(faces))  # noqa: S704 - built from our own font files only


def render_report(report: ConversationReport | PersonReport) -> str:
    """The whole report as one self-contained HTML document."""
    template = _environment().get_template("report.html.j2")
    if isinstance(report, ConversationReport):
        figures = {
            "risk": charts.risk_by_message(report.risk_points, label=report.risk_caption),
            "emotions": charts.emotion_bars(report.emotions, label=report.emotion_caption),
        }
    else:
        figures = {
            "columns": charts.risk_columns(report.columns, label=report.columns_caption),
            "emotions": charts.emotion_bars(report.emotions, label=report.emotion_caption),
        }
    return template.render(report=report, figures=figures, font_faces=font_faces())


def render_header(report: ConversationReport | PersonReport) -> str:
    """Chromium's running header: what the report is, on every page.

    Rendered by Chromium apart from the page, so it carries its own copy of the
    typeface (one weight) or it would fall back to a system font.
    """
    return (
        _environment()
        .get_template("header.html.j2")
        .render(report=report, font_faces=_running_face())
    )


def render_footer(report: ConversationReport | PersonReport) -> str:
    """Chromium's running footer: the disclaimer, the reference and the page (§11)."""
    return (
        _environment()
        .get_template("footer.html.j2")
        .render(report=report, font_faces=_running_face())
    )


@lru_cache(maxsize=1)
def _running_face() -> Markup:
    data = base64.b64encode((_FONTS / "Geist-Regular.woff2").read_bytes()).decode("ascii")
    return Markup(  # noqa: S704 - built from our own font file only
        "@font-face{font-family:'Geist';font-weight:400;"
        f"src:url(data:font/woff2;base64,{data}) format('woff2');}}"
    )
