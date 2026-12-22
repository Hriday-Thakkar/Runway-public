"""Check JSON against the types in `frontend/src/data/contract.ts`.

A small reader for the part of TypeScript that file uses: `export type` aliases, object types with
optional (`?`) keys, unions, string literals, `T[]`, `Record<K, V>` and `null`. It lets a contract
test say "this response is a `Home`", so a removed, renamed or mistyped field fails the test.

    check(response.json(), "Home")      # raises AssertionError naming the path of the first problem
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

CONTRACT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "data" / "contract.ts"
TOKEN = re.compile(
    r"\s*('(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|[A-Za-z_][\w]*|\||\[\]|[{}<>:;,?=]|\d+)"
)


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(?m)(?<![:'\"])//.*$", "", text)


def _tokens(text: str) -> list[str]:
    out, pos = [], 0
    while pos < len(text):
        if not text[pos:].strip():
            break
        match = TOKEN.match(text, pos)
        if not match:
            raise ValueError(f"cannot read contract.ts near {text[pos : pos + 30]!r}")
        out.append(match.group(1))
        pos = match.end()
    return out


class _Parser:
    def __init__(self, tokens: list[str]) -> None:
        self.t, self.i = tokens, 0

    def peek(self) -> str | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, expect: str | None = None) -> str:
        token = self.t[self.i]
        if expect is not None and token != expect:
            raise ValueError(f"expected {expect!r}, got {token!r} at {self.i}")
        self.i += 1
        return token

    def type(self):
        if self.peek() == "|":
            self.take()
        parts = [self.postfix()]
        while self.peek() == "|":
            self.take()
            parts.append(self.postfix())
        return parts[0] if len(parts) == 1 else ("union", parts)

    def postfix(self):
        node = self.primary()
        while self.peek() == "[]":
            self.take()
            node = ("array", node)
        return node

    def primary(self):
        token = self.take()
        if token == "{":
            return self.object()
        if token[0] in "'\"":
            return ("literal", token[1:-1])
        if token == "Record":
            self.take("<")
            self.type()
            self.take(",")
            value = self.type()
            self.take(">")
            return ("record", value)
        if token == "Partial":
            raise ValueError("Partial<> is not supported by ts_contract")
        return ("ref", token)

    def object(self):
        fields = {}
        while self.peek() != "}":
            name = self.take()
            optional = self.peek() == "?"
            if optional:
                self.take()
            self.take(":")
            fields[name.strip("'\"")] = (self.type(), optional)
            while self.peek() in (";", ","):
                self.take()
        self.take("}")
        return ("object", fields)


@cache
def _aliases() -> dict[str, object]:
    tokens = _tokens(_strip_comments(CONTRACT.read_text(encoding="utf-8")))
    aliases, i = {}, 0
    while i < len(tokens):
        if tokens[i] == "export" and tokens[i + 1] == "type":
            parser = _Parser(tokens)
            parser.i = i + 4
            try:
                aliases[tokens[i + 2]] = parser.type()
            except (ValueError, IndexError):
                aliases[tokens[i + 2]] = ("unsupported",)  # `Partial<Pick<...>>` and the like
            i = max(parser.i, i + 1)
        else:
            i += 1
    return aliases


_PRIMITIVES = {"string": str, "boolean": bool}


def _matches(value, node, path: str) -> None:
    kind = node[0]
    if kind == "unsupported":
        raise AssertionError(f"{path}: this contract type uses TypeScript ts_contract cannot read")
    if kind == "union":
        errors = []
        for option in node[1]:
            try:
                _matches(value, option, path)
                return
            except AssertionError as error:
                errors.append(str(error))
        raise AssertionError(f"{path}: no option fits ({'; '.join(errors)})")
    if kind == "literal":
        assert value == node[1], f"{path}: expected {node[1]!r}, got {value!r}"
    elif kind == "array":
        assert isinstance(value, list), f"{path}: expected a list, got {type(value).__name__}"
        for n, item in enumerate(value):
            _matches(item, node[1], f"{path}[{n}]")
    elif kind == "record":
        assert isinstance(value, dict), f"{path}: expected an object"
        for key, item in value.items():
            _matches(item, node[1], f"{path}.{key}")
    elif kind == "object":
        assert isinstance(value, dict), f"{path}: expected an object, got {type(value).__name__}"
        fields = node[1]
        for name, (field, optional) in fields.items():
            if name not in value:
                assert optional, f"{path}: missing key {name!r}"
                continue
            _matches(value[name], field, f"{path}.{name}")
        extra = set(value) - set(fields)
        assert not extra, f"{path}: key {sorted(extra)} is not in contract.ts"
    else:
        _matches_ref(value, node[1], path)


def _matches_ref(value, name: str, path: str) -> None:
    if name == "null":
        assert value is None, f"{path}: expected null, got {value!r}"
    elif name == "number":
        ok = isinstance(value, int | float) and not isinstance(value, bool)
        assert ok, f"{path}: expected a number, got {value!r}"
    elif name in _PRIMITIVES:
        assert isinstance(value, _PRIMITIVES[name]), f"{path}: expected {name}, got {value!r}"
    elif name == "unknown":
        pass
    else:
        assert name in _aliases(), f"{path}: contract.ts has no type {name}"
        _matches(value, _aliases()[name], path)


def check(value, type_name: str) -> None:
    """Raise AssertionError unless `value` fits the contract type `type_name`."""
    _matches_ref(value, type_name, type_name)
