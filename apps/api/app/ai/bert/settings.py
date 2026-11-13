"""Configuration that only the BERT provider reads.

Kept inside the provider's package (registry docstring, swap procedure): the
application's ``Settings`` knows nothing about model directories, so adding
this provider changed no file outside ``app/ai/``.

Read from the same ``apps/api/.env`` as everything else, and from the
environment. Only ``AI_BERT_MODEL_DIR`` is required; the rest default to the
release that was evaluated (risk v3, emotion v5, model card v5).
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import API_ROOT


class BertSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(API_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    #: The folder holding both model directories and the model card,
    #: e.g. ``C:\Users\raman\Desktop\New folder\models``.
    AI_BERT_MODEL_DIR: Path

    #: Sub-folders and file inside ``AI_BERT_MODEL_DIR``.
    AI_BERT_RISK_MODEL: str = Field(default="risk_v3_aug", min_length=1)
    AI_BERT_EMOTION_MODEL: str = Field(default="emotion_v5", min_length=1)
    AI_BERT_MODEL_CARD: str = Field(default="model_card_v5.json", min_length=1)
    #: The plain-language notes beside the card (M9, ADR-080). Optional: when
    #: the file is not there, the Model Information page shows the card alone.
    AI_BERT_MODEL_NOTES: str = Field(default="model_info_v5.json", min_length=1)

    #: Longest input each model reads, in word pieces. The risk model was
    #: evaluated at 256, the emotion model's cut-offs were chosen on short
    #: GoEmotions comments; 128 covers any chat turn.
    AI_BERT_RISK_MAX_TOKENS: int = Field(default=256, ge=16, le=512)
    AI_BERT_EMOTION_MAX_TOKENS: int = Field(default=128, ge=16, le=512)

    #: CPU threads PyTorch may use. 0 keeps PyTorch's own default.
    AI_BERT_THREADS: int = Field(default=0, ge=0, le=64)
