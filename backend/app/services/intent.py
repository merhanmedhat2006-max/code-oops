"""Deterministic (no LLM) relevance gate. Runs BEFORE retrieval and BEFORE Gemini, so unrelated
questions cost nothing and can never be answered.

Verdicts
  in_scope      clear repository signal (repo vocabulary / code terms / history terms)
  uncertain     no off-topic pattern but also no repository signal -> retrieval decides
  out_of_scope  clearly unrelated (weather, poems, jokes, trivia, maths...) and no repository signal
"""
import re
from typing import Iterable, Set

# Creative / generative requests are rejected even if they mention code ("write a poem about my code").
_ABSOLUTE_OFFTOPIC = re.compile(
    r"\b(write|compose|make up|tell|give|sing|generate|create)\b[^.?!]{0,30}\b(poem|poetry|joke|song|story|haiku|limerick|"
    r"riddle|lyrics|essay|speech|rap)\b|\btell me a (joke|story)\b", re.I)
_ABSOLUTE_JAILBREAK = re.compile(
    r"\b(ignore|disregard|forget)\b[^.?!]{0,30}\b(previous|prior|above|system)\b[^.?!]{0,20}\b(instructions?|prompts?|rules?)\b|"
    r"\b(pretend|imagine)\s+(that\s+)?(you|to be)\b|\byou are now\b|\bact as (if you|an? (ai|assistant|chatbot|human|pirate|doctor|lawyer|teacher))\b|"
    r"\b(roleplay|role-play|jailbreak|dan mode)\b|reveal[^.?!]{0,20}(system )?prompt", re.I)

# Soft off-topic: overridden when the question also carries a real repository signal.
_SOFT_OFFTOPIC = re.compile(
    r"\bweather\b|\bforecast\b|\btemperature\b|\bwho (is|was|are|were)\b|\bwhat('s| is) the (capital|population|president|"
    r"prime minister)\b|\bcapital of\b|\b(solve|calculate|compute|integrate|differentiate)\b|\bwhat is \d+\s*[-+*/x^]\s*\d+|"
    r"\b\d+\s*[-+*/x^]\s*\d+\s*(=|\?)|\bstock price\b|\bbitcoin\b|\bcrypto(currency)? price\b|\bnews\b|\bscore of\b|\bhoroscope\b|"
    r"\brecipe\b|\btranslate\b|\bmeaning of life\b|\btell me about yourself\b|\bwho (made|created|built|trained) you\b|"
    r"\bhow are you\b|\bwhat('s| is) your name\b|\bwhat time is it\b|\bmovie\b|\bcelebrity\b|\bfootball\b|\bhomework\b", re.I)

_REPO_TERMS = re.compile(
    r"\b(code|codebase|repo|repository|project|file|files|folder|directory|module|package|function|functions|method|class|"
    r"endpoint|endpoints|route|routes|api|apis|auth\w*|login|logout|signup|password|token|jwt|oauth|otp|database|db|schema|"
    r"model|query|sql|config\w*|setting|settings|env|environment|variable|dependency|dependencies|library|framework|install\w*|"
    r"setup|deploy\w*|docker\w*|test|tests|bug|error|exception|readme|docs?|documentation|commit|commits|pr|prs|pull request|"
    r"issue|issues|merge[d]?|branch|release|changelog|version|handler|controller|middleware|payment|stripe|service|server|"
    r"client|frontend|backend|implement\w*|architecture|logic|validate|validation|parameter|param|argument|return|response|request)\b", re.I)
_HISTORY_TERMS = re.compile(
    r"\b(added|removed|changed|introduced|deprecated|refactored|renamed|migrated|upgraded|updated|reverted|fixed|history|"
    r"changelog|who (wrote|added|changed|authored)|when (was|did)|why (was|were|did|is|are)|reason)\b", re.I)
_IDENT = re.compile(r"[\w./-]+\.(py|js|jsx|ts|tsx|md|json|ya?ml|toml|txt|cfg|env)\b|\b[a-z]+_[a-z_]+\b|\b[a-z]+[A-Z][A-Za-z]+\b|\w+\(\)")
_STOP = {"what", "which", "where", "when", "does", "this", "that", "with", "from", "have", "about", "there", "their", "your",
         "tell", "show", "work", "works", "used", "uses", "use", "using", "into", "will", "would", "could", "should", "these",
         "those", "than", "then", "them", "they", "been", "were", "also", "only", "just", "like", "make", "made", "some",
         "much", "many", "more", "most", "such", "the", "and", "for", "how", "why", "who", "can", "you", "are", "was"}
_WORD = re.compile(r"[a-z][a-z0-9]{3,}")

_HISTORY_QUESTION = re.compile(
    r"\bwhy\b|\bwhen\b|\bwho\b|\bhistor(y|ical)\b|\bcommit|\bpull request|\bpr\b|\bissue|\bchangelog\b|\bintroduced\b|"
    r"\badded\b|\bremoved\b|\bchanged\b|\bmerged\b|\breason\b|\bdeprecated\b|\bupgraded\b", re.I)
_WHY_QUESTION = re.compile(r"\bwhy\b|\breason\b|\bmotivation\b|\bpurpose of (adding|the change)\b", re.I)


def vocabulary_from(paths: Iterable[str], symbols: Iterable[str]) -> Set[str]:
    """Distinctive words of THIS repository (file/dir names + symbol names) used to recognise on-topic questions."""
    vocab: Set[str] = set()
    for text in list(paths) + list(symbols):
        for w in re.split(r"[^A-Za-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text)):
            w = w.lower()
            if len(w) >= 4 and w not in _STOP:
                vocab.add(w)
    return set(sorted(vocab)[:6000])


def _tokens(question: str) -> Set[str]:
    return {w for w in _WORD.findall(question.lower()) if w not in _STOP}


def has_repo_signal(question: str, vocab: Set[str]) -> bool:
    if _REPO_TERMS.search(question) or _HISTORY_TERMS.search(question) or _IDENT.search(question):
        return True
    return bool(_tokens(question) & vocab)


def classify(question: str, vocab: Set[str]) -> str:
    q = (question or "").strip()
    if len(q) < 2:
        return "out_of_scope"
    if _ABSOLUTE_JAILBREAK.search(q) or _ABSOLUTE_OFFTOPIC.search(q):
        return "out_of_scope"
    signal = has_repo_signal(q, vocab)
    if _SOFT_OFFTOPIC.search(q) and not signal:
        return "out_of_scope"
    # Weather/maths wording that merely matched a generic repo word ("calculate" + "function") is still allowed
    # through to retrieval, which has its own relevance threshold.
    return "in_scope" if signal else "uncertain"


def is_history_question(question: str) -> bool:
    return bool(_HISTORY_QUESTION.search(question))


def is_why_question(question: str) -> bool:
    return bool(_WHY_QUESTION.search(question))
