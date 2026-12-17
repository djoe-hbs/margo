"""Thread-safe in-app console: every part of Margo writes short status lines here; the UI polls and shows them.

    from console import con
    con.info("Read 306 paragraphs")
    con.warn("Key 1 hit its rate limit – trying key 2")
"""
from __future__ import annotations

import datetime as dt
import threading

MAX_LINES = 2000


class Console:
    def __init__(self):
        self._lock = threading.Lock()
        self._lines: list = []
        self._seq = 0

    def _add(self, level: str, msg: str, src: str = ""):
        with self._lock:
            self._seq += 1
            self._lines.append({"n": self._seq, "t": dt.datetime.now().strftime("%H:%M:%S"),
                                "level": level, "src": src, "msg": str(msg)})
            if len(self._lines) > MAX_LINES:
                del self._lines[: len(self._lines) - MAX_LINES]

    def info(self, msg, src=""):
        self._add("info", msg, src)

    def ok(self, msg, src=""):
        self._add("ok", msg, src)

    def warn(self, msg, src=""):
        self._add("warn", msg, src)

    def error(self, msg, src=""):
        self._add("error", msg, src)

    def since(self, n: int) -> list:
        with self._lock:
            return [x for x in self._lines if x["n"] > n]

    def last(self) -> int:
        with self._lock:
            return self._seq

    def clear(self):
        with self._lock:
            self._lines.clear()

    def text(self) -> str:
        with self._lock:
            return "\n".join(f"{x['t']} {x['level'].upper():5} {x['src'] + ': ' if x['src'] else ''}{x['msg']}"
                             for x in self._lines)


con = Console()
