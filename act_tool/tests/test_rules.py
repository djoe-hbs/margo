"""Unit tests on the ACT guideline examples (no Word needed):  python -m pytest tests -q"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import pytest  # noqa: E402

from core import Ctx, Para, Snapshot, apply_hits_to_text  # noqa: E402
from engine import Lexicons, load_profile, load_rules, scan_rule  # noqa: E402

RULES = {r.id: r for r in load_rules()}
PROFILE = load_profile(os.path.join(HERE, "profiles", "26-2499_Saji.yaml"))
LEX = Lexicons(os.path.join(HERE, "lexicons"))


def run(rule_id, text, role="text", style="Text", profile=None, fmt=None):
    snap = Snapshot([Para(idx=0, text=text, style=style, role=role)])
    font = (lambda p, s, e: fmt) if fmt is not None else None
    ctx = Ctx(snap, profile or PROFILE, LEX, font=font)
    hits = [h for h in scan_rule(RULES[rule_id], ctx) if h.is_edit]
    return apply_hits_to_text(text, hits)


@pytest.mark.parametrize("rid,src,exp", [
    ("0.4", "We optimise the aluminium behaviour.", "We optimize the aluminum behavior."),
    ("3.2", "a non-linear model", "a nonlinear model"),
    ("3.2", "semi-infinite plate", "semi-infinite plate"),
    ("3.13", "Michaelis-Menten kinetics", "Michaelis–Menten kinetics"),
    ("3.12", "at the electrode-electrolyte interface", "at the electrode–electrolyte interface"),
    ("2.17-range", "between 20-30 samples", "between 20–30 samples"),
    ("2.32", "on 02.06.2026", "on 2 June 2026"),
    ("2.32", "on June 2nd, 2026", "on 2 June 2026"),
    ("SI-space", "at 32mA for", "at 32 mA for"),
    ("SI-degC", "heated to 80◦C", "heated to 80 °C"),
    ("SI-times", "an 8x8 grid", "an 8 × 8 grid"),
    ("TIME-text", "for 240 min at", "for 240 minutes at"),
    ("14.4.1-dot", "KAl(SO4)2 12H2O was used", "KAl(SO4)2·12H2O was used"),
    ("14.4.1-ox", "iron (II) chloride", "iron(II) chloride"),
    ("14.4.7a", "a 1.5-M HCl solution", "a 1.5 M HCl solution"),
    ("14.4.9b", "the △H of reaction", "the ΔH of reaction"),
    ("1.27-latin", "metals (e.g. Ni) and Wang and et al. showed", "metals (e.g., Ni) and Wang et al. showed"),
    ("8-callout", "as shown in Fig. 2.4,", "as shown in Figure 2.4,"),
    ("14.2-callout", "using Equation 2.3", "using Eq. (2.3)"),
    ("15.2.9f", "see http://www.wiley.com for", "see www.wiley.com for"),
])
def test_examples(rid, src, exp):
    assert run(rid, src) == exp


def test_heading_case():
    assert run("7-case", "2.1 INTRODUCTION TO THE METHODS", role="heading", style="1 hd") == \
        "2.1 Introduction to the Methods"


def test_reference_and_last_author():
    src = "5 O. Şahiner, O. T. Can and M. Solak, Can. J. Chem. Eng., 2026, 104, 4435–4452."
    assert run("15-and", src, role="reference", style="Refs") == \
        "5 O. Şahiner, O. T. Can, M. Solak, Can. J. Chem. Eng., 2026, 104, 4435–4452."


def test_doi():
    src = "1 A. B. Smith, Green Chem., 2020, 22, 1–9. DOI: 10.1039/abc123"
    assert "https://doi.org/10.1039/abc123" in run("15-doi", src, role="reference", style="Refs")


def test_citation_brackets():
    assert run("CIT-format", "as reported (1, 2).") == "as reported [1,2]."


def test_german_rules_inactive_for_english_title():
    ok, _ = RULES["1.24a"].applicable(PROFILE)
    assert not ok
