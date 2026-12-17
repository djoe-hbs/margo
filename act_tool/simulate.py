"""Offline simulation: run every applicable rule on a .docx as if every change were accepted, then compare
the result with the copyeditor's output file (accepted text), paragraph by paragraph.

usage: python simulate.py <input.docx> <expected_output.docx> [profile.yaml] [--diffs] [--rule ID]
"""
import argparse
import difflib
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from core import Ctx, FLAG, overlaps  # noqa: E402
from docx_snapshot import OfflineDoc, read_docx  # noqa: E402
from engine import Lexicons, load_profile, load_rules, scan_rule  # noqa: E402


def run_all(doc, profile, rules, only=None, include_default_off=False):
    lex = Lexicons(os.path.join(HERE, "lexicons"))
    applied = Counter()
    queries = []
    for r in rules:
        if only and r.id not in only:
            continue
        if not r.default_on and not include_default_off and not only:
            continue
        ctx = Ctx(doc.snap, profile, lex, font=doc.font, formatted=doc.formatted)
        hits = scan_rule(r, ctx)
        per_para = defaultdict(list)
        for h in hits:
            per_para[h.para].append(h)
        for pi, hs in per_para.items():
            delta = 0
            taken = []
            for h in sorted(hs, key=lambda h: (h.start, h.end)):
                if h.mode == FLAG or h.query:
                    queries.append((r.id, pi, h.old, h.query))
                    continue
                span = (h.start, max(h.end, h.start + 1))
                if h.is_edit and overlaps(taken, *span):
                    continue
                d = doc.apply(h, delta)
                if h.is_edit:
                    taken.append(span)
                delta += d
                applied[r.id] += 1
    return applied, queries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("expected")
    ap.add_argument("profile", nargs="?", default=os.path.join(HERE, "profiles", "26-2499_Saji.yaml"))
    ap.add_argument("--diffs", action="store_true")
    ap.add_argument("--rule", action="append")
    ap.add_argument("--queries", action="store_true")
    ap.add_argument("--para", type=int, action="append", help="list every rule hit for these paragraphs")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    profile = load_profile(a.profile)
    rules = load_rules()
    doc = OfflineDoc(a.input, profile.get("styles"))
    if a.para:
        lex = Lexicons(os.path.join(HERE, "lexicons"))
        ctx = Ctx(doc.snap, profile, lex, font=doc.font, formatted=doc.formatted)
        for pi in a.para:
            p = doc.snap.paras[pi]
            print(f"### para {pi} [{p.style} / {p.role}] {p.text!r}")
        for r in rules:
            for h in scan_rule(r, ctx):
                if h.para in a.para:
                    print(f"  p{h.para} {r.id:16s} {h.mode:8s} [{h.start}:{h.end}] {h.old!r} -> {h.new!r} "
                          f"fmt={h.fmt or ''} {h.note or ''} {h.query or ''}")
        return
    orig = [p.text for p in doc.snap.paras]
    exp_snap, _ = read_docx(a.expected, profile.get("styles"))
    exp = [p.text for p in exp_snap.paras]
    applied, queries = run_all(doc, profile, rules, only=set(a.rule) if a.rule else None)
    ours = [p.text for p in doc.snap.paras]

    if len(exp) != len(orig):
        print(f"WARNING: paragraph count differs (input {len(orig)}, expected {len(exp)}); comparing by position")
    n = min(len(exp), len(orig))
    ce_ops = our_ops = match_ops = 0
    exact = changed = 0
    for i in range(n):
        o, e, u = orig[i].strip(), exp[i].strip(), ours[i].strip()
        ce = set(_ops(o, e))
        us = set(_ops(o, u))
        ce_ops += len(ce)
        our_ops += len(us)
        match_ops += len(ce & us)
        if o != e:
            changed += 1
            if u == e:
                exact += 1
        if a.diffs and (u != e):
            print(f"--- para {i} [{doc.snap.paras[i].style}]")
            sm = difflib.SequenceMatcher(None, e, u, autojunk=False)
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == "equal":
                    continue
                ctxs = e[max(0, i1 - 25):i1]
                ctxe = e[i2:i2 + 15]
                print(f"   …{ctxs}[CE:{e[i1:i2]!r} | TOOL:{u[j1:j2]!r}]{ctxe}…")
    print("\n=== Applied changes per rule ===")
    for k, v in applied.most_common():
        print(f"  {k:16s} {v}")
    print(f"\nCE paragraphs changed: {changed}; reproduced exactly: {exact}")
    print(f"CE edit operations: {ce_ops}; tool edit operations: {our_ops}; matching: {match_ops}")
    if ce_ops:
        print(f"Recall (CE edits reproduced): {match_ops / ce_ops:.1%}   "
              f"Precision (tool edits also made by CE): {match_ops / max(our_ops, 1):.1%}")
    print(f"Queries raised: {len(queries)}")
    if a.queries:
        for rid, pi, old, q in queries:
            print(f"  [{rid}] p{pi} «{old[:40]}» {q}")


def _ops(a, b):
    """Character-level edit operations as hashable tuples (position-independent context)."""
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            ctx = a[max(0, i1 - 6):i1]
            out.append((tag, ctx, a[i1:i2], b[j1:j2]))
    return out


if __name__ == "__main__":
    main()
