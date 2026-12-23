from app import config
from app.rag.chunking import chunk_file, history_chunks

PY = '''import os

SECRET = os.environ["JWT_SECRET"]


@app.post("/login")
def login(email, password, otp):
    return True


def tiny():
    return 1


def other():
    return 2
'''
REQUIRED_META = {"repository", "file", "type", "language", "symbol", "section", "start_line", "end_line",
                 "chunk_id", "content_hash", "embedding_model"}


def test_decorator_stays_with_its_function_and_header_is_kept():
    chunks = chunk_file("o/r", "app.py", PY, "source_code")
    joined = "\n".join(c["text"] for c in chunks)
    assert "JWT_SECRET" in joined                                   # module header is not lost
    login_chunk = next(c for c in chunks if "def login" in c["text"])
    assert '@app.post("/login")' in login_chunk["text"]             # decorator travels with the function


def test_small_symbols_are_packed_not_tiny_chunks():
    chunks = chunk_file("o/r", "app.py", PY, "source_code")
    assert len(chunks) == 1                                         # whole 15-line file fits one ~1KB chunk
    assert "login" in chunks[0]["metadata"]["symbol"]


def test_line_ranges_are_exact_and_contiguous():
    big = "\n".join(f"def f{i}():\n    return {'x' * 60}{i}\n" for i in range(60))
    lines = big.replace("\r", "").split("\n")
    chunks = chunk_file("o/r", "big.py", big, "source_code")
    assert len(chunks) > 3
    prev_end = 0
    for c in chunks:
        m = c["metadata"]
        assert c["text"] == "\n".join(lines[m["start_line"] - 1:m["end_line"]])    # text == real lines
        assert m["start_line"] == prev_end + 1                                      # no gaps / overlaps
        assert len(c["text"]) <= config.MAX_CHUNK_CHARS + 200
        prev_end = m["end_line"]
    assert prev_end == len(lines)


def test_markdown_sections_merged_and_fences_ignored():
    md = "# Title\n\nintro\n\n## A\n\ntext\n\n```bash\n# not a heading\n```\n\n## B\n\nmore\n"
    chunks = chunk_file("o/r", "README.md", md, "documentation")
    assert len(chunks) == 1
    assert "A" in chunks[0]["metadata"]["section"]


def test_metadata_complete_and_hash_deterministic():
    a = chunk_file("o/r", "x.py", PY, "source_code")
    b = chunk_file("o/r", "x.py", PY, "source_code")
    assert [c["id"] for c in a] == [c["id"] for c in b]
    assert REQUIRED_META <= set(a[0]["metadata"])
    assert a[0]["metadata"]["chunk_id"] == a[0]["id"]
    changed = chunk_file("o/r", "x.py", PY.replace("return 2", "return 3"), "source_code")
    assert a[0]["metadata"]["content_hash"] != changed[0]["metadata"]["content_hash"]


def test_js_routes_and_typescript_declarations():
    js = "const express = require('express');\nconst app = express();\n\napp.post('/login', (req, res) => {\n  res.send('ok');\n});\n\nexport function helper() { return 1; }\n"
    c = chunk_file("o/r", "server.js", js, "source_code")
    assert "express" in c[0]["text"] and "/login" in c[0]["text"]


def test_config_and_empty_files():
    assert chunk_file("o/r", "requirements.txt", "fastapi==1\n", "configuration")[0]["metadata"]["type"] == "configuration"
    assert chunk_file("o/r", "empty.py", "  \n", "source_code") == []


def test_python_syntax_error_falls_back_to_regex():
    c = chunk_file("o/r", "broken.py", "@dec\ndef a(:\n    pass\n\ndef b():\n    return 1\n", "source_code")
    assert c and "def b" in "\n".join(x["text"] for x in c)


def test_history_chunks_have_refs():
    hc = history_chunks("o/r", [{"sha": "abc1234", "message": "m", "author": "a", "date": "2026-01-01T00:00:00Z", "files": ["a.py"]}],
                        [{"number": 3, "title": "t", "state": "open", "body": ""}], [{"number": 4, "title": "p", "state": "closed", "body": "b", "merged_at": None}])
    assert {c["metadata"]["type"] for c in hc} == {"commit", "issue", "pull_request"}
    assert {c["metadata"]["ref"] for c in hc} == {"commit abc1234", "Issue #3", "PR #4"}
