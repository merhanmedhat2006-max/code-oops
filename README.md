# Code Oops

Code Oops checks a GitHub repository for documentation that has fallen behind the code. For example, if the login handler now requires a one-time password but the README still lists only email and password, a finding shows both snippets and suggests an edit.

The React dashboard groups findings by severity. You can inspect file and line references, browse a project map, review recent changes, and ask questions about the repository.

## Try the demo

Use Python 3.11 and Node.js with npm. The commands below use PowerShell. The demo includes a sample payment API and works without GitHub or Gemini credentials.

Clone the project and start the FastAPI server in one terminal.

```powershell
git clone https://github.com/merhanmedhat2006-max/code-oops.git
cd code-oops/backend
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:EMBED_PRELOAD = "0"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Check that Python reports 3.11 before creating the environment. The installation includes PyTorch and can take several minutes. On macOS or Linux, use `python3.11`, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`, and set `export EMBED_PRELOAD=0`.

In a second terminal, start from the cloned repository root.

```powershell
cd frontend
npm ci
npm run dev -- --port 5173 --strictPort
```

Open [Try Demo](http://localhost:5173/demo), select **payment-api**, and run the analysis. The sample dashboard has five findings and a health score of 63. If the page cannot reach the backend, check [API health](http://localhost:8000/api/health) and confirm that the browser uses `localhost` on port 5173.

## Connect a real repository

1. In `backend`, copy `.env.example` to `.env` if you do not already have one. Keep credentials on the server.
2. Create a [GitHub OAuth app](https://github.com/settings/developers) with homepage `http://localhost:5173` and callback `http://localhost:8000/api/auth/github/callback`. Set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`.
3. Set `GEMINI_API_KEY` using [Google AI Studio](https://aistudio.google.com/apikey). Generate a separate `SESSION_SECRET` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
4. Restart the backend, open [Code Oops](http://localhost:5173), sign in with GitHub, and choose a repository. The first real analysis downloads MiniLM from Hugging Face unless it is already cached. With preloading disabled, the model loads on demand.

The frontend defaults to `http://localhost:8000`. If you change ports, update `VITE_API_URL` in `frontend/.env`, the backend's `FRONTEND_URL`, and the OAuth callback as needed.

## Data and results

- **Local indexing** uses sentence-transformers and ChromaDB. Unchanged chunks reuse their vectors. The index and result cache live under `backend/data/` by default and can contain repository content.
- **Gemini requests** can include selected code, documentation, commit or issue text, questions, and recent chat messages. Only connect repositories whose content you may share with Gemini. Without a key, local indexing still works and the dashboard leaves the score unset.
- **Health score** starts at 100 and deducts 15 per high, 8 per medium, and 3 per low severity finding, down to zero. A clean sample cannot guarantee that every document is current.

See [How Code Oops works](docs/architecture.md) for retrieval, evidence verification, caching, and request limits.

## Development checks

Run each block from the indicated directory. The backend suite uses a temporary ChromaDB database, simulated GitHub and Gemini responses, and deterministic embeddings. It runs without API keys.

```powershell
# backend
.\.venv\Scripts\python.exe -m pytest -q

# frontend
npm run typecheck
npm run build
```

If Windows denies access to the default pytest temporary directory, add `--basetemp=./.pytest_cache/run` to the pytest command. Use a dedicated directory because pytest clears it before running.

## Scope

Code Oops indexes Python, JavaScript and TypeScript alongside Markdown, MDX, reStructuredText and text files in documentation folders. By default, it samples up to 150 files, 1.5 MB and 1,500 chunks, plus recent history. Consistency checks cover selected topics such as authentication, endpoints, setup and dependencies. Sessions and active reports are held in memory, so a server restart requires signing in and running analysis again.
