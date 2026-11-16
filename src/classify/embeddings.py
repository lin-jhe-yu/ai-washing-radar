"""Sentence embeddings for model E (frozen pretrained encoder, no fine-tuning) with a disk cache.

The encoder is never fitted on the labels, so computing the vectors once for all sentences does not leak
information between folds. Settings are fixed (no tuning). Run scripts from the repository root.
"""
import hashlib
import os

import numpy as np
from sklearn.linear_model import LogisticRegression

from baselines import LOGREG_SETTINGS

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
DEVICE = "cpu"
BATCH_SIZE = 32
CACHE_DIR = "data/emb_cache"  # git-ignored


class SentenceEncoder:
    """Thin wrapper around sentence-transformers; the library is imported only when the model is first needed."""

    def __init__(self, model_name=MODEL_NAME, device=DEVICE, batch_size=BATCH_SIZE):
        self.model_name, self.device, self.batch_size = model_name, device, batch_size
        self._model = None

    def encode(self, sentences):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name, device=self.device)
        return np.asarray(self._model.encode(list(sentences), batch_size=self.batch_size,
                                             normalize_embeddings=True, show_progress_bar=False))


def library_versions():
    """Versions recorded in the report (imports the libraries, so call it only when they are installed)."""
    import sentence_transformers
    import torch
    return {"sentence-transformers": sentence_transformers.__version__, "torch": torch.__version__,
            "model": MODEL_NAME}


def _cache_path(sentences, model_name, cache_dir):
    key = hashlib.sha256((model_name + "\n" + "\n".join(sentences)).encode("utf-8")).hexdigest()[:24]
    return os.path.join(cache_dir, f"emb_{key}.npy")


def embed_sentences(sentences, encoder, model_name=MODEL_NAME, cache_dir=CACHE_DIR):
    """Return {sentence: vector}. The cache file depends on the model name and the exact sentence list,
    so a second run with the same sentences does not call the encoder."""
    sentences = list(dict.fromkeys(sentences))  # unique, order kept
    path = _cache_path(sentences, model_name, cache_dir)
    if os.path.exists(path):
        mat = np.load(path)
    else:
        mat = encoder.encode(sentences)
        os.makedirs(cache_dir, exist_ok=True)
        np.save(path, mat)
    assert mat.shape[0] == len(sentences), "embedding count does not match the sentence count"
    return dict(zip(sentences, mat))


def make_fit_predict(lookup):
    """Model E: logistic regression (same class and settings as model B) on precomputed sentence vectors.
    Text only; the section column is never read."""
    def fit_predict(train, test):
        x_train = np.vstack([lookup[s] for s in train["sentence"]])
        x_test = np.vstack([lookup[s] for s in test["sentence"]])
        return LogisticRegression(**LOGREG_SETTINGS).fit(x_train, train["label"]).predict(x_test)
    return fit_predict
