"""Covers app.rag.embeddings.SentenceTransformerEmbedder using a stub `sentence_transformers` module
(the real weights cannot be downloaded in CI/sandbox). Verifies the wrapper's contract with the library."""
import sys
import types

import numpy as np
import pytest

from app import config
from app.rag import embeddings


def _install_stub(monkeypatch, fail_load=False, fail_encode=False):
    seen = {}

    class ST:
        def __init__(self, name):
            if fail_load:
                raise OSError("couldn't connect to huggingface.co")
            seen["name"] = name

        def encode(self, texts, batch_size, normalize_embeddings, show_progress_bar, convert_to_numpy):
            if fail_encode:
                raise RuntimeError("oom")
            seen["kwargs"] = (batch_size, normalize_embeddings, show_progress_bar, convert_to_numpy)
            return np.ones((len(texts), 384), dtype="float32") / np.sqrt(384)

    mod = types.ModuleType("sentence_transformers")
    mod.SentenceTransformer = ST
    monkeypatch.setitem(sys.modules, "sentence_transformers", mod)
    embeddings.set_embedder(None)
    return seen


def test_loads_the_configured_local_model_and_returns_normalised_lists(monkeypatch):
    seen = _install_stub(monkeypatch)
    vecs = embeddings.embed_texts(["a", "b"])
    assert seen["name"] == "sentence-transformers/all-MiniLM-L6-v2" == config.LOCAL_EMBED_MODEL
    assert seen["kwargs"][1] is True and len(vecs) == 2 and len(vecs[0]) == 384 and isinstance(vecs[0], list)
    assert embeddings.embed_query("q") == vecs[0]
    assert embeddings.is_ready()


def test_model_is_loaded_once(monkeypatch):
    _install_stub(monkeypatch)
    a = embeddings.get_embedder()
    assert embeddings.get_embedder() is a


def test_load_failure_is_a_clear_embedding_error(monkeypatch):
    _install_stub(monkeypatch, fail_load=True)
    with pytest.raises(embeddings.EmbeddingError) as e:
        embeddings.embed_query("x")
    assert "all-MiniLM-L6-v2" in str(e.value) and "huggingface" in str(e.value).lower()


def test_encode_failure_is_a_clear_embedding_error(monkeypatch):
    _install_stub(monkeypatch, fail_encode=True)
    with pytest.raises(embeddings.EmbeddingError):
        embeddings.embed_texts(["x"])


def test_embedding_failure_surfaces_as_useful_analysis_error(client, smart_gemini, monkeypatch):
    class Broken:
        def encode(self, texts):
            raise embeddings.EmbeddingError("model could not load")
    embeddings.set_embedder(Broken())
    client.post("/api/repositories/acme/shop/analyze")
    st = client.get("/api/repositories/acme/shop/analysis").json()
    assert st["status"] == "error" and "Local embedding error" in st["error"]
    assert smart_gemini.calls == []
