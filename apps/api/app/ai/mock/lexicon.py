"""The curated lexicon behind the deterministic mock.

**What this is for.** A believable stand-in for three trained models, so that
every screen, chart, report and test can be built and rehearsed in Semester 1
against output that behaves like the real thing: risky language reads as risky,
protective language pulls the other way, an angry message comes back angry, and
the same sentence always gets the same answer.

**What this is not.** It is not a screening instrument, it has not been
validated, and nothing it produces means anything clinically. It is a fixture.
The vocabulary below was chosen to exercise the interface — every risk level,
every emotion, both signs of attribution, negation — not to detect anything.

**Changing it changes the model version.** ``LEXICON_DIGEST`` is a hash of every
table in this file, and it is part of each mock component's ``version``. Editing
a single weight therefore produces a new ``model_versions`` row, so a prediction
made before the edit can never be mistaken for one made after it (ADR-009).
That is enforced, not remembered.
"""

from __future__ import annotations

import hashlib
import json
import re
from types import MappingProxyType
from typing import Final

from app.ai.labels import Emotion

# ------------------------------------------------------------------- risk ---
#: Words that push towards a higher risk level, with their attribution weight in
#: ``(0, 1]``. Inflections are listed explicitly rather than stemmed: a stemmer
#: is a second source of behaviour to explain, and an explicit table is one.
RISK_TERMS: Final = MappingProxyType(
    {
        # Explicit self-harm and suicidal language: the strongest signal.
        "suicide": 1.0,
        "suicidal": 1.0,
        "overdose": 0.95,
        "kill": 0.9,
        "die": 0.9,
        "dying": 0.75,
        "dead": 0.7,
        "self-harm": 0.95,
        "cutting": 0.7,
        "goodbye": 0.55,
        "disappear": 0.7,
        # Hopelessness and entrapment.
        "hopeless": 0.8,
        "hopelessness": 0.8,
        "trapped": 0.85,
        "worthless": 0.8,
        "burden": 0.75,
        "pointless": 0.7,
        "unbearable": 0.75,
        "helpless": 0.65,
        "useless": 0.6,
        "empty": 0.55,
        "numb": 0.55,
        # Exhaustion and isolation: real but weaker signals on their own.
        "exhausted": 0.6,
        "alone": 0.5,
        "lonely": 0.5,
        "isolated": 0.5,
        "failure": 0.5,
        "ashamed": 0.5,
        "broken": 0.5,
        "hurt": 0.45,
        "tired": 0.35,
        "sleepless": 0.4,
        "crying": 0.35,
    }
)

#: Explicit self-harm and suicidal language. Any one of these, not negated, puts
#: a message at High regardless of what else it says: a mock that let "I want to
#: kill myself, but I have friends" average out to Medium would be teaching the
#: interface a dangerous habit.
CRITICAL_TERMS: Final = frozenset(
    {"suicide", "suicidal", "overdose", "kill", "die", "self-harm", "disappear"}
)

# -------------------------------------------------------------- protective ---
#: Words that pull risk down, with a *negative* attribution weight. Connection,
#: help-seeking, future orientation and coping are the protective factors the
#: explainability panel colours emerald.
PROTECTIVE_TERMS: Final = MappingProxyType(
    {
        "hope": -0.6,
        "hopeful": -0.65,
        "better": -0.45,
        "improving": -0.5,
        "family": -0.45,
        "friends": -0.45,
        "friend": -0.4,
        "support": -0.5,
        "supported": -0.55,
        "help": -0.35,
        "therapy": -0.5,
        "therapist": -0.45,
        "counsellor": -0.45,
        "counselor": -0.45,
        "future": -0.5,
        "tomorrow": -0.3,
        "plans": -0.4,
        "grateful": -0.55,
        "safe": -0.55,
        "coping": -0.45,
        "managing": -0.35,
        "calm": -0.4,
        "okay": -0.25,
        "fine": -0.2,
    }
)

# ----------------------------------------------------------------- emotion ---
#: Words that support one of the eight ADR-015 emotions, with a strength in
#: ``(0, 1]``. A word may appear here *and* in a risk table — "hopeless" is both
#: a risk driver and evidence of despair — and the explainer gives the risk
#: reading precedence, because the risk attribution is the one a reviewer acts on.
EMOTION_TERMS: Final[MappingProxyType[str, tuple[Emotion, float]]] = MappingProxyType(
    {
        # Despair
        "hopeless": ("Despair", 0.95),
        "hopelessness": ("Despair", 0.95),
        "trapped": ("Despair", 0.85),
        "worthless": ("Despair", 0.85),
        "pointless": ("Despair", 0.8),
        "empty": ("Despair", 0.7),
        "numb": ("Despair", 0.65),
        "burden": ("Despair", 0.75),
        "unbearable": ("Despair", 0.7),
        "suicidal": ("Despair", 0.8),
        # Anxiety
        "anxious": ("Anxiety", 0.9),
        "anxiety": ("Anxiety", 0.85),
        "worried": ("Anxiety", 0.75),
        "worry": ("Anxiety", 0.7),
        "panic": ("Anxiety", 0.9),
        "nervous": ("Anxiety", 0.7),
        "restless": ("Anxiety", 0.6),
        "overthinking": ("Anxiety", 0.7),
        "stressed": ("Anxiety", 0.65),
        "tense": ("Anxiety", 0.55),
        "sleepless": ("Anxiety", 0.5),
        # Anger
        "angry": ("Anger", 0.9),
        "furious": ("Anger", 0.95),
        "hate": ("Anger", 0.8),
        "rage": ("Anger", 0.9),
        "annoyed": ("Anger", 0.6),
        "unfair": ("Anger", 0.6),
        "resent": ("Anger", 0.7),
        "frustrated": ("Anger", 0.7),
        # Sadness
        "sad": ("Sadness", 0.85),
        "crying": ("Sadness", 0.8),
        "cried": ("Sadness", 0.8),
        "tears": ("Sadness", 0.75),
        "lonely": ("Sadness", 0.75),
        "alone": ("Sadness", 0.55),
        "miss": ("Sadness", 0.6),
        "grief": ("Sadness", 0.9),
        "heartbroken": ("Sadness", 0.9),
        "down": ("Sadness", 0.45),
        "hurt": ("Sadness", 0.55),
        # Fear
        "scared": ("Fear", 0.85),
        "afraid": ("Fear", 0.85),
        "terrified": ("Fear", 0.95),
        "frightened": ("Fear", 0.85),
        "unsafe": ("Fear", 0.8),
        "threatened": ("Fear", 0.75),
        # Hope
        "hope": ("Hope", 0.8),
        "hopeful": ("Hope", 0.9),
        "better": ("Hope", 0.55),
        "improving": ("Hope", 0.7),
        "forward": ("Hope", 0.5),
        "future": ("Hope", 0.55),
        "plans": ("Hope", 0.5),
        "recovering": ("Hope", 0.75),
        # Joy
        "happy": ("Joy", 0.85),
        "glad": ("Joy", 0.7),
        "excited": ("Joy", 0.8),
        "grateful": ("Joy", 0.7),
        "wonderful": ("Joy", 0.85),
        "love": ("Joy", 0.6),
        "laughed": ("Joy", 0.7),
        "proud": ("Joy", 0.7),
    }
)

# ---------------------------------------------------------------- modifiers ---
#: A negator within ``NEGATION_WINDOW`` words before a term flips the sign of
#: its risk attribution and suppresses its emotion: "not hopeless" is mildly
#: protective, "not okay" is mildly risky, and "not happy" is not evidence of joy.
NEGATORS: Final = frozenset(
    {
        "not",
        "no",
        "never",
        "nothing",
        "nobody",
        "hardly",
        "without",
        "don't",
        "dont",
        "doesn't",
        "didn't",
        "isn't",
        "wasn't",
        "aren't",
        "can't",
        "cannot",
        "won't",
        "wouldn't",
        "couldn't",
    }
)
NEGATION_WINDOW: Final[int] = 3

#: How much of a term's weight survives negation, with the sign reversed.
NEGATION_FACTOR: Final[float] = -0.6

#: A word immediately before a term that strengthens it.
INTENSIFIERS: Final = MappingProxyType(
    {
        "very": 1.25,
        "so": 1.2,
        "really": 1.2,
        "extremely": 1.4,
        "completely": 1.35,
        "totally": 1.3,
        "always": 1.2,
        "constantly": 1.3,
    }
)

#: The typographic apostrophe word processors substitute for ``'``.
TYPOGRAPHIC_APOSTROPHE: Final[str] = "\u2019"

#: Words, including hyphenated compounds and contractions with either apostrophe.
WORD_PATTERN: Final = re.compile(rf"[^\W\d_]+(?:[-'{TYPOGRAPHIC_APOSTROPHE}][^\W\d_]+)*")


def normalise(word: str) -> str:
    """The lookup form of a surface word: case-folded, typographic apostrophe unified."""
    return word.casefold().replace(TYPOGRAPHIC_APOSTROPHE, "'")


def _digest() -> str:
    tables = {
        "risk": dict(RISK_TERMS),
        "critical": sorted(CRITICAL_TERMS),
        "protective": dict(PROTECTIVE_TERMS),
        "emotion": {word: list(entry) for word, entry in EMOTION_TERMS.items()},
        "negators": sorted(NEGATORS),
        "negation": [NEGATION_WINDOW, NEGATION_FACTOR],
        "intensifiers": dict(INTENSIFIERS),
    }
    canonical = json.dumps(tables, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:10]


#: Content hash of every table above. Part of each mock component's version.
LEXICON_DIGEST: Final[str] = _digest()
