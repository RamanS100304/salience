"""Assembles the BERT provider bundle. The only thing ``registry.py`` knows of it.

Loading happens here, once per process (the lifespan builds the pipeline at
startup), so the first analysis does not pay for it and a missing model stops
the process at startup with a message saying what is missing — the same
fail-fast rule as an unknown ``AI_PROVIDER`` (ADR-038).
"""

from __future__ import annotations

from app.ai.bert.components import (
    BertDistressClassifier,
    BertEmotionClassifier,
    OcclusionExplainer,
)
from app.ai.bert.model_card import load_model_card
from app.ai.bert.model_info import describe_models, load_model_notes
from app.ai.bert.scorer import Scorer
from app.ai.bert.settings import BertSettings
from app.ai.pipeline import ProviderBundle
from app.core.config import Settings


class BertProviderError(RuntimeError):
    """The BERT provider cannot start: a dependency, a folder or a file is missing."""


def build_bert_bundle(scorer: Scorer, bert: BertSettings) -> ProviderBundle:
    """The three components over any ``Scorer``. Tests pass a scripted one."""
    card, card_sha = load_model_card(bert.AI_BERT_MODEL_DIR / bert.AI_BERT_MODEL_CARD)
    notes = load_model_notes(bert.AI_BERT_MODEL_DIR / bert.AI_BERT_MODEL_NOTES)
    return ProviderBundle(
        distress=BertDistressClassifier(scorer, card, card_sha),
        emotion=BertEmotionClassifier(scorer, card, card_sha),
        explainability=OcclusionExplainer(scorer),
        description=describe_models(
            card,
            notes,
            risk_sha=scorer.risk_weights.sha256,
            emotion_sha=scorer.emotion_weights.sha256,
            card_sha=card_sha,
        ),
    )


def create_bert_providers(settings: Settings, bert: BertSettings | None = None) -> ProviderBundle:
    """Load both models from ``AI_BERT_MODEL_DIR`` and build the bundle."""
    del settings  # Everything this provider needs is in its own settings.
    if bert is None:
        try:
            bert = BertSettings()  # read from .env and the environment
        except ValueError as exc:
            raise BertProviderError(
                "AI_PROVIDER=bert needs AI_BERT_MODEL_DIR: the folder that holds "
                f"risk_v3_aug, emotion_v5 and model_card_v5.json ({exc})"
            ) from exc

    root = bert.AI_BERT_MODEL_DIR
    if not root.is_dir():
        raise BertProviderError(f"AI_BERT_MODEL_DIR={root} is not a folder")

    try:
        from app.ai.bert.runtime import TorchScorer  # noqa: PLC0415 — keeps torch optional
    except ImportError as exc:
        raise BertProviderError(
            'AI_PROVIDER=bert needs PyTorch and Transformers: pip install -e ".[bert]" '
            f"in apps/api ({exc})"
        ) from exc

    scorer = TorchScorer(
        root / bert.AI_BERT_RISK_MODEL,
        root / bert.AI_BERT_EMOTION_MODEL,
        risk_max_tokens=bert.AI_BERT_RISK_MAX_TOKENS,
        emotion_max_tokens=bert.AI_BERT_EMOTION_MAX_TOKENS,
        threads=bert.AI_BERT_THREADS,
    )
    return build_bert_bundle(scorer, bert)
