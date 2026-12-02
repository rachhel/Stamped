"""Quick checks that the agent's guardrails work, using the fake test model (no API key needed).

Run:  python scripts/check_agent.py
"""
import os
import sys
from pathlib import Path

os.environ["SW_FAKE_LLM"] = "bad"          # first answer cites a quote that is not in the review
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent  # noqa: E402

r = agent.run_looks("fall-2016", "romance")
names = [s["name"] for s in r["trace"]]
assert r["status"] == "ok" and len(r["looks"]) == 4, "should return four looks"
assert "Verify (attempt 2)" in names, "a bad quote should trigger a retry"
assert all(agent.norm(l["quote"]) in agent.norm(next(s["review"] for s in agent.SHOWS if s["record"] == l["record"])) for l in r["looks"]), \
    "every quote shown must be in its review"
assert len({l["house"] for l in r["looks"]}) == 4, "one look per house"
print("ok  bad quote -> retry -> all quotes verified, one look per house")

t = agent.run_looks("resort-2009", "experimentation")
assert t["status"] == "thin" and t["suggestions"], "thin coverage should route to nearby seasons"
print(f"ok  thin season -> {len(t['suggestions'])} suggested seasons instead of a made-up spread")

e = agent.run_looks("fall-1850", "romance")
assert e["status"] == "error"
print("ok  unknown season -> clear error")

os.environ.pop("SW_FAKE_LLM")
off = agent.run_looks("fall-2016", "romance")
assert all(l["source"] == "quote" for l in off["looks"])
print("ok  no API key -> review quotes, labelled, no captions")

w = agent.run_wrapped("fall-2016", "romance")
assert w["ml"]["twin"]["key"] != "fall-2016" and w["headline"]
print(f"ok  wrapped -> closest season {w['ml']['twin']['label']}, type '{w['ml']['cluster']}'")
