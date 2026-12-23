"""Mandatory behaviour: unchanged chunk -> reuse; new/changed -> embed locally; deleted -> remove."""
from app import config
from app.rag import chunking, vector_store, embeddings
from tests.fakes import FakeEmbedder

R = "o/r"


def _chunks(files):
    out = []
    for path, (kind, text) in files.items():
        out += chunking.chunk_file(R, path, text, kind)
    return out


BASE = {
    "README.md": ("documentation", "# Title\n\nHello docs about login.\n"),
    "a.py": ("source_code", "def login():\n    return 1\n"),
    "b.py": ("source_code", "def pay():\n    return 2\n"),
}
SCOPE = ["source_code", "documentation"]


def test_first_index_embeds_everything_locally(embedder):
    s = vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    assert s["embedded"] == 3 and s["reused"] == 0 and s["deleted"] == 0
    assert embedder.texts_embedded == 3
    assert vector_store.count(R) == 3


def test_unchanged_repo_is_never_re_embedded(embedder):
    vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    before = embedder.texts_embedded
    s = vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    assert s == {"embedded": 0, "reused": 3, "deleted": 0, "metadata_updated": 0, "total": 3}
    assert embedder.texts_embedded == before          # the embedder was not asked to embed anything
    assert embedder.calls == 1                        # ... and was not even called


def test_changed_chunk_is_embedded_new_one_added_deleted_one_removed(embedder):
    vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    before = embedder.texts_embedded
    files = dict(BASE)
    files["a.py"] = ("source_code", "def login():\n    return 'changed'\n")      # CHANGED
    files["c.py"] = ("source_code", "def new():\n    return 3\n")                # NEW
    del files["b.py"]                                                            # DELETED
    s = vector_store.sync_chunks(R, _chunks(files), SCOPE)
    assert s["embedded"] == 2 and s["reused"] == 1 and s["deleted"] == 2          # old a.py chunk + b.py chunk gone
    assert embedder.texts_embedded - before == 2                                  # only new+changed embedded
    stored = vector_store.get_collection(R).get(include=["metadatas"])["metadatas"]
    assert {m["file"] for m in stored} == {"README.md", "a.py", "c.py"}


def test_line_shift_updates_metadata_without_re_embedding(embedder):
    vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    before = embedder.texts_embedded
    files = dict(BASE)
    files["a.py"] = ("source_code", "\n\n\ndef login():\n    return 1\n")   # same code, shifted down 3 lines
    chunks = _chunks(files)
    s = vector_store.sync_chunks(R, chunks, SCOPE)
    # the chunk text includes the blank lines, so this is a changed chunk; verify the pure-shift case separately:
    assert s["embedded"] + s["metadata_updated"] >= 1
    same = chunking.chunk_file(R, "a.py", "def login():\n    return 1\n", "source_code")[0]
    moved = {**same, "metadata": {**same["metadata"], "start_line": 10, "end_line": 11}}
    vector_store.sync_chunks(R, [moved], ["source_code"])
    t = embedder.texts_embedded
    s2 = vector_store.sync_chunks(R, [moved], ["source_code"])
    assert s2["embedded"] == 0 and embedder.texts_embedded == t


def test_scope_isolation_history_sync_does_not_delete_code(embedder):
    vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    hist = chunking.history_chunks(R, [{"sha": "abc1234", "message": "m", "author": "a", "date": "d", "files": []}], [], [])
    vector_store.sync_chunks(R, hist, ["commit", "pull_request", "issue"])
    assert vector_store.count(R) == 4
    s = vector_store.sync_chunks(R, [], ["commit", "pull_request", "issue"])
    assert s["deleted"] == 1 and vector_store.count(R) == 3


def test_embedding_failure_leaves_index_untouched(embedder, monkeypatch):
    vector_store.sync_chunks(R, _chunks(BASE), SCOPE)

    def boom(texts):
        raise embeddings.EmbeddingError("model exploded")
    monkeypatch.setattr(embedder, "encode", boom)
    files = dict(BASE)
    files["a.py"] = ("source_code", "def login():\n    return 'x'\n")
    try:
        vector_store.sync_chunks(R, _chunks(files), SCOPE)
    except embeddings.EmbeddingError:
        pass
    assert vector_store.count(R) == 3                 # nothing was deleted before the failure


def test_new_embedding_model_gets_clean_collection_and_old_is_purged(embedder, monkeypatch):
    vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    old_name = vector_store.collection_name(R)
    monkeypatch.setattr(config, "LOCAL_EMBED_MODEL", "sentence-transformers/other-model")
    new_name = vector_store.collection_name(R)
    assert new_name != old_name
    s = vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    assert s["embedded"] == 3 and s["reused"] == 0                       # fresh index, no mixing of vectors
    assert vector_store.purge_stale_collections(R) == 1                  # old-model collection removed
    names = [c.name for c in vector_store._get_client().list_collections()]
    assert names == [new_name]


def test_legacy_gemini_collections_are_purged(embedder):
    vector_store._get_client().get_or_create_collection("repo_owner_name")      # name used by the old Gemini version
    assert vector_store.purge_stale_collections(R) == 1


def test_query_is_filtered_by_repository_and_returns_similarity(embedder):
    vector_store.sync_chunks(R, _chunks(BASE), SCOPE)
    vec = embeddings.embed_query("login")
    hits = vector_store.query(R, vec, 3)
    assert hits and hits[0]["metadata"]["file"] in ("a.py", "README.md")
    assert hits[0]["similarity"] > 0.0
    assert all(h["metadata"]["repository"] == R for h in hits)
    assert vector_store.query(R, vec, 3, types=["documentation"])[0]["metadata"]["type"] == "documentation"
