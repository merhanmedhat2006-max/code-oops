from app import config
from app.rag.ingestion import _classify, _is_ignored, _priority


def test_classification():
    assert _classify("README.md") == "documentation"
    assert _classify("docs/api.md") == "documentation"
    assert _classify("src/auth/login.py") == "source_code"
    assert _classify("src/App.tsx") == "source_code"
    assert _classify("requirements.txt") == "configuration"
    assert _classify(".env.example") == "configuration"
    assert _classify("logo.png") == "skip"
    assert _classify("docs/diagram.json") == "skip"          # docs/ no longer swallows arbitrary files
    assert _classify("src/data.csv") == "skip"


def test_ignored_dirs_files_and_generated():
    for p in ["node_modules/react/index.js", "src/__pycache__/x.pyc", "dist/app.js", "build/x.js", ".git/config",
              "assets/logo.png", "yarn.lock", "package-lock.json", "poetry.lock", "static/app.min.js",
              "types/api.d.ts", "api_pb2.py", "data/blob.bin", "notebook.ipynb", "venv/lib/x.py"]:
        assert _is_ignored(p), p
    for p in ["src/auth/login.py", "README.md", "docs/api.md", "build.py", "src/builder/x.py"]:
        assert not _is_ignored(p), p


def test_priority_order_readme_docs_config_api_code_tests():
    order = [_priority("README.md", "documentation"), _priority("docs/a.md", "documentation"),
             _priority("requirements.txt", "configuration"), _priority("src/api/routes.py", "source_code"),
             _priority("src/util/strings.py", "source_code"), _priority("tests/test_x.py", "source_code")]
    assert order == sorted(order) and len(set(order)) >= 5


def test_gemini_embedding_settings_are_gone():
    assert not hasattr(config, "GEMINI_EMBED_MODEL")
    assert config.LOCAL_EMBED_MODEL == "sentence-transformers/all-MiniLM-L6-v2"
