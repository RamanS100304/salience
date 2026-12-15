"""
prepare_data.py - builds CLEAN training files for the two tasks.

Why this exists
  Your old master file stacked two datasets and filled the unknown labels with 0.
  This script keeps the two tasks SEPARATE, so no label is ever guessed.

  Task 1  EMOTION   (GoEmotions only, 8 labels, multi-label)
  Task 2  SUICIDE   (Kaggle only, yes/no, length-matched)

  External TEST sets (never used for training, only for checking the model):
  SDCNL     r/SuicideWatch vs r/depression  (can it tell suicidal from depressed?)
  C-SSRS    500 Reddit users labelled by psychiatrists (expert labels)

Run (from any folder):
  python prepare_data.py emotion  <goemotions_data_folder>  <output_folder>
  python prepare_data.py suicide  <Suicide_Detection.csv>   <output_folder>
  python prepare_data.py sdcnl    <SDCNL combined-set.csv>  <output_folder>
  python prepare_data.py cssrs    <500_Reddit_users_posts_labels.csv>  <output_folder>

  <goemotions_data_folder> is the 'data' folder of the GoEmotions archive,
  the one that contains train.tsv, dev.tsv, test.tsv and emotions.txt.

  ORDER: build 'suicide' BEFORE 'sdcnl' and 'cssrs' (into the same output
  folder). The test-set builders remove any post that is also in training.

  RULE: every suicide-task file (train or test) goes through the SAME cleaning
  (clean_text + fix_glued), so the model never sees two different "styles".

It never changes your original files. It only writes new ones.
Needs: pip install pandas numpy
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42

# ----------------------------------------------------------------------------
# THE MAPPING. This is the table you must be able to explain to your sir.
# Left side = your 8 labels. Right side = the original GoEmotions emotions.
# Original emotions NOT listed anywhere (approval, caring, confusion, curiosity,
# desire, embarrassment, realization, relief, surprise) are not used. A text
# whose ONLY emotions are unused ones is dropped, not labelled 'Neutral'.
# ----------------------------------------------------------------------------
MAPPING = {
    "Despair": ["disappointment", "grief", "remorse"],
    "Anxiety": ["nervousness"],
    "Anger": ["anger", "annoyance", "disapproval", "disgust"],
    "Sadness": ["sadness"],
    "Fear": ["fear"],
    "Hope": ["optimism"],
    "Neutral": ["neutral"],
    "Joy": ["admiration", "amusement", "excitement", "gratitude", "joy", "love", "pride"],
}
EMOTIONS = list(MAPPING)


def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip()


# ----------------------------------------------------------------------------
# FORMAT SHORTCUT FIX (added 14 Oct 2026)
# In the Kaggle file most SUICIDE posts have the title glued to the body with
# no space: "I'm sorryI'm sorry...", "I think I'm ready.Im older...".
# Before this fix: 82% of suicide posts vs 3% of non-suicide posts had a glued
# join near the start, and the rule "glued => suicide" alone scored 89% test
# accuracy without reading any words. A model could learn that instead of
# the meaning. Real chat messages in the app never have this pattern.
# Fix: put a space back (1) where a small letter runs into a capital letter,
# (2) where . ? ! , ; : ) ] ” * runs into a letter, (3) where a digit runs into
# a capitalised word. Applied to BOTH classes identically.
# Apostrophes are NOT touched, so "don't" stays "don't".
# Limit: a join where both sides are small letters ("helpi can't") cannot be
# detected and stays as it is.
# ----------------------------------------------------------------------------
def fix_glued(s: str) -> str:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)
    s = re.sub(r"([.?!,;:)\]”*])([A-Za-z])", r"\1 \2", s)
    s = re.sub(r"([0-9])([A-Z][a-z])", r"\1 \2", s)
    return s


def prep_suicide_text(s: str) -> str:
    """The one cleaning used for every suicide-task text, train AND test."""
    return fix_glued(clean_text(s))


def build_emotion(data_dir: Path, out_dir: Path) -> None:
    names = (data_dir / "emotions.txt").read_text().split()
    to_mine = {orig: mine for mine, origs in MAPPING.items() for orig in origs}
    parts = []
    for split, fname in [("train", "train.tsv"), ("val", "dev.tsv"), ("test", "test.tsv")]:
        raw = pd.read_csv(data_dir / fname, sep="\t", header=None, names=["text", "ids", "id"])
        rows = []
        for text, ids in zip(raw["text"], raw["ids"]):
            mine = {to_mine[names[int(i)]] for i in str(ids).split(",") if names[int(i)] in to_mine}
            if not mine:
                continue
            rows.append({"text": clean_text(text), **{e: int(e in mine) for e in EMOTIONS}, "split": split})
        parts.append(pd.DataFrame(rows))
    df = pd.concat(parts, ignore_index=True)

    # A sentence must live in ONE split only. Keep the first split it appears in
    # (test beats val beats train, so the test set stays untouched).
    order = {"test": 0, "val": 1, "train": 2}
    df = df.assign(_o=df["split"].map(order)).sort_values("_o", kind="stable").drop_duplicates("text").drop(columns="_o")
    df = df.sample(frac=1.0, random_state=SEED).reset_index(drop=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_dir / "emotion_clean.csv", index=False, encoding="utf-8")
    print(f"emotion_clean.csv  rows={len(df)}  unique texts={df['text'].nunique()}")
    print(df["split"].value_counts().to_string())
    print("\nlabel counts per split (a text can carry more than one label):")
    print(df.groupby("split")[EMOTIONS].sum().T.to_string())
    print(f"\nmulti-label texts: {(df[EMOTIONS].sum(axis=1) > 1).mean() * 100:.1f}%")


def build_suicide(csv_path: Path, out_dir: Path) -> None:
    rng = np.random.default_rng(SEED)
    df = pd.read_csv(csv_path)
    df = df.rename(columns={"class": "label_name"})[["text", "label_name"]]
    df["text"] = df["text"].map(prep_suicide_text)
    df["label"] = (df["label_name"] == "suicide").astype(int)
    df = df[df["text"].str.len() > 0]

    # remove copies; if the same text has both labels, drop it completely
    df["key"] = df["text"].str.lower()
    conflict = df.groupby("key")["label"].nunique()
    df = df[~df["key"].isin(conflict[conflict > 1].index)].drop_duplicates("key")
    df["words"] = df["text"].str.split().str.len()
    print(f"after removing duplicates: {len(df)} rows")
    print("median words before matching:",
          df.groupby("label")["words"].median().rename({0: "non-suicide", 1: "suicide"}).to_dict())

    # LENGTH MATCHING: inside every length band, take the same number of posts
    # from each class. Now length alone tells the model nothing.
    edges = [0, 10, 20, 30, 50, 80, 120, 200, 400, np.inf]
    df["band"] = pd.cut(df["words"], bins=edges, labels=False, include_lowest=True)
    picked = []
    for _, g in df.groupby("band"):
        n = int(g.groupby("label").size().min()) if g["label"].nunique() == 2 else 0
        for lab in (0, 1):
            picked.append(g[g["label"] == lab].sample(n=n, random_state=SEED) if n else g.iloc[0:0])
    m = pd.concat(picked)
    # NOTE: no size cap. Everything that survives length matching is kept.
    m = m.sample(frac=1.0, random_state=SEED).reset_index(drop=True)

    # 80 / 10 / 10 split, same ratio of classes in each
    split = np.empty(len(m), dtype=object)
    for lab in (0, 1):
        idx = rng.permutation(np.where(m["label"].to_numpy() == lab)[0])
        a, b = int(0.8 * len(idx)), int(0.9 * len(idx))
        split[idx[:a]], split[idx[a:b]], split[idx[b:]] = "train", "val", "test"
    m["split"] = split

    out_dir.mkdir(parents=True, exist_ok=True)
    cols = ["text", "label", "split", "words"]
    m[cols].to_csv(out_dir / "suicide_clean.csv", index=False, encoding="utf-8")
    print(f"\nsuicide_clean.csv  rows={len(m)}   (FULL length-matched pool: use for final training)")
    print(m.groupby(["split", "label"]).size().unstack().to_string())

    # A small copy for quick experiments (about 40,000 rows, same splits, same balance).
    # Debug on this one in minutes, then train the final model on the full file.
    small = m.groupby(["split", "label"], group_keys=False).sample(frac=40000 / len(m), random_state=SEED)
    small[cols].to_csv(out_dir / "suicide_small.csv", index=False, encoding="utf-8")
    print(f"\nsuicide_small.csv  rows={len(small)}   (quick experiments only)")
    print("\nmedian words AFTER matching:",
          m.groupby("label")["words"].median().rename({0: "non-suicide", 1: "suicide"}).to_dict())


def _norm(s: pd.Series) -> pd.Series:
    """Lower-case, letters/digits only: finds the same post even if punctuation differs."""
    return s.astype(str).str.lower().str.replace(r"[^a-z0-9 ]", "", regex=True).str.split().str.join(" ")


def drop_training_overlap(df: pd.DataFrame, out_dir: Path, name: str) -> pd.DataFrame:
    """A test post that is also in the TRAINING rows would let the model 'remember'
    the answer. Remove such posts. Needs suicide_clean.csv to be built first."""
    train_file = out_dir / "suicide_clean.csv"
    if not train_file.exists():
        raise SystemExit(f"Build suicide_clean.csv into {out_dir} first, then build {name}.")
    tr = pd.read_csv(train_file)
    seen = set(_norm(tr.loc[tr["split"] == "train", "text"]))
    hit = _norm(df["text"]).isin(seen)
    print(f"{name}: removed {int(hit.sum())} posts that also appear in the training data")
    return df[~hit].copy()


def build_sdcnl(csv_path: Path, out_dir: Path) -> None:
    """SDCNL (Haque et al., 2021): 1,895 posts. label 1 = r/SuicideWatch,
    label 0 = r/depression. A TEST set only: every negative here is a sad,
    depressed post, which the Kaggle training data almost never contains."""
    df = pd.read_csv(csv_path)
    body = df["selftext"].fillna("").astype(str).replace("emptypost", "")
    df["text"] = (df["title"].fillna("").astype(str) + " " + body).map(prep_suicide_text)
    df["label"] = df["is_suicide"].astype(int)
    df["source"] = df["label"].map({1: "r/SuicideWatch", 0: "r/depression"})
    df = df[df["text"].str.len() > 0]
    df["key"] = df["text"].str.lower()
    conflict = df.groupby("key")["label"].nunique()
    df = df[~df["key"].isin(conflict[conflict > 1].index)].drop_duplicates("key")
    df["words"] = df["text"].str.split().str.len()
    df["split"] = "test"
    df = drop_training_overlap(df, out_dir, "sdcnl_test.csv")
    # usernames and URLs are deliberately NOT kept
    cols = ["text", "label", "source", "split", "words"]
    out_dir.mkdir(parents=True, exist_ok=True)
    df[cols].to_csv(out_dir / "sdcnl_test.csv", index=False, encoding="utf-8")
    print(f"sdcnl_test.csv  rows={len(df)}")
    print(df["source"].value_counts().to_string())
    print("median words:", df.groupby("source")["words"].median().to_dict())


# ----------------------------------------------------------------------------
# Reddit C-SSRS (Gaur et al., 2019): 500 Reddit users, each labelled by
# PSYCHIATRISTS on the Columbia Suicide Severity Rating Scale:
#   Supportive < Indicator < Ideation < Behavior < Attempt
# The label belongs to the USER, not to each post. So we keep one row per post
# with its user id, and the notebook scores a user from all of their posts.
# Binary rule used here (stated, and can be changed):
#   suicidal (1) = Ideation, Behavior, Attempt
#   not      (0) = Supportive, Indicator
# Two problems in the published file (found 14 Oct 2026):
#   1. 28 users' post lists were cut at 32,759 characters (Excel's cell limit).
#      We keep every complete post and drop only the half-cut last one.
#   2. The authors auto-replaced words with medical terms, often wrongly:
#      "like" -> "Hyperactive behavior", "week" -> "Asthenia",
#      "mean" -> "Irritable Mood", "very" -> "Tired". About 16% of posts.
#      We do NOT guess the original words. We FLAG those posts (has_word_swaps)
#      so results can be reported on all posts AND on the unflagged ones.
# ----------------------------------------------------------------------------
CSSRS_SUICIDAL = {"Ideation", "Behavior", "Attempt"}
CSSRS_SWAPS = (r"Hyperactive behavior|Asthenia|Irritable Mood|Left Ventricular|"
               r"\b(?:Hypersomnia|Ventricular|Dysfunction|Ache|Exhaustion|Nausea|Abnormal|Depressed mood)\b")


def _parse_post_list(raw: str) -> tuple[list, bool]:
    import ast
    try:
        return list(ast.literal_eval(raw)), False
    except (ValueError, SyntaxError):
        cut = max(raw.rfind("', '"), raw.rfind('", "'), raw.rfind("', \""), raw.rfind("\", '"))
        return (list(ast.literal_eval(raw[:cut + 1] + "]")) if cut > 0 else []), True


def build_cssrs(csv_path: Path, out_dir: Path) -> None:
    src = pd.read_csv(csv_path)
    rows = []
    for user, raw, level in zip(src["User"], src["Post"], src["Label"]):
        posts, truncated = _parse_post_list(str(raw))
        for i, post in enumerate(posts):
            rows.append({"user": user, "post_index": i, "text": prep_suicide_text(post),
                         "cssrs_level": level, "label": int(level in CSSRS_SUICIDAL),
                         "user_list_truncated": int(truncated)})
    df = pd.DataFrame(rows)
    df = df[df["text"].str.len() > 0].copy()
    df["has_word_swaps"] = df["text"].str.contains(CSSRS_SWAPS, regex=True).astype(int)
    df["words"] = df["text"].str.split().str.len()
    df["split"] = "test"
    df = drop_training_overlap(df, out_dir, "cssrs_test.csv")
    df.to_csv(out_dir / "cssrs_test.csv", index=False, encoding="utf-8")
    users = df.groupby("user").first()
    print(f"cssrs_test.csv  posts={len(df)}  users={df['user'].nunique()}")
    print("users per level:", users["cssrs_level"].value_counts().to_dict())
    print("users per binary label:", users["label"].value_counts().rename({0: "not", 1: "suicidal"}).to_dict())
    print(f"posts with word swaps: {df['has_word_swaps'].mean():.1%}   "
          f"users with truncated lists: {int(users['user_list_truncated'].sum())}")
    print("median words per post:", df["words"].median())


if __name__ == "__main__":
    builders = {"emotion": build_emotion, "suicide": build_suicide,
                "sdcnl": build_sdcnl, "cssrs": build_cssrs}
    if len(sys.argv) != 4 or sys.argv[1] not in builders:
        raise SystemExit(__doc__)
    task, src, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    builders[task](src, out)
