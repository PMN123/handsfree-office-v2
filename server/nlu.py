# server/nlu.py
import json
import os
import re
from pathlib import Path

import executor
import httpx
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

BASE = Path(__file__).parent.parent
CONFIG = BASE / "config"

def load_json(path): return json.loads(path.read_text(encoding="utf-8"))

INTENTS = load_json(CONFIG/"intents.json")
KEYMAP  = load_json(CONFIG/"keymap.json")
SLOTS   = load_json(CONFIG/"slots.json")
SYSTEM_PROMPT_TMPL = (CONFIG/"system_prompt.txt").read_text(encoding="utf-8")

# Allow actions defined in keymap plus a few server-handled meta actions
ALLOWED_ACTIONS = set(KEYMAP.keys()) | {"set_browser", "compose_email"}

def slot_app(name: str) -> str:
    n = (name or "").lower().strip()
    entry = SLOTS.get("apps", {}).get(n)
    if entry is None:
        return name
    if isinstance(entry, dict):
        # Per-platform app name (PRD §8.3): platform key → "default" → raw name.
        plat = executor.detect_platform()
        return entry.get(plat) or entry.get("default") or name
    return entry  # flat string (identical across platforms)

def slot_site(token: str) -> str:
    t = (token or "").lower().strip()
    site_map = SLOTS.get("sites", {})
    if t in site_map: return site_map[t]
    if not t: return ""
    if not t.startswith(("http://", "https://")) and "." in t and " " not in t:
        return "https://" + t
    return t

def slot_browser(text: str) -> str | None:
    t = (text or "").strip().lower()
    if t in {"safari", "apple safari"}:
        return "Safari"
    if t in {"chrome", "google chrome", "chromium"}:
        return "Google Chrome"
    return None

def _normalize_url(u: str) -> str:
    if not u:
        return ""
    # trim whitespace & common trailing punctuation
    u = u.strip().strip(' \t\r\n' + '.,;!?)"]\'')
    # if it's just an alias we’ll map elsewhere; leave here as-is

    # already has scheme?
    if u.startswith(("http://", "https://")):
        return u

    # bare domain? (foo.com[/...])
    if re.match(r'^[\w.-]+\.[A-Za-z]{2,}(/.*)?$', u):
        return "https://" + u

    return u  # let caller decide if this should become a search

def _extract_first_json_obj(text: str):
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    return json.loads(m.group(0)) if m else None

def actions_list_for_prompt():
    return "\n".join([f"- {name}" for name in sorted(ALLOWED_ACTIONS)])

OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b-instruct")  # D3
OLLAMA_URL   = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")


class OllamaUnavailable(Exception):
    """Local Ollama is unreachable / model missing. The command handler catches
    this and returns nlu_failed:llm_unavailable instead of crashing or stalling
    (PRD §8.6)."""


def _local_ollama():
    try:
        url = httpx.URL(OLLAMA_URL)
    except httpx.InvalidURL:
        return False
    return (url.scheme in ("http", "https")
            and url.host in ("127.0.0.1", "localhost", "::1")
            and not url.userinfo and url.path == "/api/generate")


def probe_ollama(timeout: float = 1.0) -> bool:
    """Quick reachability check, used for the one-time startup warning."""
    if not _local_ollama():
        return False
    base = OLLAMA_URL.rsplit("/api/", 1)[0]
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as c:
            return c.get(base + "/api/tags").status_code == 200
    except httpx.HTTPError:
        return False


# Only RETRY transient timeouts. A refused connection (Ollama down) or HTTP
# error (model missing) fails fast — no 3x backoff stall per command (§8.6).
@retry(stop=stop_after_attempt(2),
       wait=wait_exponential(multiplier=0.3, max=1.0),
       retry=retry_if_exception_type(httpx.TimeoutException),
       reraise=True)
def _ollama_generate(prompt: str) -> dict:
    if not _local_ollama():
        raise OllamaUnavailable("local_endpoint_required")
    with httpx.Client(timeout=4, trust_env=False) as client:
        r = client.post(OLLAMA_URL, json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0}
        })
    r.raise_for_status()
    return r.json()


def ollama_route(text: str):
    prompt = SYSTEM_PROMPT_TMPL.replace("{{ACTIONS_LIST}}", actions_list_for_prompt())
    prompt = f"{prompt}\nUser: {text.strip()}\nOutput:"
    try:
        data = _ollama_generate(prompt)
    except httpx.ConnectError as e:
        raise OllamaUnavailable("connect_refused") from e
    except httpx.TimeoutException as e:
        raise OllamaUnavailable("timeout") from e
    except httpx.HTTPStatusError as e:
        raise OllamaUnavailable(f"http_{e.response.status_code}") from e
    raw = (data.get("response") or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = re.sub(r"^json\s*", "", raw, flags=re.IGNORECASE)
    return _extract_first_json_obj(raw)

def validate_and_normalize_plan(plan: dict):
    if not isinstance(plan, dict): return None, "bad_plan"
    if any(not isinstance(value, str) for value in plan.values()):
        return None, "bad_plan"
    action = plan.get("action", "").strip()

    # Special actions handled directly by the server and not necessarily present in keymap
    if action == "set_browser":
        b = slot_browser(plan.get("browser", ""))
        if not b:
            return None, "missing_or_bad_browser"
        return (action, {"browser": b}), None

    if action == "compose_email":
        slots = {
            "to": (plan.get("to") or "").strip(),
            "subject": (plan.get("subject") or "").strip(),
            "body": (plan.get("body") or "").strip()
        }
        # All fields optional; server opens compose with whatever is provided
        return (action, slots), None

    if action == "send_email":
        slots = {}
        # Optional one-shot fields
        if "to" in plan: slots["to"] = (plan.get("to") or "").strip()
        if "subject" in plan: slots["subject"] = (plan.get("subject") or "").strip()
        if "body" in plan: slots["body"] = (plan.get("body") or "").strip()
        return (action, slots), None

    if action not in ALLOWED_ACTIONS:
        return None, "blocked_action"

    entry = KEYMAP[action]
    ptype = entry.get("type", "")
    slots = {}

    if action == "type_text":
        txt = (plan.get("text") or "").strip()
        if not txt: return None, "missing_text"
        slots["text"] = txt

    elif ptype == "applescript_open_url":
        url = _normalize_url(plan.get("url",""))
        if not url: return None, "missing_url"
        slots["url"] = url

    elif ptype == "applescript_open_app":
        app_raw = (plan.get("app_name") or plan.get("app") or "").strip()
        app = slot_app(app_raw)
        if not app: return None, "missing_app"
        slots["app"] = app

    # others: no extra fields
    return (action, slots), None

class LocalRouter:
    def __init__(self, intents: dict, threshold: float = 0.42):
        self.threshold = threshold
        exs, labs = [], []
        for intent, spec in intents.items():
            if intent == "meta": continue
            for ex in spec.get("examples", []):
                exs.append(ex.lower()); labs.append(intent)
        self.labels = labs
        if exs:
            self.vec = TfidfVectorizer(ngram_range=(1,2), min_df=1)
            self.X = self.vec.fit_transform(exs)
        else:
            self.vec = None; self.X = None

    def infer(self, text: str):
        if not self.vec or not text: return (None, 0.0)
        qv = self.vec.transform([text.lower().strip()])
        sims = cosine_similarity(qv, self.X)[0]
        idx = sims.argmax()
        score = float(sims[idx]); label = self.labels[idx]
        if score >= self.threshold: return (label, score)
        return (None, score)

LOCAL = LocalRouter(INTENTS)

# Require explicit wording for text entry and actions that can discard work.
EXPLICIT_ONLY = {
    "send_email", "type_text", "compose_email", "open_url", "open_app",
    "close_tab", "close_window", "cut", "delete_forward", "backspace",
    "enter_key", "repeat_last", "paste", "mailto_compose",
}
_EXAMPLES = {
    example.casefold(): name
    for name, spec in INTENTS.items() if name != "meta"
    for example in spec.get("examples", ())
}
_NEGATION = re.compile(r"\b(?:don't|don’t|dont|do not|never|not|no|stop|cancel|avoid|without|instead)\b", re.IGNORECASE)


def local_route(text: str):
    # Slots contain the user's original capitalization and punctuation.
    raw = text.strip()
    normalized = raw.casefold().rstrip(" .!?")
    # Plain commands such as "go to top" outrank the generic URL pattern.
    # Do keep parsing patterns for slot-bearing intents to preserve the text.
    example = _EXAMPLES.get(normalized)
    if example and not INTENTS[example].get("patterns"):
        return example, {}, "keyword"
    for intent, spec in INTENTS.items():
        if intent == "meta":
            continue
        for pattern in spec.get("patterns", ()):
            match = re.fullmatch(pattern, raw) or re.fullmatch(pattern, raw.rstrip(" .!?"))
            if match:
                slots = {k: v for k, v in match.groupdict().items() if v}
                return intent, slots, "regex"
    # Match whole phrases first. "next slide" must outrank "next", and
    # "shift tab" must outrank "tab", regardless of config order.
    if normalized in _EXAMPLES:
        return _EXAMPLES[normalized], {}, "keyword"
    if _NEGATION.search(normalized):
        return None, {}, "cancelled"
    phrase = normalized.removeprefix("please ").removesuffix(" please").strip()
    if phrase in _EXAMPLES and _EXAMPLES[phrase] not in EXPLICIT_ONLY:
        return _EXAMPLES[phrase], {}, "keyword"
    intent, score = LOCAL.infer(phrase)
    if intent and intent not in EXPLICIT_ONLY:
        return intent, {}, f"tfidf:{score:.2f}"
    return None, {}, "none"
