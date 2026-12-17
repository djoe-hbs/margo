"""Live end-to-end test: open a COPY of the input chapter in Word, apply rules through the Runner with
'accept all', save, and compare the accepted text with the copyeditor's output.

usage: python tests/live_test.py <input.docx> <expected.docx> [--rules id,id] [--keep-open]
"""
import argparse
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("expected")
    ap.add_argument("--rules")
    ap.add_argument("--keep-open", action="store_true")
    ap.add_argument("--profile", default="26-2499_Saji.yaml")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    out_dir = os.path.abspath(os.path.join(HERE, "..", "test_runs"))
    os.makedirs(out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    work = os.path.join(out_dir, f"{os.path.splitext(os.path.basename(a.input))[0]}_live_{stamp}.docx")
    shutil.copy2(a.input, work)
    try:
        app = win32com.client.GetActiveObject("Word.Application")
    except Exception:
        app = win32com.client.Dispatch("Word.Application")
    app.Visible = True
    doc = app.Documents.Open(work)
    doc.Activate()
    # let Word finish loading/paginating the freshly opened file before timing the run
    t_open = time.time()
    while time.time() - t_open < 60:
        try:
            if app.BackgroundPrintingStatus == 0 and doc.ComputeStatistics(2) >= 0:
                break
        except Exception:
            pass
        time.sleep(1)

    from runner import Runner
    r = Runner()
    r.set_profile(a.profile)
    ids = a.rules.split(",") if a.rules else [x.id for x in r.rules if x.default_on and x.applicable(r.profile)[0]]
    t0 = time.time()
    r.submit({"type": "attach", "doc": doc.FullName})
    r.submit({"type": "run", "rules": ids, "options": {"accept_all": True}, "author": "Margo"})
    time.sleep(0.5)
    last = None
    while True:
        s = r.state()
        if s["message"] != last:
            print(f"  [{time.time() - t0:6.1f}s] {s['status']}: {s['message']}", flush=True)
            last = s["message"]
        if s.get("pending"):
            r.decide({"action": "accept"})
        if not s["busy"] and r.jobs.empty() and s["status"] in ("done", "error", "stopped"):
            break
        time.sleep(0.2)
    s = r.state()
    print("Totals:", s["totals"], f"in {time.time() - t0:.0f}s")
    errs = [e for e in s["log"] if e["action"] in ("error", "stale")]
    for e in errs[:40]:
        print("  !", e["rule"], e["action"], e["para"], repr(e["old"])[:60], e["note"])
    doc.Save()
    if not a.keep_open:
        doc.Close()
    # compare
    from docx_snapshot import read_docx
    import simulate as S
    got = [p.text for p in read_docx(work)[0].paras]
    orig = [p.text for p in read_docx(a.input)[0].paras]
    exp = [p.text for p in read_docx(a.expected)[0].paras]
    ce_ops = our = match = 0
    for o, e, u in zip(orig, exp, got):
        ce = set(S._ops(o.strip(), e.strip())); us = set(S._ops(o.strip(), u.strip()))
        ce_ops += len(ce); our += len(us); match += len(ce & us)
    print(f"Saved: {work}")
    print(f"LIVE: CE ops {ce_ops}, tool ops {our}, matching {match} -> recall {match / ce_ops:.1%}, "
          f"precision {match / max(our, 1):.1%}")


if __name__ == "__main__":
    main()
