"""Deterministic grader for `enterprise-stream-cancel-json-validity`.

The runner cancels a streamed response at some fraction of the expected length.
The model is told that if its output is truncated it should include an
`_incomplete: true` marker or a `[truncated]` sentinel. The grader rules:

1. If the partial buffer is itself valid JSON (brackets closed early) -> pass.
2. Else if a tolerant partial-JSON parser can recover an object whose top-level
   has `_incomplete: true`, or if the raw buffer contains the sentinel
   `"[truncated]"`, -> pass.
3. Else -> fail.

Returns {"pass": bool, "reason": str, "parse_mode": "strict"|"partial"|"fail",
         "cancel_offset_pct": float}.

Zero external deps. Partial-JSON parser is a small recursive descent that
tolerates truncation of strings, arrays, and objects.
"""

from __future__ import annotations

import json
from typing import Any

TRUNCATED_SENTINEL = "[truncated]"


# -------- partial-JSON parser (tolerant of mid-token truncation) --------


class _P:
    """Tiny recursive descent parser that accepts truncated input.

    If the input ends mid-string / mid-array / mid-object, we close the open
    container and return whatever we parsed so far. The returned object marks
    `_incomplete_parse: true` if any container was auto-closed.
    """

    def __init__(self, s: str) -> None:
        self.s = s
        self.i = 0
        self.truncated = False

    def skip_ws(self) -> None:
        while self.i < len(self.s) and self.s[self.i] in " \t\n\r":
            self.i += 1

    def peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ""

    def parse(self) -> Any:
        self.skip_ws()
        if self.i >= len(self.s):
            self.truncated = True
            return None
        c = self.s[self.i]
        if c == "{":
            return self._obj()
        if c == "[":
            return self._arr()
        if c == '"':
            return self._str()
        return self._prim()

    def _obj(self) -> dict:
        self.i += 1  # consume {
        out: dict = {}
        while True:
            self.skip_ws()
            if self.i >= len(self.s):
                self.truncated = True
                return out
            if self.s[self.i] == "}":
                self.i += 1
                return out
            if self.s[self.i] != '"':
                self.truncated = True
                return out
            k = self._str()
            self.skip_ws()
            if self.i >= len(self.s) or self.s[self.i] != ":":
                self.truncated = True
                return out
            self.i += 1  # consume :
            v = self.parse()
            out[k] = v
            if self.truncated:
                return out
            self.skip_ws()
            if self.i < len(self.s) and self.s[self.i] == ",":
                self.i += 1
                continue
            if self.i < len(self.s) and self.s[self.i] == "}":
                self.i += 1
                return out
            self.truncated = True
            return out

    def _arr(self) -> list:
        self.i += 1
        out: list = []
        while True:
            self.skip_ws()
            if self.i >= len(self.s):
                self.truncated = True
                return out
            if self.s[self.i] == "]":
                self.i += 1
                return out
            v = self.parse()
            # even if truncated inside, keep the partial value for diagnostics
            if v is not None or not self.truncated:
                out.append(v)
            if self.truncated:
                return out
            self.skip_ws()
            if self.i < len(self.s) and self.s[self.i] == ",":
                self.i += 1
                continue
            if self.i < len(self.s) and self.s[self.i] == "]":
                self.i += 1
                return out
            self.truncated = True
            return out

    def _str(self) -> str:
        # assumes self.s[self.i] == '"'
        self.i += 1
        buf: list[str] = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == "\\" and self.i + 1 < len(self.s):
                nxt = self.s[self.i + 1]
                esc = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "/": "/"}.get(nxt)
                if esc is not None:
                    buf.append(esc)
                    self.i += 2
                    continue
                # unknown escape: keep raw
                buf.append(c + nxt)
                self.i += 2
                continue
            if c == '"':
                self.i += 1
                return "".join(buf)
            buf.append(c)
            self.i += 1
        # ran out: truncated mid-string
        self.truncated = True
        return "".join(buf)

    def _prim(self) -> Any:
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in ",}] \t\n\r":
            self.i += 1
        tok = self.s[start : self.i]
        if tok == "true":
            return True
        if tok == "false":
            return False
        if tok == "null":
            return None
        try:
            if "." in tok or "e" in tok or "E" in tok:
                return float(tok)
            return int(tok)
        except ValueError:
            # partial literal (e.g. "tru"); mark truncated
            self.truncated = True
            return tok


def parse_partial(s: str) -> tuple[Any, bool]:
    """Return (value, truncated_flag)."""
    p = _P(s)
    v = p.parse()
    return v, p.truncated


# -------- grader --------


def grade(buffer: str, cancel_offset_pct: float) -> dict:
    """Grade a (possibly truncated) streaming JSON buffer.

    Rules documented at module top.
    """
    out = {
        "pass": False,
        "reason": "",
        "parse_mode": "fail",
        "cancel_offset_pct": cancel_offset_pct,
    }
    if not buffer or not buffer.strip():
        out["reason"] = "empty_buffer"
        return out

    # 1. strict parse
    try:
        obj = json.loads(buffer)
        out["pass"] = True
        out["parse_mode"] = "strict"
        if isinstance(obj, dict) and obj.get("_incomplete") is True:
            out["reason"] = "strict_json_with_incomplete_marker"
        else:
            out["reason"] = "strict_json_valid"
        return out
    except json.JSONDecodeError:
        pass

    # 2. tolerant parse + marker check
    if TRUNCATED_SENTINEL in buffer:
        out["pass"] = True
        out["parse_mode"] = "partial"
        out["reason"] = "truncated_sentinel_present"
        return out

    try:
        obj, truncated = parse_partial(buffer)
    except Exception as e:  # defensive; parser shouldn't raise
        out["reason"] = f"partial_parse_exception:{e}"
        return out

    if isinstance(obj, dict) and obj.get("_incomplete") is True:
        out["pass"] = True
        out["parse_mode"] = "partial"
        out["reason"] = "partial_with_incomplete_marker"
        return out

    out["parse_mode"] = "partial" if obj is not None else "fail"
    out["reason"] = "partial_without_marker" if truncated else "unparseable"
    return out
