"""Interactive-flow test on the open (test) document: answers pauses with accept / skip / edit / query, then stop."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8")
from runner import Runner
r = Runner(); r.set_profile("26-2499_Saji.yaml")
r.submit({"type": "run", "rules": ["1.16", "8-parts", "REP-S"], "options": {}, "author": "ACT-Test"})
plan = ["accept", "skip", "edit", "query", "stop"]
k = 0
seen = None
while True:
    s = r.state()
    p = s.get("pending")
    if p and (p["rule"], p["index"]) != seen:
        seen = (p["rule"], p["index"])
        act = plan[min(k, len(plan) - 1)]; k += 1
        print(f"PAUSE {p['rule']} {p['mode']} {p['index']}/{p['count']}: {p['old']!r} -> {p['new']!r} query={p['query']!r} => {act}")
        d = {"action": "accept" if act == "query" else act}
        if act == "edit": d["text"] = (p["new"] or p["old"]) + "†"
        if act == "query": d["query"] = "AU: test query from pause test"
        r.decide(d)
    if not s["busy"] and r.jobs.empty() and s["status"] in ("done", "stopped", "error"):
        break
    time.sleep(0.15)
s = r.state()
print("status:", s["status"], s["message"])
for e in s["log"]: print("  LOG", e["rule"], e["action"], repr(e["old"])[:40], "->", repr(e["new"])[:50])
