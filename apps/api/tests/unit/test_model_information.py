"""What the Model Information page may say, and when (M9, ADR-080).

The card always speaks; the notes beside it only for the files they name. These
tests build the ``bert`` bundle over a scripted scorer, as
``test_bert_provider.py`` does, so no PyTorch is needed. The last class checks
the real notes file against the real weights, when ``SALIENCE_TEST_BERT_MODELS``
names the models folder.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.ai.bert.model_card import ModelCard, load_model_card
from app.ai.bert.model_info import (
    ModelNotes,
    ModelNotesError,
    describe_models,
    load_model_notes,
)
from app.ai.bert.provider import build_bert_bundle
from app.ai.bert.settings import BertSettings
from app.ai.description import EmotionDescription, ModelDescription, ModelSummary, RiskBand
from app.ai.labels import EMOTIONS
from app.ai.mock.provider import create_mock_providers
from app.ai.pipeline import AnalysisPipeline
from app.core.config import get_settings
from tests.unit.test_bert_provider import ScriptedScorer, card_json, write_card

RISK_SHA = ScriptedScorer.risk_weights.sha256
EMOTION_SHA = ScriptedScorer.emotion_weights.sha256

CARD_LIMITATIONS = ["Danger to someone else is usually rated Low by the risk model"]
DESPAIR = "grief, remorse, hopelessness and wishing to die"


def notes_json(card_sha: str, **overrides: Any) -> dict[str, Any]:
    notes: dict[str, Any] = {
        "describes": {
            "risk_weights_sha256": RISK_SHA,
            "emotion_weights_sha256": EMOTION_SHA,
            "model_card_sha256": card_sha,
        },
        "risk_model": {"name": "Risk model v3", "does": "Reads one message."},
        "emotion_model": {"name": "Emotion model v5", "does": "Names eight emotions."},
        "risk_cutoffs_catch": {"High": 0.9, "Medium": 0.97},
        "catches_measured_on": "posts held back from training",
        "cutoffs_reason": "Missing a person at risk costs more than a false alarm.",
        "emotion_meanings": {label: f"what {label} means" for label in EMOTIONS},
        "limitations": ["It reads one message at a time.", "Lonely lowers the rating."],
    }
    notes.update(overrides)
    return notes


def folder_with(tmp_path: Path) -> tuple[Path, str]:
    """A models folder with a card and no notes. Returns it and the card's SHA-256."""
    card_path = write_card(tmp_path, known_limitations=CARD_LIMITATIONS, despair_definition=DESPAIR)
    return tmp_path, hashlib.sha256(card_path.read_bytes()).hexdigest()


def described(folder: Path) -> ModelDescription:
    bert = BertSettings(AI_BERT_MODEL_DIR=folder, _env_file=None)
    pipeline = AnalysisPipeline("bert", build_bert_bundle(ScriptedScorer(), bert))
    assert pipeline.description is not None
    return pipeline.description


# ---------------------------------------------------------------------------
class TestTheCardAlwaysSpeaks:
    def test_without_notes_the_page_shows_the_card_and_nothing_else(self, tmp_path: Path) -> None:
        folder, _ = folder_with(tmp_path)

        description = described(folder)

        assert description.notes == "absent"
        assert description.risk_model == ModelSummary()
        assert description.emotion_model == ModelSummary()
        assert [(band.level, band.cutoff, band.catches) for band in description.risk_bands] == [
            ("High", 0.95, None),
            ("Medium", 0.18, None),
        ]
        assert description.catches_measured_on is None
        assert description.cutoffs_reason is None
        assert [item.emotion for item in description.emotions] == list(EMOTIONS)
        assert {item.emotion: item.cutoff for item in description.emotions} == card_json()[
            "emotion_cutoffs"
        ]
        assert {item.emotion: item.meaning for item in description.emotions} == {
            label: (DESPAIR if label == "Despair" else None) for label in EMOTIONS
        }
        assert description.limitations == tuple(CARD_LIMITATIONS)
        assert description.second_emotion is True

    def test_a_card_without_limitations_or_a_definition_still_loads(self, tmp_path: Path) -> None:
        write_card(tmp_path)

        description = described(tmp_path)

        assert description.limitations == ()
        assert all(item.meaning is None for item in description.emotions)

    def test_the_cut_offs_follow_the_card_not_the_code(self, tmp_path: Path) -> None:
        cutoffs = dict(card_json()["emotion_cutoffs"], Despair=0.42)
        write_card(tmp_path, risk_cutoffs={"High": 0.8, "Medium": 0.3}, emotion_cutoffs=cutoffs)

        description = described(tmp_path)

        assert [band.cutoff for band in description.risk_bands] == [0.8, 0.3]
        assert description.emotions[0] == EmotionDescription(emotion="Despair", cutoff=0.42)


class TestTheNotesSpeakOnlyForTheirFiles:
    def test_current_notes_supply_every_word(self, tmp_path: Path) -> None:
        folder, card_sha = folder_with(tmp_path)
        (folder / "model_info_v5.json").write_text(json.dumps(notes_json(card_sha)), "utf-8")

        description = described(folder)

        assert description.notes == "current"
        assert description.risk_model == ModelSummary(
            name="Risk model v3", does="Reads one message."
        )
        assert description.emotion_model.name == "Emotion model v5"
        assert [band.catches for band in description.risk_bands] == [0.9, 0.97]
        assert description.catches_measured_on == "posts held back from training"
        assert description.cutoffs_reason is not None
        assert description.emotions[3].meaning == "what Sadness means"
        # The notes' list replaces the card's: it is the same list, in plain words.
        assert description.limitations == (
            "It reads one message at a time.",
            "Lonely lowers the rating.",
        )

    def test_a_ten_character_prefix_is_enough(self, tmp_path: Path) -> None:
        folder, card_sha = folder_with(tmp_path)
        notes = notes_json(
            card_sha[:10],
            describes={
                "risk_weights_sha256": RISK_SHA[:10],
                "emotion_weights_sha256": EMOTION_SHA[:10],
                "model_card_sha256": card_sha[:10],
            },
        )
        (folder / "model_info_v5.json").write_text(json.dumps(notes), "utf-8")

        assert described(folder).notes == "current"

    @pytest.mark.parametrize("changed", ["risk", "emotion", "card"])
    def test_notes_for_other_files_are_withheld(self, tmp_path: Path, changed: str) -> None:
        folder, card_sha = folder_with(tmp_path)
        shas = {"risk": RISK_SHA, "emotion": EMOTION_SHA, "card": card_sha}
        shas[changed] = "c" * 64  # retrained weights, or an edited card
        notes = notes_json(
            card_sha,
            describes={
                "risk_weights_sha256": shas["risk"],
                "emotion_weights_sha256": shas["emotion"],
                "model_card_sha256": shas["card"],
            },
        )
        (folder / "model_info_v5.json").write_text(json.dumps(notes), "utf-8")

        description = described(folder)

        assert description.notes == "stale"
        assert description.risk_model == ModelSummary()
        assert [band.catches for band in description.risk_bands] == [None, None]
        assert description.cutoffs_reason is None
        assert description.emotions[3].meaning is None
        assert description.emotions[0].meaning == DESPAIR  # the card's own words
        assert description.limitations == tuple(CARD_LIMITATIONS)

    def test_editing_the_card_after_the_notes_makes_them_stale(self, tmp_path: Path) -> None:
        folder, card_sha = folder_with(tmp_path)
        (folder / "model_info_v5.json").write_text(json.dumps(notes_json(card_sha)), "utf-8")
        assert described(folder).notes == "current"

        write_card(folder, known_limitations=[*CARD_LIMITATIONS, "A new one"])

        assert described(folder).notes == "stale"

    def test_the_notes_file_name_is_a_setting(self, tmp_path: Path) -> None:
        folder, card_sha = folder_with(tmp_path)
        (folder / "notes_v6.json").write_text(json.dumps(notes_json(card_sha)), "utf-8")
        bert = BertSettings(
            AI_BERT_MODEL_DIR=folder, AI_BERT_MODEL_NOTES="notes_v6.json", _env_file=None
        )

        bundle = build_bert_bundle(ScriptedScorer(), bert)

        assert bundle.description is not None
        assert bundle.description.notes == "current"


class TestABadNotesFileStopsTheServer:
    """A notes file is put there on purpose; a mistake in it is found at startup."""

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"emotion_meanings": {"Despair": "x"}}, "no meaning for"),
            ({"risk_cutoffs_catch": {"High": 0.97, "Medium": 0.9}}, "cannot catch fewer"),
            ({"risk_cutoffs_catch": {"High": 0.9}}, "exactly High and Medium"),
            ({"risk_cutoffs_catch": {"High": 0.0, "Medium": 0.9}}, "above 0"),
            ({"limitations": []}, "at least 1 item"),
            ({"limitations": [""]}, "at least 1 character"),
            ({"limitation": ["misspelt"]}, "Extra inputs are not permitted"),
            ({"describes": {"risk_weights_sha256": "abc"}}, "Field required"),
        ],
    )
    def test_an_invalid_file_is_refused_with_its_reason(
        self, tmp_path: Path, change: dict[str, Any], message: str
    ) -> None:
        folder, card_sha = folder_with(tmp_path)
        (folder / "model_info_v5.json").write_text(
            json.dumps(notes_json(card_sha, **change)), "utf-8"
        )
        bert = BertSettings(AI_BERT_MODEL_DIR=folder, _env_file=None)

        with pytest.raises(ModelNotesError, match="model notes") as raised:
            build_bert_bundle(ScriptedScorer(), bert)

        assert message in str(raised.value)

    def test_a_file_that_is_not_json_is_refused(self, tmp_path: Path) -> None:
        folder, _ = folder_with(tmp_path)
        (folder / "model_info_v5.json").write_text("{not json", "utf-8")

        with pytest.raises(ModelNotesError, match="invalid"):
            load_model_notes(folder / "model_info_v5.json")

    def test_an_uppercase_digest_is_refused(self, tmp_path: Path) -> None:
        folder, card_sha = folder_with(tmp_path)
        notes = notes_json(card_sha)
        notes["describes"]["risk_weights_sha256"] = RISK_SHA.upper()
        (folder / "model_info_v5.json").write_text(json.dumps(notes), "utf-8")

        with pytest.raises(ModelNotesError, match="pattern"):
            load_model_notes(folder / "model_info_v5.json")

    def test_no_file_is_not_an_error(self, tmp_path: Path) -> None:
        assert load_model_notes(tmp_path / "model_info_v5.json") is None


class TestTheDescriptionContract:
    def test_the_bands_must_be_high_then_medium_below_it(self) -> None:
        card = ModelCard.model_validate(card_json())
        good = describe_models(card, None, risk_sha="a", emotion_sha="b", card_sha="c")
        data = good.model_dump()

        with pytest.raises(ValidationError, match="High, then Medium"):
            ModelDescription.model_validate(
                {**data, "risk_bands": list(reversed(data["risk_bands"]))}
            )
        with pytest.raises(ValidationError, match="below the High line"):
            ModelDescription.model_validate(
                {
                    **data,
                    "risk_bands": [
                        RiskBand(level="High", cutoff=0.5).model_dump(),
                        RiskBand(level="Medium", cutoff=0.6).model_dump(),
                    ],
                }
            )

    def test_all_eight_emotions_in_order(self) -> None:
        card = ModelCard.model_validate(card_json())
        data = describe_models(card, None, risk_sha="a", emotion_sha="b", card_sha="c").model_dump()

        with pytest.raises(ValidationError, match="all eight"):
            ModelDescription.model_validate({**data, "emotions": data["emotions"][:7]})
        with pytest.raises(ValidationError, match="all eight"):
            ModelDescription.model_validate({**data, "emotions": data["emotions"][::-1]})

    def test_the_mock_describes_nothing(self) -> None:
        pipeline = AnalysisPipeline("mock", create_mock_providers(get_settings()))

        assert pipeline.description is None

    def test_notes_name_their_files_by_digest_prefix(self) -> None:
        notes = ModelNotes.model_validate(notes_json("d" * 64))
        assert notes.describes_files(risk_sha=RISK_SHA, emotion_sha=EMOTION_SHA, card_sha="d" * 64)
        assert not notes.describes_files(
            risk_sha="e" * 64, emotion_sha=EMOTION_SHA, card_sha="d" * 64
        )


# ---------------------------------------------------------------------------
MODELS = os.environ.get("SALIENCE_TEST_BERT_MODELS")


@pytest.mark.skipif(not MODELS, reason="SALIENCE_TEST_BERT_MODELS is not set")
class TestTheRealNotes:
    """The notes shipped beside the real models describe exactly those files.

    Needs no PyTorch: the digests are read from the files, as ``runtime.py``
    reads them at load.
    """

    def test_the_notes_beside_the_models_are_current(self) -> None:
        folder = Path(MODELS or "")
        settings = BertSettings(AI_BERT_MODEL_DIR=folder, _env_file=None)
        card, card_sha = load_model_card(folder / settings.AI_BERT_MODEL_CARD)
        notes = load_model_notes(folder / settings.AI_BERT_MODEL_NOTES)
        assert notes is not None, f"no {settings.AI_BERT_MODEL_NOTES} in {folder}"

        def sha(model: str) -> str:
            digest = hashlib.sha256()
            with (folder / model / "model.safetensors").open("rb") as weights:
                for block in iter(lambda: weights.read(1 << 20), b""):
                    digest.update(block)
            return digest.hexdigest()

        description = describe_models(
            card,
            notes,
            risk_sha=sha(settings.AI_BERT_RISK_MODEL),
            emotion_sha=sha(settings.AI_BERT_EMOTION_MODEL),
            card_sha=card_sha,
        )

        assert description.notes == "current"
        assert [band.cutoff for band in description.risk_bands] == [
            card.risk_cutoffs.high,
            card.risk_cutoffs.medium,
        ]
