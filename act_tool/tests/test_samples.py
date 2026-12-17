"""Crafted manuscripts with planted errors (tests/samples.py), checked offline - no Word needed."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import samples  # noqa: E402


def test_samples_offline():
    assert samples.run_offline() == 0
