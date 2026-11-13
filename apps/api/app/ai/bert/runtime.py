"""Loads the two fine-tuned models and runs forward passes. Nothing else.

The only module in the application that imports PyTorch or Transformers
(backend invariant 4 keeps them inside ``app/ai/``; this keeps them inside one
file of it). It is imported by the provider factory, never at module level, so
the mock never pays for it.

**Integrity.** Each model's ``model.safetensors`` is hashed when it is loaded,
and the digest goes into the component versions. A prediction is therefore
bound to the exact bytes that produced it (ADR-037), and replacing the weights
with a retrained file registers new ``model_versions`` rows instead of being
recorded under the old name.

**Concurrency.** The analysis service runs the pipeline on worker threads, so
two analyses can reach here at once. Forward passes are serialised by a lock:
on a CPU two concurrent passes only fight over the same cores, and serialising
them keeps per-request latency predictable.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Final

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from app.ai.bert.scorer import WeightsIdentity
from app.ai.labels import EMOTIONS

#: Texts per forward pass. Explaining a 60-word turn takes two passes per model.
BATCH_SIZE: Final[int] = 32

#: The binary risk head: output 0 is "not at risk", output 1 is "at risk".
RISK_OUTPUTS: Final[int] = 2

_HASH_CHUNK: Final[int] = 1 << 20


class ModelLoadError(RuntimeError):
    """A model directory is missing, incomplete, or not the expected shape."""


def _digest(weights: Path) -> str:
    sha = hashlib.sha256()
    with weights.open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            sha.update(chunk)
    return sha.hexdigest()


class _Classifier:
    """One tokenizer and one sequence-classification head, in evaluation mode."""

    def __init__(self, directory: Path, *, outputs: int, max_tokens: int) -> None:
        weights = directory / "model.safetensors"
        if not weights.is_file():
            raise ModelLoadError(f"{directory} has no model.safetensors")
        self.identity = WeightsIdentity(label=directory.name, sha256=_digest(weights))
        try:
            self._tokenizer = AutoTokenizer.from_pretrained(str(directory))
            self._model = AutoModelForSequenceClassification.from_pretrained(str(directory))
        except (OSError, ValueError) as exc:
            raise ModelLoadError(f"cannot load the model in {directory}: {exc}") from exc
        found = int(self._model.config.num_labels)
        if found != outputs:
            raise ModelLoadError(
                f"{directory} has {found} outputs; this provider expects {outputs}"
            )
        self._model.eval()
        self._max_tokens = max_tokens
        mask, unknown = self._tokenizer.mask_token, self._tokenizer.unk_token
        if not isinstance(mask, str) or not isinstance(unknown, str):
            raise ModelLoadError(f"the tokenizer in {directory} has no mask or unknown token")
        self.placeholders: tuple[str, ...] = (mask, unknown)

    def logits(self, texts: Sequence[str]) -> list[list[float]]:
        rows: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = list(texts[start : start + BATCH_SIZE])
            encoded = self._tokenizer(
                batch,
                truncation=True,
                max_length=self._max_tokens,
                padding=True,
                return_tensors="pt",
            )
            with torch.inference_mode():
                output = self._model(**encoded).logits
            rows.extend([float(value) for value in row] for row in output.tolist())
        return rows


class TorchScorer:
    """The ``Scorer`` backed by the two fine-tuned models on the CPU."""

    def __init__(
        self,
        risk_dir: Path,
        emotion_dir: Path,
        *,
        risk_max_tokens: int,
        emotion_max_tokens: int,
        threads: int,
    ) -> None:
        if threads > 0:
            torch.set_num_threads(threads)
        self._risk = _Classifier(risk_dir, outputs=RISK_OUTPUTS, max_tokens=risk_max_tokens)
        self._emotion = _Classifier(
            emotion_dir, outputs=len(EMOTIONS), max_tokens=emotion_max_tokens
        )
        self.risk_weights = self._risk.identity
        self.emotion_weights = self._emotion.identity
        self.placeholders = self._risk.placeholders
        if self._emotion.placeholders != self.placeholders:
            raise ModelLoadError(
                "the risk and emotion tokenizers disagree on their mask and unknown "
                f"tokens ({self.placeholders} and {self._emotion.placeholders})"
            )
        self._lock = threading.Lock()

    def risk_logits(self, texts: Sequence[str]) -> list[float]:
        with self._lock:
            rows = self._risk.logits(texts)
        return [row[1] - row[0] for row in rows]

    def emotion_logits(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        with self._lock:
            rows = self._emotion.logits(texts)
        return [tuple(row) for row in rows]
