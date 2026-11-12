"""Baseline models for the sentence classifier: an unfitted rule and TF-IDF with logistic regression.

All settings are fixed (no tuning). Every learned step lives inside a Pipeline that is fitted on the
training part of a fold only. Run scripts from the repository root.
"""
import re

from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

HARD_SECTIONS = ("Business", "MD&A")
HARD_CLASSES = ["concrete", "vague"]

# Fixed settings of the learned models (decisions.md, 2026-11-12)
TFIDF_SETTINGS = dict(ngram_range=(1, 2), lowercase=True, min_df=2)
LOGREG_SETTINGS = dict(class_weight="balanced", C=1.0, max_iter=2000, random_state=0)

# Model A: short fixed list, written before looking at any prediction, never tuned on the labels.
RULE_PATTERNS = [
    ("number", r"\b\d[\d,]*(?:\.\d+)?\b"),
    ("percentage", r"\d\s?(?:%|percent\b)"),
    ("currency", r"[$€£]\s?\d|\b(?:million|billion)\b"),
    ("year", r"\b(?:19|20)\d{2}\b"),
    ("named_product", r"[™®]|\b[A-Za-z]+[a-z][A-Z]\w*\b"),  # CamelCase or trademark sign
    ("action_word", r"(?i:\b(?:launched|deployed|implemented|reduced|increased)\b)"),
]
_RULE_REGEX = [re.compile(p) for _, p in RULE_PATTERNS]


def rule_label(sentence, section):
    """Unfitted rule. Reads only the sentence and its section, never a label."""
    if any(r.search(sentence) for r in _RULE_REGEX):
        return "concrete"
    return "risk" if section == "Risk Factors" else "vague"


def fit_predict_rule(train, test):
    """Nothing is learned; train is ignored. test needs only the columns sentence and section."""
    return [rule_label(s, sec) for s, sec in zip(test["sentence"], test["section"])]


def build_model(use_section):
    """Fresh unfitted pipeline: TF-IDF on the sentence (plus the section one-hot) and logistic regression."""
    parts = [("text", TfidfVectorizer(**TFIDF_SETTINGS), "sentence")]
    if use_section:
        parts.append(("section", OneHotEncoder(handle_unknown="ignore"), ["section"]))
    return Pipeline([("features", ColumnTransformer(parts)), ("clf", LogisticRegression(**LOGREG_SETTINGS))])


def vocabulary(model):
    return model.named_steps["features"].named_transformers_["text"].vocabulary_


def fit_predict_tfidf(train, test):  # model B
    return build_model(False).fit(train, train["label"]).predict(test)


def fit_predict_tfidf_section(train, test):  # model C
    return build_model(True).fit(train, train["label"]).predict(test)


def hard_subset(df):
    """Rows of the hard question: Business or MD&A, classes concrete and vague only."""
    keep = df["section"].isin(HARD_SECTIONS) & df["label"].isin(HARD_CLASSES)
    return df[keep].reset_index(drop=True)


def _check_hard(part):
    assert part["section"].isin(HARD_SECTIONS).all(), "model D got a row outside Business and MD&A"
    assert part["label"].isin(HARD_CLASSES).all(), "model D got a row outside concrete and vague"


def fit_predict_hard(train, test):  # model D (same features as C)
    _check_hard(train)
    _check_hard(test)
    return fit_predict_tfidf_section(train, test)


def fit_predict_hard_majority(train, test):  # section-agnostic floor of model D
    counts = train["label"].value_counts()
    top = sorted(c for c in counts.index if counts[c] == counts.max())[0]
    return [top] * len(test)
