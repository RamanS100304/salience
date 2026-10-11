"""What a report says (M7, ADR-063, ADR-068): the clinical rules, decided in Python."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from html import escape

import pytest

from app.reporting import formatting as fmt
from app.reporting.document import (
    EMOTION_UNCERTAIN_BELOW,
    Provenance,
    Reader,
    conversation_report,
    finding_of,
    peak_is_uncertain,
    person_report,
    segments_of,
    steps,
)
from app.reporting.html import CONTENT_SECURITY_POLICY, render_footer, render_header, render_report
from app.repositories.protocols import ModelUseRow
from app.schemas.analytics import SessionAnalyticsRow
from tests.factories.report_builders import (
    START,
    message,
    person_figures,
    session_figures,
    session_row,
    trend_point,
)

DASH = "\N{EN DASH}"
READER = Reader(name="Rita Researcher", zone="Asia/Kolkata", threshold=0.7)
PROVENANCE = Provenance(
    report_id=uuid.UUID("01a12b80-ce5c-709a-950b-9351bdba6da6"),
    generated_at=datetime(2026, 10, 11, 15, 10, tzinfo=UTC),
    models=(ModelUseRow("mock-distress 1.0", "mock-emotion 1.0", "mock-explainer 1.0", 4),),
)


def conversation_rows() -> list:  # type: ignore[type-arg]
    return [
        message(
            1,
            "I feel hopeless again.",
            risk="High",
            risk_confidence=0.63,
            tokens=[("hopeless", "risk_driver")],
        ),
        message(2, "Thank you for telling me.", speaker="COUNSELOR"),
        message(
            3,
            "I'm a burden and alone.",
            risk="High",
            risk_confidence=0.98,
            emotion_confidence=0.4,
            tokens=[("burden", "risk_driver"), ("alone", "risk_driver")],
        ),
        message(4, "What helped?", speaker="COUNSELOR"),
        message(
            5,
            "Nothing <b>helps</b> & it's late.",
            risk="High",
            risk_confidence=0.91,
            notes=["<script>alert(1)</script> Safety plan agreed."],
            tags=["Escalation"],
        ),
        message(6, "Not yet analysed.", speaker="SUBJECT"),
    ]


# ------------------------------------------------------------------ rules --
class TestFinding:
    def test_risk_below_the_threshold_is_uncertain_and_a_high_is_then_not_counted(self) -> None:
        finding = finding_of(message(1, "x", risk="High", risk_confidence=0.69), 0.7)
        assert finding is not None
        assert finding.risk_uncertain and finding.uncounted_high and not finding.high_risk

    def test_at_the_threshold_a_high_counts(self) -> None:
        finding = finding_of(message(1, "x", risk="High", risk_confidence=0.7), 0.7)
        assert finding is not None
        assert finding.high_risk and not finding.risk_uncertain

    def test_an_uncertain_medium_is_marked_but_is_no_uncounted_high(self) -> None:
        finding = finding_of(message(1, "x", risk="Medium", risk_confidence=0.5), 0.7)
        assert finding is not None
        assert finding.risk_uncertain and not finding.uncounted_high

    @pytest.mark.parametrize(
        ("confidence", "uncertain"), [(EMOTION_UNCERTAIN_BELOW - 0.01, True), (0.5, False)]
    )
    def test_emotion_is_uncertain_below_one_half(self, confidence: float, uncertain: bool) -> None:
        finding = finding_of(message(1, "x", risk="Low", emotion_confidence=confidence), 0.7)
        assert finding is not None
        assert finding.emotion_uncertain is uncertain

    def test_the_thresholds_match_the_web_app(self) -> None:
        """``certainty.ts`` is the other language's copy of these two lines."""
        from pathlib import Path  # noqa: PLC0415

        source = (
            Path(__file__).resolve().parents[3] / "web/src/features/analysis/certainty.ts"
        ).read_text(encoding="utf-8")
        assert f"EMOTION_UNCERTAIN_BELOW = {EMOTION_UNCERTAIN_BELOW}" in source

    def test_an_unanalysed_message_has_no_finding(self) -> None:
        assert finding_of(message(1, "x"), 0.7) is None


def row(title: str, peak: str | None, high_risk: int, day: int) -> SessionAnalyticsRow:
    return SessionAnalyticsRow.model_validate(
        session_row(
            uuid.uuid4(), title, START + timedelta(days=day), peak=peak, high_risk=high_risk
        )
    )


class TestTimeline:
    def test_a_high_peak_with_nothing_counted_is_uncertain(self) -> None:
        assert peak_is_uncertain(row("a", "High", 0, 0))
        assert not peak_is_uncertain(row("b", "High", 1, 0))
        assert not peak_is_uncertain(row("c", "Medium", 0, 0))

    def test_each_conversation_is_compared_with_the_one_before(self) -> None:
        rows = [
            row("a", "Low", 0, 0),
            row("b", "High", 1, 1),
            row("c", None, 0, 2),
            row("d", "High", 0, 3),
            row("e", "Medium", 0, 4),
        ]
        assert steps(rows) == [None, "higher", None, None, "lower"]


class TestSegments:
    def test_they_reproduce_the_message_exactly(self) -> None:
        text = "I feel trapped and exhausted, so tired of being tired."
        tokens = [("trapped", "risk_driver"), ("tired", "emotion_driver"), ("tired", "protective")]
        segments, unplaced = segments_of(text, tokens)
        assert "".join(s.text for s in segments) == text
        assert [s.text for s in segments if s.kind] == ["trapped", "tired", "tired"]
        assert unplaced == ()

    def test_a_repeated_word_goes_to_the_occurrence_its_token_was_listed_against(self) -> None:
        segments, _ = segments_of("tired, so tired", [("tired", "risk_driver")])
        assert [(s.text, s.kind) for s in segments] == [
            ("tired", "risk_driver"),
            (", so tired", None),
        ]

    def test_a_word_no_longer_in_the_edited_message_is_reported(self) -> None:
        segments, unplaced = segments_of("I feel fine now.", [("trapped", "risk_driver")])
        assert unplaced == ("trapped",)
        assert [s.kind for s in segments] == [None]


# ---------------------------------------------------------- conversation --
class TestConversationReport:
    def build(self):  # type: ignore[no-untyped-def]
        rows = conversation_rows()
        return conversation_report(
            session_figures(rows, reviewed=[5]), rows, reader=READER, provenance=PROVENANCE
        )

    def test_the_cover_names_the_zone_the_reader_and_the_models(self) -> None:
        cover = self.build().cover
        facts = {f.label: f.value for f in cover.facts}
        assert facts["Times shown in"] == "Asia/Kolkata (UTC+05:30)"
        assert facts["Prepared for"] == "Rita Researcher"
        assert facts["Reference"] == cover.reference == "01a12b80ce5c"
        assert "mock-distress 1.0" in cover.models[0]

    def test_times_are_drawn_in_the_reports_zone(self) -> None:
        report = self.build()
        assert report.messages[0].when == "22:43"  # 17:13 UTC
        assert {f.label: f.value for f in report.facts}["When"] == "Mon 21 Sept 2026, 22:40"

    def test_flagged_and_reviewed_come_from_the_figures(self) -> None:
        by_number = {m.number: m for m in self.build().messages}
        assert by_number[3].flagged and by_number[3].reviewed is False
        assert by_number[5].flagged and by_number[5].reviewed is True
        # The uncertain High is not in the figures' flagged list, so not flagged here.
        assert not by_number[1].flagged and by_number[1].finding.uncounted_high  # type: ignore[union-attr]

    def test_a_counsellor_message_has_no_finding_and_an_unanalysed_one_says_so(self) -> None:
        by_number = {m.number: m for m in self.build().messages}
        assert by_number[2].finding is None and not by_number[2].awaiting_analysis
        assert by_number[6].awaiting_analysis

    def test_the_chart_marks_the_uncertain_rating_hollow(self) -> None:
        points = self.build().risk_points
        assert [(p.number, p.uncertain) for p in points] == [(1, True), (3, False), (5, False)]
        assert "High 3 (1 uncertain)" in self.build().risk_caption


# ----------------------------------------------------------------- person --
class TestPersonReport:
    def test_the_timeline_is_newest_first_with_its_comparisons_and_summaries(self) -> None:
        first, second = uuid.uuid4(), uuid.uuid4()
        figures = person_figures(
            sessions=[
                session_row(first, "First", START, peak="Low", high_risk=0),
                session_row(second, "Later", START + timedelta(days=7), peak="High", high_risk=0),
            ]
        )
        report = person_report(
            figures, [], {second: "Later summary."}, reader=READER, provenance=PROVENANCE
        )
        later, earlier = report.conversations
        assert (later.title, later.peak, later.step, later.summary) == (
            "Later",
            "Reached High · uncertain",
            "Higher than the conversation before",
            "Later summary.",
        )
        assert earlier.step is None and earlier.summary is None
        assert report.summaries_omitted == 1

    def test_overlapping_windows_merge_and_print_no_message_twice(self) -> None:
        rows = conversation_rows()
        a, b = rows[2], rows[4]  # messages 3 and 5 share message 4 as context
        report = person_report(
            person_figures(high_risk=2, flagged_ids=[a.message_id, b.message_id]),
            [((rows[1],), a, (rows[3],)), ((rows[3],), b, (rows[5],))],
            {},
            reader=READER,
            provenance=PROVENANCE,
        )
        (run,) = report.flagged
        assert [m.number for m in run.messages] == [2, 3, 4, 5, 6]
        assert [m.number for m in run.messages if m.flagged] == [3, 5]
        assert {m.number: m.reviewed for m in run.messages if m.flagged} == {3: False, 5: True}
        assert report.flagged_note is None

    def test_a_capped_list_says_how_many_it_shows(self) -> None:
        rows = conversation_rows()
        report = person_report(
            person_figures(high_risk=63),
            [((), rows[2], ())],
            {},
            reader=READER,
            provenance=PROVENANCE,
        )
        assert report.flagged_note == "The 1 most recent of 63 high-risk messages in this range."

    def test_the_table_leaves_out_periods_with_nothing_analysed_but_the_chart_keeps_them(
        self,
    ) -> None:
        trend = [
            trend_point(date(2026, 9, 7), high=0, medium=0, low=0, counted=0),
            trend_point(date(2026, 9, 14), high=2, medium=1, low=0, counted=1),
        ]
        report = person_report(
            person_figures(trend=trend), [], {}, reader=READER, provenance=PROVENANCE
        )
        assert len(report.columns) == 2
        assert report.columns_table.rows == (("14 Sept", "3", "2", "1", "0", "1"),)
        assert report.columns_caption.endswith(
            "2 of the 3 analysed were rated high; "
            "1 of those count as high risk, and 1 was uncertain."
        )

    def test_escalations_and_direction_come_from_the_figures(self) -> None:
        report = person_report(
            person_figures(direction="rising"), [], {}, reader=READER, provenance=PROVENANCE
        )
        facts = {f.label: f.value for f in report.facts}
        assert facts["Escalations to high"] == "1"
        assert report.direction_word == "Rising"


# ------------------------------------------------------------------- html --
class TestHtml:
    def html(self) -> str:
        rows = conversation_rows()
        report = conversation_report(
            session_figures(rows, reviewed=[5]), rows, reader=READER, provenance=PROVENANCE
        )
        return render_report(report)

    def test_what_people_typed_is_escaped(self) -> None:
        html = self.html()
        assert "<script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
        assert "Nothing &lt;b&gt;helps&lt;/b&gt; &amp; it&#39;s late." in html

    def test_the_page_can_load_nothing(self) -> None:
        html = self.html()
        # Inside an attribute the quotes are escaped; a browser reads them back.
        assert escape(CONTENT_SECURITY_POLICY, quote=True).replace("&#x27;", "&#39;") in html
        # The only URL in the page is the SVG namespace; fonts are data: URIs.
        urls = set(re.findall(r"https?://[^\s\"')]+", html))
        assert urls == {"http://www.w3.org/2000/svg"}

    def test_the_body_shows_no_percentage_weight_or_model_name(self) -> None:
        """ADR-063 and frontend invariant 19, on paper: the models are on the cover only."""
        html = self.html()
        body = html[html.index('class="cover"') :]
        body = body[body.index("</section>") :]
        assert "mock-distress" not in body
        # What a reader sees: the text between the tags, not attributes such as width="100%".
        visible = re.sub(r"<[^>]+>", " ", re.sub(r"<style>.*?</style>", "", body, flags=re.S))
        assert not re.search(r"\d+(\.\d+)?\s?%", visible)
        assert "weight" not in body.lower()

    def test_the_disclaimer_is_on_the_cover_and_in_every_footer(self) -> None:
        rows = conversation_rows()
        report = conversation_report(
            session_figures(rows), rows, reader=READER, provenance=PROVENANCE
        )
        assert "must not be used as a substitute" in render_report(report)
        footer = render_footer(report)
        assert "must not be used as a substitute" in footer
        assert 'class="pageNumber"' in footer and 'class="totalPages"' in footer
        assert "Demo B" in render_header(report)

    def test_uncertainty_is_written_in_the_pill_it_belongs_to(self) -> None:
        html = self.html()
        assert 'High <span class="unsure">· uncertain</span>' in html
        assert 'Despair <span class="unsure">· uncertain</span>' in html
        assert "Uncertain — read carefully." in html
        assert "It is not counted as high risk in the figures." in html


# ------------------------------------------------------------- formatting --
class TestFormatting:
    def test_september_is_sept_as_on_screen(self) -> None:
        assert fmt.day(date(2026, 9, 7)) == "7 Sept 2026"

    def test_a_range_within_a_year_names_the_year_once(self) -> None:
        assert fmt.day_range(date(2026, 9, 8), date(2026, 10, 7)) == f"8 Sept {DASH} 7 Oct 2026"
        assert (
            fmt.day_range(date(2025, 12, 30), date(2026, 1, 2)) == f"30 Dec 2025 {DASH} 2 Jan 2026"
        )

    def test_the_zone_label_carries_the_offset_in_force(self) -> None:
        summer = datetime(2026, 7, 1, tzinfo=UTC)
        winter = datetime(2026, 1, 1, tzinfo=UTC)
        assert fmt.zone_label("Europe/London", summer) == "Europe/London (UTC+01:00)"
        assert fmt.zone_label("Europe/London", winter) == "Europe/London (UTC+00:00)"
        assert fmt.zone_label("America/St_Johns", winter) == "America/St_Johns (UTC-03:30)"

    @pytest.mark.parametrize(
        ("seconds", "text"),
        [(None, None), (30, "under a minute"), (1200, "20 min"), (3900, "1 h 05 min")],
    )
    def test_durations(self, seconds: int | None, text: str | None) -> None:
        assert fmt.duration(seconds) == text

    def test_a_naive_time_is_refused(self) -> None:
        with pytest.raises(ValueError, match="naive"):
            fmt.clock(datetime(2026, 1, 1), "UTC")  # naive on purpose
