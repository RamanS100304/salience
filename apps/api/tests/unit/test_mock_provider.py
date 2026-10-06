"""The deterministic mock: same text, same answer — in every process.

Determinism is tested across *processes*, not only across calls, because that
is where it actually breaks. Python's ``hash()`` is salted per process, so a
mock seeded with it passes every in-process repeat test and still returns a
different answer in the API than in the test that checked it. The subprocess
test below runs under two different ``PYTHONHASHSEED`` values.

The two tunables are verified the way §6 says a tunable is verified — by
changing them and measuring the effect — not by reading them back.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.ai.labels import EMOTIONS
from app.ai.mock.lexicon import (
    CRITICAL_TERMS,
    EMOTION_TERMS,
    INTENSIFIERS,
    LEXICON_DIGEST,
    PROTECTIVE_TERMS,
    RISK_TERMS,
)
from app.ai.mock.scoring import read, stable_seed
from app.ai.mock.simulation import MockRuntime, SimulatedProviderError
from app.ai.pipeline import InferenceError
from app.ai.registry import build_pipeline
from app.core.config import Settings
from tests.unit.test_ai_contract import CORPUS, mock_pipeline

API_ROOT = Path(__file__).resolve().parents[2]


def settings(**overrides: object) -> Settings:
    return Settings(
        DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
        DIRECT_DATABASE_URL="postgresql+psycopg://u:p@localhost/db",
        **overrides,  # type: ignore[arg-type]
    )


class TestDeterminism:
    def test_the_same_text_gives_the_same_result_every_time(self) -> None:
        first = [mock_pipeline().run(text).result for text in CORPUS]
        read.cache_clear()
        second = [mock_pipeline().run(text).result for text in CORPUS]
        assert first == second

    def test_the_same_text_gives_the_same_result_in_another_process(self) -> None:
        """Two interpreters with different hash salts must agree byte for byte."""
        program = (
            "import json, sys\n"
            "from tests.unit.test_ai_contract import CORPUS, mock_pipeline\n"
            "out = [mock_pipeline().run(t).result.model_dump(mode='json') for t in CORPUS]\n"
            "sys.stdout.write(json.dumps(out, sort_keys=True))\n"
        )
        outputs = []
        for seed in ("1", "4242"):
            completed = subprocess.run(  # noqa: S603 - fixed interpreter, fixed program
                [sys.executable, "-c", program],
                cwd=API_ROOT,
                env={**os.environ, "PYTHONHASHSEED": seed},
                capture_output=True,
                text=True,
                check=True,
            )
            outputs.append(completed.stdout)

        assert outputs[0] == outputs[1]
        in_process = [mock_pipeline().run(t).result.model_dump(mode="json") for t in CORPUS]
        assert json.loads(outputs[0]) == in_process

    def test_the_seed_ignores_surrounding_whitespace_and_unicode_composition(self) -> None:
        composed = "caf\u00e9"
        decomposed = "cafe\u0301"
        assert stable_seed(composed) == stable_seed(f"  {decomposed}\n")

    def test_different_texts_with_the_same_hits_do_not_get_identical_confidences(self) -> None:
        """The jitter's only job: two sentences must not look copy-pasted on a chart."""
        one = mock_pipeline().run("I feel trapped today").result
        two = mock_pipeline().run("Today I feel trapped").result
        assert one.risk_level == two.risk_level
        assert one.risk_confidence != two.risk_confidence


class TestTheReading:
    def test_risk_words_push_up_and_protective_words_pull_down(self) -> None:
        risky = mock_pipeline().run("I feel trapped and hopeless").result
        softened = mock_pipeline().run("I feel trapped and hopeless but my family helps").result
        tokens = {t.word: t for t in softened.explainability}

        assert risky.risk_level in {"Medium", "High"}
        assert tokens["trapped"].type == "risk_driver"
        assert tokens["trapped"].weight > 0
        assert tokens["family"].type == "protective"
        assert tokens["family"].weight < 0

    def test_negation_flips_an_ordinary_term(self) -> None:
        tokens = mock_pipeline().run("I am not hopeless").result.explainability
        assert [(t.word, t.type) for t in tokens] == [("hopeless", "protective")]

    def test_a_typographic_apostrophe_negates_like_a_plain_one(self) -> None:
        plain = mock_pipeline().run("I don't feel okay").result.explainability
        curly = mock_pipeline().run("I don\u2019t feel okay").result.explainability
        assert [(t.type, t.weight) for t in plain] == [(t.type, t.weight) for t in curly]
        assert plain[0].type == "risk_driver"

    def test_explicit_self_harm_language_is_always_high(self) -> None:
        for term in sorted(CRITICAL_TERMS):
            result = mock_pipeline().run(f"lately I think about {term} but my friends help").result
            assert result.risk_level == "High", term

    def test_a_denial_of_self_harm_is_not_reported_as_protective(self) -> None:
        tokens = mock_pipeline().run("I don't want to die").result.explainability
        assert all(t.word != "die" for t in tokens)

    def test_an_intensifier_strengthens_the_next_word(self) -> None:
        plain = {
            t.word: t.weight for t in mock_pipeline().run("I feel tired").result.explainability
        }
        strong = {
            t.word: t.weight for t in mock_pipeline().run("I feel so tired").result.explainability
        }
        assert strong["tired"] > plain["tired"]

    def test_no_signal_is_low_risk_neutral_and_not_overconfident(self) -> None:
        result = mock_pipeline().run("The meeting moved to Thursday.").result
        assert result.risk_level == "Low"
        assert result.primary_emotion == "Neutral"
        assert result.explainability == []
        assert result.risk_confidence < 0.9
        assert result.emotion_confidence < 0.9

    def test_explanations_name_words_exactly_as_written(self) -> None:
        tokens = mock_pipeline().run("TRAPPED. Utterly Hopeless.").result.explainability
        assert [t.word for t in tokens] == ["TRAPPED", "Hopeless"]

    def test_a_very_long_message_keeps_the_strongest_words_in_reading_order(self) -> None:
        text = " ".join(["tired"] * 600 + ["suicidal"])
        tokens = mock_pipeline().run(text).result.explainability
        assert len(tokens) == 512
        assert tokens[-1].word == "suicidal"

    def test_the_distributions_are_distributions(self) -> None:
        for text in CORPUS:
            reading = read(text)
            assert abs(sum(reading.risk_scores.values()) - 1) < 1e-9
            assert abs(sum(reading.emotion_scores.values()) - 1) < 1e-9
            assert set(reading.emotion_scores) == set(EMOTIONS)


class TestTheLexicon:
    def test_risk_and_protective_tables_do_not_overlap(self) -> None:
        assert not set(RISK_TERMS) & set(PROTECTIVE_TERMS)

    def test_weights_have_the_sign_their_table_promises(self) -> None:
        assert all(0 < weight <= 1 for weight in RISK_TERMS.values())
        assert all(-1 <= weight < 0 for weight in PROTECTIVE_TERMS.values())
        assert all(0 < strength <= 1 for _, strength in EMOTION_TERMS.values())
        assert all(multiplier > 1 for multiplier in INTENSIFIERS.values())

    def test_every_critical_term_is_also_a_risk_term(self) -> None:
        assert set(RISK_TERMS) >= CRITICAL_TERMS

    def test_the_digest_is_part_of_every_mock_version(self) -> None:
        """Editing the lexicon must produce a new model_versions row (ADR-009)."""
        identity = mock_pipeline().identity
        for part in (identity.distress, identity.emotion, identity.explainability):
            assert part.version.endswith(LEXICON_DIGEST)


class TestTheTunables:
    def test_ai_mock_latency_ms_is_actually_spent(self) -> None:
        pipeline = build_pipeline(settings(AI_MOCK_LATENCY_MS=120))

        started = time.perf_counter()
        output = pipeline.run("I feel trapped")
        elapsed_ms = (time.perf_counter() - started) * 1000

        assert elapsed_ms >= 120
        assert output.latency_ms >= 120
        assert output.diagnostics["stage_ms"]["distress"] >= 120

    def test_zero_latency_is_fast(self) -> None:
        pipeline = build_pipeline(settings(AI_MOCK_LATENCY_MS=0))
        assert pipeline.run("I feel trapped").latency_ms < 100

    def test_a_failure_rate_of_one_always_fails_in_the_distress_stage(self) -> None:
        pipeline = build_pipeline(settings(AI_MOCK_FAILURE_RATE=1.0, AI_MOCK_LATENCY_MS=0))
        for _ in range(20):
            with pytest.raises(InferenceError) as caught:
                pipeline.run("I feel trapped")
            assert caught.value.stage == "distress"
            assert "AI_MOCK_FAILURE_RATE=1.0" in caught.value.reason

    def test_a_failure_rate_fails_that_fraction_of_analyses(self) -> None:
        runtime = MockRuntime(latency_ms=0, failure_rate=0.25, rng=random.Random(7))  # noqa: S311
        failures = 0
        for _ in range(4000):
            try:
                runtime.simulate()
            except SimulatedProviderError:
                failures += 1
        assert 0.22 < failures / 4000 < 0.28

    def test_failures_are_transient_not_tied_to_the_text(self) -> None:
        """A mock that always failed on the same sentence would teach the
        interface that retrying is pointless."""
        pipeline = build_pipeline(settings(AI_MOCK_FAILURE_RATE=0.5, AI_MOCK_LATENCY_MS=0))
        outcomes = set()
        for _ in range(60):
            try:
                pipeline.run("the same sentence every time")
                outcomes.add("ok")
            except InferenceError:
                outcomes.add("failed")
        assert outcomes == {"ok", "failed"}

    def test_the_runtime_refuses_nonsense(self) -> None:
        with pytest.raises(ValueError, match="latency"):
            MockRuntime(latency_ms=-1, failure_rate=0)
        with pytest.raises(ValueError, match="failure_rate"):
            MockRuntime(latency_ms=0, failure_rate=1.5)
