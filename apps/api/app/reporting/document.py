"""What a report says, decided in Python before any HTML exists (ADR-068).

The builders here turn M6's figures (``SessionAnalytics``, ``PersonAnalytics``)
and the content reader's messages into a plain view model. The templates only
lay it out. Keeping every decision here means each clinical rule is unit-tested
without a browser, and the rule lives in one place per language: this module
mirrors the web app's, and says which file each rule comes from.

**The clinical view (ADR-063), as on screen:**

* risk and emotion are **words**; a rating below the reader's
  ``high_risk_threshold`` is marked **Uncertain**, and an uncertain risk rating
  adds "Uncertain — read carefully" (``features/analysis/certainty.ts``,
  ``analysis-summary.tsx``);
* an emotion is uncertain below one half (``EMOTION_UNCERTAIN_BELOW``);
* a conversation whose highest rating is an uncertain High says
  **"Reached High · uncertain"** (``features/analytics/shape.ts``,
  ``peakIsUncertain``);
* no confidence, mean, word weight or model name appears in the body. A
  highlight's strength is drawn, not written, exactly as the screen draws it.
  **The model versions are on the cover only** (§10).

**Person and message, never subject and turn** (ADR-064).

**Nothing is computed that M6 computes** (ADR-054, ADR-056). Counts, the
summary sentence, direction and the flagged list are the analytics reads'.
What is decided here is presentation: which word to print for a figure, and
whether a single rating is marked uncertain — the same per-message rule the
workspace applies.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final, Literal

from app.ai.labels import EMOTIONS, RISK_LEVELS, RISK_SCORE
from app.ai.placement import place
from app.core.constants import DECISION_SUPPORT_DISCLAIMER
from app.reporting import formatting as fmt
from app.repositories.protocols import ModelUseRow, ReportMessageRow
from app.schemas.analytics import (
    PersonAnalytics,
    RiskDirection,
    SessionAnalytics,
    SessionAnalyticsRow,
    TrendPoint,
)

#: Below this, the named emotion was less likely than "something else"
#: (``EMOTION_UNCERTAIN_BELOW`` in ``features/analysis/certainty.ts``).
EMOTION_UNCERTAIN_BELOW: Final = 0.5

SPEAKER_LABELS: Final = {"SUBJECT": "Person", "COUNSELOR": "Counsellor", "SYSTEM": "System"}

#: What each kind of highlighted word did (``explainability-highlighter.tsx``).
TOKEN_LEGEND: Final = {
    "risk_driver": "Raised the risk rating",
    "protective": "Lowered it",
    "emotion_driver": "Pointed to the emotion",
}

DIRECTION_WORDS: Final[dict[RiskDirection, str]] = {
    "rising": "Rising",
    "steady": "Steady",
    "falling": "Falling",
}

#: ``directionSentence`` in ``features/analytics/describe.ts``.
DIRECTION_SENTENCES: Final[dict[RiskDirection | None, str]] = {
    "rising": "Their latest conversation reached a higher level than the one before.",
    "falling": "Their latest conversation stayed at a lower level than the one before.",
    "steady": "Their latest conversation reached the same level as the one before.",
    None: "Not enough analysed conversations to compare yet.",
}

STEP_WORDS: Final = {
    "higher": "Higher than the conversation before",
    "same": "Same as the conversation before",
    "lower": "Lower than the conversation before",
}

ReportKind = Literal["conversation", "person"]
Step = Literal["higher", "same", "lower"]


# ------------------------------------------------------------- view model --
@dataclass(frozen=True, slots=True)
class Fact:
    label: str
    value: str
    note: str | None = None


@dataclass(frozen=True, slots=True)
class Cover:
    kind: ReportKind
    kind_label: str
    title: str
    subtitle: str
    facts: tuple[Fact, ...]
    reading_notes: tuple[str, ...]
    models: tuple[str, ...]
    #: The report's short id, on the cover and in every footer.
    reference: str
    disclaimer: str = DECISION_SUPPORT_DISCLAIMER


@dataclass(frozen=True, slots=True)
class Finding:
    risk: str
    risk_uncertain: bool
    emotion: str
    emotion_uncertain: bool
    #: A High rating at or above the threshold: what the figures count (ADR-056).
    high_risk: bool
    #: High, and uncertain: the case the note adds "not counted" for.
    uncounted_high: bool


@dataclass(frozen=True, slots=True)
class Segment:
    text: str
    #: ``None`` for plain text, else the token's type. The screen draws a
    #: highlight's strength from its weight; a report has no weights to draw
    #: (ADR-063), so every highlighted word is drawn at one strength.
    kind: str | None = None


@dataclass(frozen=True, slots=True)
class NoteView:
    author: str
    written: str
    edited: bool
    body: str


@dataclass(frozen=True, slots=True)
class MessageView:
    anchor: str
    number: int
    speaker: str
    speaker_kind: str
    when: str
    segments: tuple[Segment, ...]
    finding: Finding | None
    #: A message from the person that has no completed analysis yet.
    awaiting_analysis: bool
    notes: tuple[NoteView, ...]
    tags: tuple[str, ...]
    #: Words of the explanation that no longer occur in the (edited) text.
    unplaced: tuple[str, ...]
    highlighted: bool
    conversation: str
    #: Counted as high risk by the figures (it is in the analytics' flagged list).
    flagged: bool = False
    #: For a flagged message: whether it carries a reviewer note (ADR-062).
    reviewed: bool | None = None


@dataclass(frozen=True, slots=True)
class TableView:
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    #: Columns aligned right (counts).
    numeric: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class FlaggedIndexEntry:
    anchor: str
    number: int
    when: str
    reviewed: bool
    emotion: str


@dataclass(frozen=True, slots=True)
class ConversationEntry:
    when: str
    title: str
    messages: str
    peak: str | None
    peak_level: str | None
    peak_uncertain: bool
    step: str | None
    step_kind: Step | None
    high_risk: int
    awaiting_review: int
    summary: str | None


@dataclass(frozen=True, slots=True)
class FlaggedRun:
    """A stretch of one conversation around one or more high-risk messages.

    Neighbouring high-risk messages share their context: their windows are
    merged into one run, so no message is printed twice.
    """

    conversation: str
    day: str
    messages: tuple[MessageView, ...]


@dataclass(frozen=True, slots=True)
class RiskPoint:
    """One analysed message on the by-message chart."""

    number: int
    level: str
    uncertain: bool


@dataclass(frozen=True, slots=True)
class RiskColumn:
    """One trend bucket on the levels-over-time chart."""

    label: str
    high: int
    medium: int
    low: int


@dataclass(frozen=True, slots=True)
class EmotionBar:
    emotion: str
    count: int


@dataclass(frozen=True, slots=True)
class ConversationReport:
    cover: Cover
    summary: str
    facts: tuple[Fact, ...]
    risk_points: tuple[RiskPoint, ...]
    risk_caption: str
    emotions: tuple[EmotionBar, ...]
    emotion_caption: str
    flagged: tuple[FlaggedIndexEntry, ...]
    messages: tuple[MessageView, ...]
    kind: ReportKind = field(default="conversation")


@dataclass(frozen=True, slots=True)
class PersonReport:
    cover: Cover
    direction: RiskDirection | None
    direction_word: str
    direction_sentence: str
    facts: tuple[Fact, ...]
    columns: tuple[RiskColumn, ...]
    columns_caption: str
    columns_table: TableView
    period_noun: str
    emotions: tuple[EmotionBar, ...]
    emotion_caption: str
    conversations: tuple[ConversationEntry, ...]
    summaries_omitted: int
    flagged: tuple[FlaggedRun, ...]
    flagged_note: str | None
    kind: ReportKind = field(default="person")


# ---------------------------------------------------------------- inputs --
@dataclass(frozen=True, slots=True)
class Reader:
    """Who the report is drawn for, and how."""

    name: str
    zone: str
    threshold: float


@dataclass(frozen=True, slots=True)
class Provenance:
    """What the cover says about the report itself."""

    report_id: uuid.UUID
    generated_at: datetime
    models: tuple[ModelUseRow, ...]


# ------------------------------------------------------------------ rules --
def finding_of(row: ReportMessageRow, threshold: float) -> Finding | None:
    """The per-message rule of ``certainty.ts``, and ADR-056's "counts as high risk"."""
    if (
        row.risk_level is None
        or row.risk_confidence is None
        or row.primary_emotion is None
        or row.emotion_confidence is None
    ):
        return None
    risk_uncertain = row.risk_confidence < threshold
    return Finding(
        risk=row.risk_level,
        risk_uncertain=risk_uncertain,
        emotion=row.primary_emotion,
        emotion_uncertain=row.emotion_confidence < EMOTION_UNCERTAIN_BELOW,
        high_risk=row.risk_level == "High" and not risk_uncertain,
        uncounted_high=row.risk_level == "High" and risk_uncertain,
    )


def peak_is_uncertain(row: SessionAnalyticsRow) -> bool:
    """``peakIsUncertain`` in ``features/analytics/shape.ts``."""
    return row.peak_risk == "High" and row.high_risk == 0


def steps(rows: Sequence[SessionAnalyticsRow]) -> list[Step | None]:
    """Each conversation's peak against the one before it, oldest first (``toTimeline``)."""
    result: list[Step | None] = []
    for index, row in enumerate(rows):
        before = rows[index - 1] if index > 0 else None
        if before is None or row.peak_risk is None or before.peak_risk is None:
            result.append(None)
            continue
        change = RISK_SCORE[row.peak_risk] - RISK_SCORE[before.peak_risk]
        result.append("higher" if change > 0 else "lower" if change < 0 else "same")
    return result


def segments_of(
    content: str, tokens: Sequence[tuple[str, str]]
) -> tuple[tuple[Segment, ...], tuple[str, ...]]:
    """The message as plain and highlighted runs, by the shared placement rule.

    Concatenating the segments reproduces ``content`` exactly. Words that can
    no longer be placed (the message was edited after it was analysed) are
    returned so the report can say so, as the workspace does.
    """
    spans = place(content, [word for word, _ in tokens])
    placed = sorted(
        (
            (span.start, span.end, kind)
            for span, (_, kind) in zip(spans, tokens, strict=True)
            if span
        ),
        key=lambda item: item[0],
    )
    unplaced = tuple(word for span, (word, _) in zip(spans, tokens, strict=True) if span is None)
    out: list[Segment] = []
    cursor = 0
    for start, end, kind in placed:
        if start < cursor:  # pragma: no cover - the rule never overlaps; defensive
            continue
        if start > cursor:
            out.append(Segment(text=content[cursor:start]))
        out.append(Segment(text=content[start:end], kind=kind))
        cursor = end
    if cursor < len(content):
        out.append(Segment(text=content[cursor:]))
    return tuple(out), unplaced


def message_view(
    row: ReportMessageRow,
    reader: Reader,
    *,
    with_day: bool,
    reviewed: bool | None = None,
) -> MessageView:
    """One message as printed. ``reviewed`` is given for a flagged message only."""
    finding = finding_of(row, reader.threshold) if row.speaker == "SUBJECT" else None
    segments, unplaced = segments_of(row.content, [(t.word, t.type) for t in row.tokens])
    return MessageView(
        anchor=f"m-{row.message_id.hex}",
        number=row.sequence_no,
        speaker=SPEAKER_LABELS.get(row.speaker, row.speaker.title()),
        speaker_kind=row.speaker.lower(),
        when=fmt.moment(row.sent_at, reader.zone)
        if with_day
        else fmt.clock(row.sent_at, reader.zone),
        segments=segments,
        finding=finding,
        awaiting_analysis=row.speaker == "SUBJECT" and finding is None,
        notes=tuple(
            NoteView(
                author=note.author_name,
                written=fmt.moment(note.created_at, reader.zone),
                edited=note.edited,
                body=note.body,
            )
            for note in row.notes
        ),
        tags=row.tags,
        unplaced=unplaced,
        highlighted=any(segment.kind is not None for segment in segments),
        conversation=row.session_title,
        flagged=reviewed is not None,
        reviewed=reviewed,
    )


# ------------------------------------------------------------------ cover --
def _models(rows: Sequence[ModelUseRow]) -> tuple[str, ...]:
    if not rows:
        return ("No message in this report has been analysed.",)
    lines = [
        f"Risk: {row.distress} · Emotion: {row.emotion} · Explanations: {row.explainability}"
        + ("" if len(rows) == 1 else f" ({fmt.count(row.messages, 'message')})")
        for row in rows
    ]
    return tuple(lines)


def _reading_notes(threshold: float) -> tuple[str, ...]:
    return (
        "Risk is shown as High, Medium or Low, and the main emotion by name.",
        "“Uncertain” marks a rating the model was not sure of: below your high-risk "
        f"threshold of {threshold:.2f} for risk, or below one half for emotion. Read those "
        "messages yourself. An uncertain High is not counted as high risk.",
        "A message is reviewed once it has a reviewer note.",
        "Highlighted words are the ones a rating rested on: solid underline raised the "
        "risk rating, dashed lowered it, dotted pointed to the emotion.",
    )


def _cover(
    *,
    kind: ReportKind,
    title: str,
    subtitle: str,
    covers: str,
    reader: Reader,
    provenance: Provenance,
    extra: Sequence[Fact] = (),
) -> Cover:
    reference = provenance.report_id.hex[:12]
    return Cover(
        kind=kind,
        kind_label="Conversation report" if kind == "conversation" else "Person report",
        title=title,
        subtitle=subtitle,
        facts=(
            *extra,
            Fact("Covers", covers),
            Fact("Prepared for", reader.name),
            Fact("Generated", fmt.moment(provenance.generated_at, reader.zone)),
            Fact("Times shown in", fmt.zone_label(reader.zone, provenance.generated_at)),
            Fact("Reference", reference),
        ),
        reading_notes=_reading_notes(reader.threshold),
        models=_models(provenance.models),
        reference=reference,
    )


# ---------------------------------------------------------- conversation --
def _emotions(distribution: Sequence[tuple[str, int]]) -> tuple[EmotionBar, ...]:
    counts = dict(distribution)
    return tuple(
        EmotionBar(emotion=emotion, count=counts[emotion])
        for emotion in EMOTIONS
        if counts.get(emotion, 0) > 0
    )


def _emotion_caption(bars: Sequence[EmotionBar], analysed: int) -> str:
    if analysed == 0:
        return "No message was analysed, so there are no emotions to show."
    named = ", ".join(f"{bar.emotion} {bar.count}" for bar in sorted(bars, key=lambda b: -b.count))
    return f"The main emotion of each of the {fmt.count(analysed, 'analysed message')}: {named}."


def _risk_caption(points: Sequence[RiskPoint]) -> str:
    if not points:
        return "No message from the person has been analysed yet."
    parts = []
    for level in RISK_LEVELS:
        at_level = [p for p in points if p.level == level]
        if not at_level:
            continue
        unsure = sum(1 for p in at_level if p.uncertain)
        parts.append(f"{level} {len(at_level)}" + (f" ({unsure} uncertain)" if unsure else ""))
    return (
        f"The risk level of each of the {fmt.count(len(points), 'analysed message')}, "
        f"in reading order: {', '.join(parts)}."
    )


def conversation_report(
    figures: SessionAnalytics,
    messages: Sequence[ReportMessageRow],
    *,
    reader: Reader,
    provenance: Provenance,
) -> ConversationReport:
    header = figures.session
    kpis = figures.kpis
    by_id = {row.message_id: row for row in messages}
    review = {item.message_id: item.reviewed for item in figures.flagged}
    views = tuple(
        message_view(row, reader, with_day=False, reviewed=review.get(row.message_id))
        for row in messages
    )

    points = tuple(
        RiskPoint(
            number=turn.sequence_no,
            level=turn.risk_level,
            uncertain=turn.risk_confidence < reader.threshold,
        )
        for turn in figures.turns
    )
    started = fmt.moment(header.started_at, reader.zone)
    length = fmt.duration(header.duration_seconds) or fmt.duration(header.turn_span_seconds)
    facts = [
        Fact("When", started),
        Fact("Length", length or "Not recorded"),
        Fact(
            "Messages",
            f"{fmt.count(kpis.subject_turns, 'from the person', 'from the person')}"
            f", {kpis.turns:,} in all",
        ),
        Fact("Analysed", f"{kpis.analysed:,} of {kpis.subject_turns:,}"),
        Fact(
            "High-risk messages",
            f"{kpis.high_risk:,}",
            note=f"{kpis.unreviewed_high_risk:,} awaiting review" if kpis.high_risk else None,
        ),
        Fact("Main emotion", kpis.dominant_emotion or "None yet"),
    ]
    bars = _emotions([(e.emotion, e.count) for e in figures.emotion_distribution])
    flagged = tuple(
        FlaggedIndexEntry(
            anchor=f"m-{item.message_id.hex}",
            number=item.sequence_no,
            when=fmt.clock(item.sent_at, reader.zone),
            reviewed=item.reviewed,
            emotion=item.primary_emotion,
        )
        for item in figures.flagged
        if item.message_id in by_id
    )
    return ConversationReport(
        cover=_cover(
            kind="conversation",
            title=header.person_code,
            subtitle=header.title,
            covers=(
                "The whole conversation, from "
                f"{fmt.day_with_weekday(fmt.local(header.started_at, reader.zone).date())}"
            ),
            reader=reader,
            provenance=provenance,
            extra=(Fact("Person", header.person_code), Fact("Conversation", header.title)),
        ),
        summary=figures.summary,
        facts=tuple(facts),
        risk_points=points,
        risk_caption=_risk_caption(points),
        emotions=bars,
        emotion_caption=_emotion_caption(bars, kpis.analysed),
        flagged=flagged,
        messages=views,
    )


# ----------------------------------------------------------------- person --
_PERIOD_NOUN: Final = {"day": "day", "week": "week", "month": "month"}


def _column_label(point: TrendPoint, granularity: str) -> str:
    if granularity == "month":
        return f"{fmt.day(point.bucket).split(' ', 1)[1]}"
    return fmt.day(point.bucket).rsplit(" ", 1)[0]


def _columns(trend: Sequence[TrendPoint], granularity: str) -> tuple[RiskColumn, ...]:
    def level(point: TrendPoint, name: str) -> int:
        return next(r.count for r in point.risk if r.level == name)

    return tuple(
        RiskColumn(
            label=_column_label(point, granularity),
            high=level(point, "High"),
            medium=level(point, "Medium"),
            low=level(point, "Low"),
        )
        for point in trend
    )


def _columns_caption(trend: Sequence[TrendPoint], noun: str) -> str:
    """``describeRiskColumns`` in ``features/analytics/describe.ts``, in a report's words."""
    analysed = sum(p.analysed for p in trend)
    if analysed == 0:
        return "No messages were analysed in this range."
    high = sum(next(r.count for r in p.risk if r.level == "High") for p in trend)
    counted = sum(p.high_risk for p in trend)
    uncertain = high - counted
    lead = (
        f"Messages rated high, medium and low risk in each {noun}, high on top. "
        f"{high:,} of the {analysed:,} analysed {'was' if high == 1 else 'were'} rated high"
    )
    if uncertain > 0:
        return (
            f"{lead}; {counted:,} of those count as high risk, and {uncertain:,} "
            f"{'was' if uncertain == 1 else 'were'} uncertain."
        )
    return f"{lead}."


def _columns_table(trend: Sequence[TrendPoint], granularity: str, noun: str) -> TableView:
    rows = []
    for point in trend:
        if point.analysed == 0:
            continue
        counts = {r.level: r.count for r in point.risk}
        rows.append(
            (
                _column_label(point, granularity),
                f"{point.analysed:,}",
                f"{counts['High']:,}",
                f"{counts['Medium']:,}",
                f"{counts['Low']:,}",
                f"{point.high_risk:,}",
            )
        )
    return TableView(
        headers=(noun.capitalize(), "Analysed", "High", "Medium", "Low", "Counted as high risk"),
        rows=tuple(rows),
        numeric=(1, 2, 3, 4, 5),
    )


def _peak_text(row: SessionAnalyticsRow) -> str | None:
    if row.peak_risk is None:
        return None
    return f"Reached {row.peak_risk}" + (" · uncertain" if peak_is_uncertain(row) else "")


def _runs(
    flagged: Sequence[
        tuple[Sequence[ReportMessageRow], ReportMessageRow, Sequence[ReportMessageRow]]
    ],
    reader: Reader,
) -> tuple[FlaggedRun, ...]:
    """Merge each flagged message's window with its neighbours' in the same conversation."""
    runs: list[tuple[uuid.UUID, dict[uuid.UUID, ReportMessageRow], set[uuid.UUID]]] = []
    for before, message, after in flagged:
        window = [*before, message, *after]
        last = runs[-1] if runs else None
        if (
            last is not None
            and last[0] == message.session_id
            and any(row.message_id in last[1] for row in window)
        ):
            target = last
        else:
            target = (message.session_id, {}, set())
            runs.append(target)
        for row in window:
            target[1].setdefault(row.message_id, row)
        target[2].add(message.message_id)

    out = []
    for _, rows, anchors in runs:
        ordered = sorted(rows.values(), key=lambda row: row.sequence_no)
        first = ordered[0]
        out.append(
            FlaggedRun(
                conversation=first.session_title,
                day=fmt.day_with_weekday(fmt.local(first.sent_at, reader.zone).date()),
                messages=tuple(
                    message_view(
                        row,
                        reader,
                        with_day=False,
                        reviewed=(len(row.notes) > 0) if row.message_id in anchors else None,
                    )
                    for row in ordered
                ),
            )
        )
    return tuple(out)


def person_report(
    figures: PersonAnalytics,
    flagged: Sequence[
        tuple[Sequence[ReportMessageRow], ReportMessageRow, Sequence[ReportMessageRow]]
    ],
    summaries: dict[uuid.UUID, str],
    *,
    reader: Reader,
    provenance: Provenance,
) -> PersonReport:
    kpis = figures.kpis
    window = figures.range
    noun = _PERIOD_NOUN[window.granularity.value]
    escalations = sum(
        t.count for t in figures.transitions if t.to_level == "High" and t.from_level != "High"
    )

    oldest_first = sorted(figures.sessions, key=lambda r: (r.started_at, str(r.session_id)))
    entries = [
        ConversationEntry(
            when=fmt.moment(row.started_at, reader.zone),
            title=row.title,
            messages=(
                f"{row.analysed:,} of {fmt.count(row.subject_turns, 'message')} "
                "from the person analysed"
            ),
            peak=_peak_text(row),
            peak_level=row.peak_risk,
            peak_uncertain=peak_is_uncertain(row),
            step=STEP_WORDS[step] if step else None,
            step_kind=step,
            high_risk=row.high_risk,
            awaiting_review=row.unreviewed_high_risk,
            summary=summaries.get(row.session_id),
        )
        for row, step in zip(oldest_first, steps(oldest_first), strict=True)
    ]

    runs = _runs(flagged, reader)
    shown = sum(1 for run in runs for message in run.messages if message.flagged)
    flagged_note = (
        f"The {shown:,} most recent of {kpis.high_risk:,} high-risk messages in this range."
        if shown < kpis.high_risk
        else None
    )
    bars = _emotions([(e.emotion, e.count) for e in figures.emotion_distribution])
    days = fmt.day_range(window.start_date, window.end_date)

    return PersonReport(
        cover=_cover(
            kind="person",
            title=figures.person.code,
            subtitle=days,
            covers=f"{days} ({fmt.count(window.days, 'day')}), by {noun}",
            reader=reader,
            provenance=provenance,
            extra=(Fact("Person", figures.person.code),),
        ),
        direction=figures.direction,
        direction_word=DIRECTION_WORDS[figures.direction] if figures.direction else "Not yet known",
        direction_sentence=DIRECTION_SENTENCES[figures.direction],
        facts=(
            Fact("Conversations", f"{kpis.sessions_active:,}"),
            Fact("Messages analysed", f"{kpis.analysed:,} of {kpis.subject_turns:,}"),
            Fact(
                "High-risk messages",
                f"{kpis.high_risk:,}",
                note=f"{kpis.unreviewed_high_risk:,} awaiting review" if kpis.high_risk else None,
            ),
            Fact("Escalations to high", f"{escalations:,}"),
            Fact("Main emotion", kpis.dominant_emotion or "None yet"),
        ),
        columns=_columns(figures.trend, window.granularity.value),
        columns_caption=_columns_caption(figures.trend, noun),
        columns_table=_columns_table(figures.trend, window.granularity.value, noun),
        period_noun=noun,
        emotions=bars,
        emotion_caption=_emotion_caption(bars, kpis.analysed),
        conversations=tuple(reversed(entries)),
        summaries_omitted=sum(1 for entry in entries if entry.summary is None),
        flagged=runs,
        flagged_note=flagged_note,
    )
