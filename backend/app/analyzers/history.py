"""History reasoning from REAL commits / PRs / issues. One Gemini call; every reference is validated
against the actual fetched items, and a "why" is only kept when backed by a verbatim quote."""
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from pydantic import ValidationError

from app.llm import gemini_client
from app.models.findings import HistoryEvent, RawHistoryEvent
from app.rag import grounding
from app.services import result_cache

log = logging.getLogger("codeoops.history")
PROMPT_VERSION = "history-v2"
MAX_COMMITS, MAX_PRS, MAX_ISSUES = 25, 15, 15

SYSTEM = grounding.DATA_RULES + """

TASK: Identify up to 5 notable changes (features added, breaking changes, security fixes, dependency upgrades,
deprecations) from the given commits / pull requests / issues, and explain WHAT changed.
Every event must list the ids of the history items it is based on (source_ids).
Only give a "why" if one of the items EXPLICITLY states the reason; then copy that sentence VERBATIM into
why_quote, name its item in why_source_id, and put a one-sentence restatement in why.
If no item states the reason, set why, why_quote and why_source_id to null. Never infer motives.

Return ONLY JSON, no markdown:
{"events":[{"title":"short topic","what_changed":"one sentence","source_ids":["H1"],"why":"...|null","why_quote":"verbatim|null","why_source_id":"H2|null"}]}"""


@dataclass
class HistoryResult:
    events: List[HistoryEvent] = field(default_factory=list)
    items_sent: int = 0
    dropped: int = 0
    gemini_calls: int = 0
    cached: bool = False
    message: str = ""


def build_items(commits: List[Dict], issues: List[Dict], pulls: List[Dict]) -> Dict[str, Dict]:
    """label -> {kind, ref, date, text, files, number/sha}. Texts are bounded."""
    items: Dict[str, Dict] = {}
    n = 0
    for c in commits[:MAX_COMMITS]:
        n += 1
        items[f"H{n}"] = {"kind": "commit", "ref": f"commit {c['sha']}", "sha": c["sha"], "date": c.get("date"),
                          "files": c.get("files", []),
                          "text": f"{c.get('message', '')[:500]}" + (f"\nFiles: {', '.join(c['files'][:10])}" if c.get("files") else "")}
    for p in pulls[:MAX_PRS]:
        n += 1
        items[f"H{n}"] = {"kind": "pull_request", "ref": f"PR #{p['number']}", "number": p["number"],
                          "date": p.get("merged_at") or p.get("created_at"), "files": [],
                          "text": f"{p['title']} [{p['state']}]\n{(p.get('body') or '')[:400]}"}
    for i in issues[:MAX_ISSUES]:
        n += 1
        items[f"H{n}"] = {"kind": "issue", "ref": f"Issue #{i['number']}", "number": i["number"],
                          "date": i.get("created_at"), "files": [],
                          "text": f"{i['title']} [{i['state']}]\n{(i.get('body') or '')[:400]}"}
    return items


def _render(items: Dict[str, Dict]) -> str:
    return "\n\n".join(
        f'<history_item id="{k}" kind="{v["kind"]}" ref="{v["ref"]}" date="{(v.get("date") or "unknown")[:10]}">\n'
        f'{grounding.sanitize(v["text"])}\n</history_item>' for k, v in items.items())


def resolve_events(raw_items: list, items: Dict[str, Dict]) -> Tuple[List[HistoryEvent], int]:
    events: List[HistoryEvent] = []
    dropped = 0
    for item in raw_items:
        try:
            raw = RawHistoryEvent.model_validate(item)
        except (ValidationError, TypeError):
            dropped += 1
            continue
        src = [items[s] for s in dict.fromkeys(raw.source_ids) if s in items]   # invented ids vanish here
        if not src:
            dropped += 1
            continue
        commit = next((s for s in src if s["kind"] == "commit"), None)
        pr = next((s for s in src if s["kind"] == "pull_request"), None)
        issue = next((s for s in src if s["kind"] == "issue"), None)
        dates = sorted(s["date"] for s in src if s.get("date"))
        files = list(dict.fromkeys(f for s in src for f in s.get("files", [])))[:10]

        why, why_ev = grounding.NO_HISTORY_REASON, None
        quote_src = items.get(raw.why_source_id or "")
        if raw.why and raw.why_quote and quote_src and grounding.snippet_in_text(raw.why_quote, quote_src["text"]):
            why, why_ev = raw.why.strip(), grounding.excerpt(raw.why_quote, 300)

        events.append(HistoryEvent(
            title=raw.title.strip(), what_changed=raw.what_changed.strip(),
            when=dates[0][:10] if dates else None,
            commit_sha=commit["sha"] if commit else None,
            related_pr=f"#{pr['number']}" if pr else None,
            related_issue=f"#{issue['number']}" if issue else None,
            why=why, why_evidence=why_ev, sources=[s["ref"] for s in src], files_changed=files))
    return events[:5], dropped


def analyze_history(commits: List[Dict], issues: List[Dict], pulls: List[Dict],
                    budget: gemini_client.CallBudget) -> HistoryResult:
    items = build_items(commits, issues, pulls)
    if not items:
        return HistoryResult(message="This repository has no commits, issues or pull requests to analyze.")
    rendered = _render(items)
    prompt = f"REPOSITORY HISTORY:\n\n{rendered}\n\nReturn the JSON now."
    result = HistoryResult(items_sent=len(items))

    key = result_cache.make_key(PROMPT_VERSION, SYSTEM, prompt)
    payload = result_cache.get(key)
    if payload is not None:
        result.cached = True
    else:
        before = budget.used
        payload = gemini_client.generate_json(prompt, SYSTEM, budget=budget, max_attempts=1)
        result.gemini_calls = budget.used - before
        result_cache.put(key, payload)

    raw_items = payload.get("events", []) if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        raise gemini_client.GeminiResponseError("Gemini returned JSON in an unexpected shape for history analysis.")
    result.events, result.dropped = resolve_events(raw_items, items)
    return result
