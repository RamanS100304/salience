"""
model_demo.py - run Salience's two trained models on their own, without the web app.

Shows, for any sentence you type:
  * the risk level (High / Medium / Low) and the model's probability,
  * the main emotion (and a second one when it is strong), with all eight scores,
  * the words that drove the rating (occlusion: each word is replaced by [MASK] and
    by [UNK], both models are re-run, and the change in the score is averaged).

The rules are the same ones the app uses (apps/api/app/ai/bert/components.py):
the cut-offs come from model_card_v5.json, emotions are eight independent
probabilities, and a word counts if its effect is at least 0.15.

Run it with the API's Python, which already has PyTorch and Transformers:

    cd C:\\Users\\raman\\Desktop\\Salience
    .\\apps\\api\\.venv\\Scripts\\python.exe "..\\New folder\\model_demo\\model_demo.py"

Then type a sentence and press Enter. An empty line or Ctrl+C quits.
You can also give one sentence directly:

    .\\apps\\api\\.venv\\Scripts\\python.exe "..\\New folder\\model_demo\\model_demo.py" "I feel hopeless and trapped"

By default it looks for the models in C:\\Users\\raman\\Desktop\\Salience\\models.
Another folder:  --models "D:\\path\\to\\models"
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer
from transformers.utils import logging as hf_logging

hf_logging.set_verbosity_error()      # keep the output clean
hf_logging.disable_progress_bar()

EMOTIONS = ["Despair", "Anxiety", "Anger", "Sadness", "Fear", "Hope", "Neutral", "Joy"]
RISK_MAX_TOKENS = 256      # same as the app (AI_BERT_RISK_MAX_TOKENS)
EMOTION_MAX_TOKENS = 128   # same as the app (AI_BERT_EMOTION_MAX_TOKENS)
MIN_WEIGHT = 0.15          # smallest effect that makes a word count
MAX_HIGHLIGHTS = 6         # most words shown
MAX_OCCLUDED_WORDS = 120
WORD = re.compile(r"[^\W_]+(?:['\u2019\-][^\W_]+)*")
# Common words never highlighted (same list as the app). Negations are deliberately absent.
FUNCTION_WORDS = {
    "a", "an", "the", "and", "or", "but", "so", "if", "then", "than", "as",
    "of", "to", "in", "on", "at", "by", "for", "with", "from", "about", "into",
    "i", "me", "my", "mine", "myself", "you", "your", "yours", "he", "him", "his",
    "she", "her", "hers", "it", "its", "we", "us", "our", "they", "them", "their",
    "this", "that", "these", "those", "is", "am", "are", "was", "were", "be",
    "been", "being", "do", "does", "did", "have", "has", "had", "i'm", "i\u2019m",
    "it's", "it\u2019s", "i've", "i\u2019ve", "just", "there", "here", "what", "which",
    "who", "when", "where", "how", "all", "some", "any", "very", "really", "too",
    "feel", "feels", "felt", "feeling", "thing", "things", "get", "gets", "got",
    "might", "since",
}


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x)) if x >= 0 else math.exp(x) / (1.0 + math.exp(x))


class Model:
    """One tokenizer and one classification head, in evaluation mode."""

    def __init__(self, folder: Path, max_tokens: int, outputs: int) -> None:
        if not (folder / "model.safetensors").is_file():
            sys.exit(f"Cannot find {folder / 'model.safetensors'}. Check the --models folder.")
        self.tok = AutoTokenizer.from_pretrained(str(folder))
        self.model = AutoModelForSequenceClassification.from_pretrained(str(folder)).eval()
        if self.model.config.num_labels != outputs:
            sys.exit(f"{folder.name} has {self.model.config.num_labels} outputs, expected {outputs}.")
        self.max_tokens = max_tokens

    def logits(self, texts: list[str]) -> list[list[float]]:
        rows: list[list[float]] = []
        for start in range(0, len(texts), 32):
            batch = self.tok(texts[start:start + 32], truncation=True, max_length=self.max_tokens,
                             padding=True, return_tensors="pt")
            with torch.inference_mode():
                rows.extend(self.model(**batch).logits.tolist())
        return rows


class Salience:
    def __init__(self, models_dir: Path) -> None:
        card_path = models_dir / "model_card_v5.json"
        if not card_path.is_file():
            sys.exit(f"Cannot find {card_path}. Check the --models folder.")
        card = json.loads(card_path.read_text(encoding="utf-8"))
        self.high = float(card["risk_cutoffs"]["High"])
        self.medium = float(card["risk_cutoffs"]["Medium"])
        self.emotion_cutoffs = [float(card["emotion_cutoffs"][e]) for e in EMOTIONS]
        if list(card.get("labels", EMOTIONS)) != EMOTIONS:
            sys.exit("The model card's emotion order is not the expected one.")
        print("Loading the models (about 20 seconds the first time)...")
        self.risk = Model(models_dir / "risk_v3_aug", RISK_MAX_TOKENS, outputs=2)
        self.emotion = Model(models_dir / "emotion_v5", EMOTION_MAX_TOKENS, outputs=len(EMOTIONS))
        self.placeholders = [self.risk.tok.mask_token, self.risk.tok.unk_token]
        print(f"Loaded: risk_v3_aug and emotion_v5 from {models_dir}")
        print(f"Risk cut-offs from the model card: High >= {self.high}, Medium >= {self.medium}\n")

    # --- scores -------------------------------------------------------------------------
    def risk_logits(self, texts: list[str]) -> list[float]:
        return [row[1] - row[0] for row in self.risk.logits(texts)]   # log-odds of "at risk"

    def emotion_logits(self, texts: list[str]) -> list[list[float]]:
        return self.emotion.logits(texts)

    # --- rules (as in the app) -------------------------------------------------------------
    def band(self, p: float) -> str:
        return "High" if p >= self.high else "Medium" if p >= self.medium else "Low"

    def main_emotion(self, probs: list[float]) -> str:
        best, best_p = "Neutral", -1.0
        for label, p, cut in zip(EMOTIONS, probs, self.emotion_cutoffs):
            if p >= cut and p > best_p:
                best, best_p = label, p
        return best

    def second_emotion(self, probs: list[float], primary: str) -> str | None:
        if primary == "Neutral":
            return None
        best, best_p = None, -1.0
        for label, p, cut in zip(EMOTIONS, probs, self.emotion_cutoffs):
            if label in (primary, "Neutral") or p < cut:
                continue
            if p > best_p:
                best, best_p = label, p
        return best

    def explain(self, text: str, level: str, emotion: str) -> list[tuple[str, float, str]]:
        words = [m for m in WORD.finditer(text) if m.group().lower() not in FUNCTION_WORDS]
        words = words[:MAX_OCCLUDED_WORDS]
        if not words:
            return []
        variants = [text]
        for ph in self.placeholders:
            variants += [text[:m.start()] + ph + text[m.end():] for m in words]
        risk = self.risk_logits(variants)
        emo_index = EMOTIONS.index(emotion)
        emo = [row[emo_index] for row in self.emotion_logits(variants)] if emotion != "Neutral" else []

        def change(scores: list[float], i: int) -> float:
            n = len(words)
            replaced = [scores[1 + r * n + i] for r in range(len(self.placeholders))]
            return scores[0] - sum(replaced) / len(replaced)

        flagged = level != "Low"
        chosen: list[tuple[str, float, str]] = []
        for i, m in enumerate(words):
            w = math.tanh(change(risk, i) / 2)          # a log-odds change squashed to -1..1
            if flagged and w >= MIN_WEIGHT:
                chosen.append((m.group(), w, "raised the risk"))
            elif not flagged and w <= -MIN_WEIGHT:
                chosen.append((m.group(), w, "lowered the risk"))
            elif emo:
                we = math.tanh(change(emo, i) / 2)
                if we >= MIN_WEIGHT:
                    chosen.append((m.group(), we, f"pointed to {emotion}"))
        if len(chosen) > MAX_HIGHLIGHTS:
            keep = sorted(range(len(chosen)), key=lambda k: abs(chosen[k][1]), reverse=True)[:MAX_HIGHLIGHTS]
            chosen = [chosen[k] for k in sorted(keep)]   # back in reading order
        return chosen

    # --- one analysis -------------------------------------------------------------------
    def analyse(self, text: str) -> None:
        start = time.perf_counter()
        p = sigmoid(self.risk_logits([text])[0])
        level = self.band(p)
        probs = [sigmoid(x) for x in self.emotion_logits([text])[0]]
        emotion = self.main_emotion(probs)
        second = self.second_emotion(probs, emotion)
        words = self.explain(text, level, emotion)
        seconds = time.perf_counter() - start

        print("-" * 64)
        print(f"Message : {text}")
        print(f"Risk    : {level}   (probability of risk = {p:.3f})")
        line = f"Emotion : {emotion} {probs[EMOTIONS.index(emotion)]:.2f}"
        if second:
            line += f",  also {second} {probs[EMOTIONS.index(second)]:.2f}"
        print(line)
        print("Emotion scores (each 0-1, judged separately):")
        for label, prob, cut in zip(EMOTIONS, probs, self.emotion_cutoffs):
            bar = "#" * round(prob * 30)
            mark = "  <- above its cut-off" if prob >= cut else ""
            print(f"   {label:<8} {prob:.2f} {bar}{mark}")
        if words:
            print("Words that drove the rating:")
            for word, weight, why in words:
                print(f"   {word:<16} {weight:+.2f}  {why}")
        else:
            print("Words that drove the rating: none strong enough to show")
        print(f"Time    : {seconds:.1f} s")
        print("Decision support only, not a diagnosis.")
        print("-" * 64 + "\n")


def main() -> None:
    default = Path(__file__).resolve().parents[2] / "Salience" / "models"
    parser = argparse.ArgumentParser(description="Run Salience's trained models on a sentence.")
    parser.add_argument("text", nargs="*", help="a sentence to analyse (optional)")
    parser.add_argument("--models", type=Path, default=default, help=f"models folder (default: {default})")
    args = parser.parse_args()

    torch.set_num_threads(max(1, torch.get_num_threads()))
    app = Salience(args.models)
    if args.text:
        app.analyse(" ".join(args.text))
        return
    print("Type a sentence and press Enter (empty line to quit).")
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            break
        app.analyse(text)


if __name__ == "__main__":
    main()
