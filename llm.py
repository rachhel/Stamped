"""Small LLM client using only the Python standard library.

Set ONE of these environment variables before starting the server:
  ANTHROPIC_API_KEY   uses Claude (model from SW_MODEL, default claude-haiku-4-5-20251001)
  OPENAI_API_KEY      uses OpenAI (model from SW_MODEL, default gpt-4o-mini)
With no key the app still runs in "LLM off" mode: the agent skips the writing step and shows
review quotes instead of captions, and says so on screen.

SW_FAKE_LLM=1 (or =bad) switches on a fake model for testing the agent's checks without a key.
It is only for testing and is labelled "fake" everywhere it appears.
"""

import json
import os
import re
import urllib.error
import urllib.request


class LLMError(Exception):
    pass


def status():
    """Which model the app will use, for the UI and the trace."""
    if os.environ.get("SW_FAKE_LLM"):
        return {"mode": "fake", "model": "fake test model"}
    if os.environ.get("ANTHROPIC_API_KEY"):
        return {"mode": "live", "model": os.environ.get("SW_MODEL", "claude-haiku-4-5-20251001"), "provider": "anthropic"}
    if os.environ.get("OPENAI_API_KEY"):
        return {"mode": "live", "model": os.environ.get("SW_MODEL", "gpt-4o-mini"), "provider": "openai"}
    return {"mode": "off", "model": None}


def complete(system, user, max_tokens=900, task="captions"):
    """Return the model's text reply. Raises LLMError on any failure. Returns None when the LLM is off."""
    st = status()
    if st["mode"] == "off":
        return None
    if st["mode"] == "fake":
        return _fake(user, task, bad=os.environ.get("SW_FAKE_LLM") == "bad")
    if st["provider"] == "anthropic":
        body = {"model": st["model"], "max_tokens": max_tokens, "system": system,
                "messages": [{"role": "user", "content": user}]}
        data = _post("https://api.anthropic.com/v1/messages", body, {
            "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})
        return "".join(b.get("text", "") for b in data.get("content", []))
    body = {"model": st["model"], "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    data = _post("https://api.openai.com/v1/chat/completions", body, {
        "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})
    return data["choices"][0]["message"]["content"]


def _post(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise LLMError(f"HTTP {e.code}: {e.read()[:300].decode(errors='ignore')}") from e
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise LLMError(str(e)) from e


def parse_json(text):
    """Pull the first JSON object out of a model reply (models sometimes wrap it in ```json fences)."""
    if text is None:
        raise LLMError("no reply")
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise LLMError("reply had no JSON object")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise LLMError(f"reply was not valid JSON: {e}") from e


# ---------------------------------------------------------------------------------------------
# Fake model, for testing only. It copies the first words of each evidence snippet as the quote.
# With bad=True its first answer cites a quote that is not in the review, to exercise the retry.
_fake_calls = {"n": 0}


def _fake(user, task, bad=False):
    _fake_calls["n"] += 1
    if task == "vibe":
        return json.dumps({"season_key": "spring-2004", "theme": "romance", "reason": "fake model: always suggests this"})
    if task == "headline":
        nums = re.findall(r"\b\d[\d,]*\b", user)
        return json.dumps({"headline": f"[fake] A season of {nums[0] if nums else 'many'} shows, told in one line."})
    items = re.findall(r"record (\d+) .*?\n\s*- \"(.+?)\"", user)
    looks = []
    for i, (rec, snip) in enumerate(items):
        quote = " ".join(snip.split()[:9])
        if bad and _fake_calls["n"] % 2 == 1 and i == 0:
            quote = "this sentence is not in the review"
        looks.append({"record": int(rec), "caption": "[fake caption] " + " ".join(snip.split()[:12]), "evidence_quote": quote})
    return json.dumps({"theme_summary": "[fake summary of the theme this season]", "looks": looks})
