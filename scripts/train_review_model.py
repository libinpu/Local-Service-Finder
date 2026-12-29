"""Train and evaluate the fictional review classifier without near-duplicate leakage."""
import csv
from pathlib import Path
import re

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                             precision_score, recall_score)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data" / "review_samples.csv"
MODEL_PATH = ROOT / "models" / "fake_review_model.joblib"
REPORT_PATH = ROOT / "docs" / "review_model_report.md"
SIMILARITY_THRESHOLD = 0.90


def _groups_for(texts, declared_groups):
    """Union declared copy sets and character-level near duplicates before splitting."""
    parent = list(range(len(texts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[b] = a

    first_by_declared = {}
    for i, group in enumerate(declared_groups):
        if group and not str(group).startswith("unique-"):
            if group in first_by_declared:
                union(i, first_by_declared[group])
            else:
                first_by_declared[group] = i

    chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(4, 5), min_df=1).fit_transform(texts)
    similarities = (chars @ chars.T).tocoo()
    for left, right, similarity in zip(similarities.row, similarities.col, similarities.data):
        if left < right and similarity >= SIMILARITY_THRESHOLD:
            union(int(left), int(right))
    roots = [find(i) for i in range(len(texts))]
    root_ids = {root: number for number, root in enumerate(sorted(set(roots)))}
    return np.asarray([root_ids[root] for root in roots], dtype=int)


def _pipeline():
    return Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True,
                                 strip_accents="unicode", lowercase=True)),
        ("classifier", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
    ])


def _metrics(actual, predicted):
    return {
        "accuracy": accuracy_score(actual, predicted),
        "precision": precision_score(actual, predicted, zero_division=0),
        "recall": recall_score(actual, predicted, zero_division=0),
        "f1": f1_score(actual, predicted, zero_division=0),
    }


def main():
    with DATASET.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    required = {"text", "label", "language", "source", "near_duplicate_group"}
    if len(rows) < 600 or not required.issubset(rows[0]):
        raise SystemExit("Dataset must have 600+ rows with text, label, language, source and near_duplicate_group columns.")
    if any(row["source"].strip().lower() != "synthetic" for row in rows):
        raise SystemExit("Only clearly labelled synthetic rows are accepted by this demonstration trainer.")
    texts = [row["text"].strip() for row in rows]
    labels = np.asarray([1 if row["label"].strip().lower() == "fake" else 0 for row in rows], dtype=int)
    languages = [row["language"].strip() for row in rows]
    declared_groups = [row["near_duplicate_group"].strip() for row in rows]
    groups = _groups_for(texts, declared_groups)

    # Group near-duplicates before splitting. Reserve the prelabelled challenge
    # groups entirely for the test set, then stratify the remaining grouped rows.
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    reserved_roots = {groups[i] for i, name in enumerate(declared_groups) if name.startswith("challenge-")}
    forced_test = np.asarray([i for i, group in enumerate(groups) if group in reserved_roots], dtype=int)
    remaining = np.asarray([i for i, group in enumerate(groups) if group not in reserved_roots], dtype=int)
    remaining_train, remaining_test = next(splitter.split(
        [texts[i] for i in remaining], labels[remaining], groups[remaining]))
    train_idx = remaining[remaining_train]
    test_idx = np.concatenate([forced_test, remaining[remaining_test]])
    train_text = [texts[i] for i in train_idx]
    train_y, train_groups = labels[train_idx], groups[train_idx]
    test_text, test_y = [texts[i] for i in test_idx], labels[test_idx]
    if set(groups[train_idx]).intersection(set(groups[test_idx])):
        raise RuntimeError("Near-duplicate group crossed the holdout boundary.")

    cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=2026)
    fold_values = {name: [] for name in ("accuracy", "precision", "recall", "f1")}
    for fit_idx, valid_idx in cv.split(train_text, train_y, train_groups):
        fold_model = _pipeline()
        fold_model.fit([train_text[i] for i in fit_idx], train_y[fit_idx])
        pred = fold_model.predict([train_text[i] for i in valid_idx])
        for name, value in _metrics(train_y[valid_idx], pred).items():
            fold_values[name].append(float(value))

    model = _pipeline()
    model.fit(train_text, train_y)
    predicted = model.predict(test_text)
    probabilities = model.predict_proba(test_text)[:, 1]
    test_metrics = _metrics(test_y, predicted)
    matrix = confusion_matrix(test_y, predicted, labels=[0, 1])
    errors = [(test_y[i], predicted[i], probabilities[i], test_text[i])
              for i in range(len(test_y)) if test_y[i] != predicted[i]]

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": model, "labels": {0: "genuine", 1: "fake"}}, MODEL_PATH)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    report = [
        "# Fake review text model report", "",
        "This is a small, synthetic demonstration dataset of fictional English and Manglish home-service reviews. "
        "It is not representative production data and the metrics are not evidence of real-world accuracy.", "",
        f"- Dataset rows: {len(rows)} ({sum(labels == 0)} genuine, {sum(labels == 1)} fake)",
        f"- Languages: English {languages.count('English')}; Manglish {languages.count('Manglish')}",
        f"- Source values: synthetic; near-duplicate groups: {len(set(groups))}",
        f"- Grouped holdout: {len(train_idx)} train / {len(test_idx)} test; 40 hard challenge examples reserved for test; no near-duplicate group crosses the split",
        "- Classifier: word unigram/bigram TF-IDF + LogisticRegression; split happens before vocabulary fitting",
        "", "## Five-fold grouped cross-validation (training split)", "",
        "| Metric | Mean | Standard deviation |", "|---|---:|---:|",
    ]
    for name, values in fold_values.items():
        report.append(f"| {name.title()} | {np.mean(values):.4f} | {np.std(values, ddof=1):.4f} |")
    report.extend(["", "## Held-out test metrics", "", "| Metric | Score |", "|---|---:|"])
    report.extend(f"| {name.title()} | {value:.4f} |" for name, value in test_metrics.items())
    report.extend(["", "## Test confusion matrix", "",
                   "Rows are actual `[genuine, fake]`; columns are predicted `[genuine, fake]`.", "",
                   f"```text\n{matrix}\n```", "", "## Ten example test errors", "",
                   "Text is shortened to 220 characters. These are held-out rows the classifier mislabelled.", ""])
    if errors:
        report.extend(["| Actual | Predicted | Fake probability | Example |", "|---|---|---:|---|"])
        for actual, predicted_label, probability, text in errors[:10]:
            clean = re.sub(r"\s+", " ", text).replace("|", "\\|")
            if len(clean) > 220: clean = clean[:217] + "..."
            report.append(f"| {'fake' if actual else 'genuine'} | {'fake' if predicted_label else 'genuine'} | {probability:.3f} | {clean} |")
        if len(errors) < 10:
            report.append(f"Only {len(errors)} test errors occurred; no additional misclassifications were invented.")
    else:
        report.append("No test errors occurred; no misclassifications were invented.")
    report.extend(["", "The rules add independent risk signals at review time. Administrators make moderation decisions; "
                   "the system never deletes reviews automatically.", ""])
    REPORT_PATH.write_text("\n".join(report), encoding="utf-8")

    print(f"Grouped holdout: {len(train_idx)} train / {len(test_idx)} test; {len(set(groups))} near-duplicate groups; 40 challenge rows reserved")
    print("Five-fold grouped CV mean and standard deviation:")
    for name, values in fold_values.items():
        print(f"{name.title()}: {np.mean(values):.4f} +/- {np.std(values, ddof=1):.4f}")
    print("Held-out test metrics:")
    for name, value in test_metrics.items(): print(f"{name.title()}: {value:.4f}")
    print("Confusion matrix (actual rows / predicted columns; genuine, fake):")
    print(matrix)
    print(f"Test errors: {len(errors)} (report includes up to 10 actual errors)")
    print(f"Saved model: {MODEL_PATH}")
    print(f"Saved report: {REPORT_PATH}")


if __name__ == "__main__":
    main()
