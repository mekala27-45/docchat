"""A small YAML subset parser for OpenAPI documents.

Supports block mappings, block sequences, nested indentation, quoted and
plain scalars, block scalars (| and >), flow lists and maps of scalars,
comments, and multi line plain scalars folded by indentation. Anchors,
aliases, tags, and merge keys are refused by name instead of guessed at,
so a spec that needs them fails loudly with the line number.
"""
from __future__ import annotations

import json
import re

from .models import Refusal

_KEY_RE = re.compile(r"^([^:\s][^:]*?):(?:\s+(.*))?$")


def _scalar(raw):
    raw = raw.strip()
    if raw in ("", "~", "null", "Null", "NULL"):
        return None
    if raw in ("true", "True", "TRUE"):
        return True
    if raw in ("false", "False", "FALSE"):
        return False
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        try:
            return json.loads(raw)
        except ValueError:
            return raw[1:-1]
    if len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [_scalar(part) for part in _split_flow(inner)]
    if raw.startswith("{") and raw.endswith("}"):
        inner = raw[1:-1].strip()
        result = {}
        if inner:
            for part in _split_flow(inner):
                key, _, value = part.partition(":")
                result[str(_scalar(key))] = _scalar(value)
        return result
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        pass
    return raw


def _split_flow(inner):
    parts, depth, quote, current = [], 0, "", []
    for char in inner:
        if quote:
            current.append(char)
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
            current.append(char)
        elif char in "[{":
            depth += 1
            current.append(char)
        elif char in "]}":
            depth -= 1
            current.append(char)
        elif char == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if current:
        parts.append("".join(current).strip())
    return parts


def _strip_comment(line):
    quote = ""
    for i, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


class _Parser:
    def __init__(self, text):
        self.lines = []
        self.problems = []
        for number, raw in enumerate(text.splitlines(), 1):
            if "\t" in raw[: len(raw) - len(raw.lstrip())]:
                self.problems.append(f"line {number}: tab indentation is not supported")
            if not raw.strip() or raw.strip() in ("---", "...") or raw.strip().startswith("#"):
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            self.lines.append((number, indent, raw.strip(), raw))
        self.pos = 0

    def peek(self):
        return self.lines[self.pos] if self.pos < len(self.lines) else None

    def parse(self):
        if self.problems:
            raise Refusal(self.problems)
        if not self.lines:
            raise Refusal(["empty YAML document"])
        value = self._block(self.lines[0][1])
        if self.pos < len(self.lines):
            number = self.lines[self.pos][0]
            raise Refusal([f"line {number}: unexpected indentation"])
        return value

    def _block(self, indent):
        line = self.peek()
        if line is None or line[1] < indent:
            return None
        if line[2] == "-" or line[2].startswith("- "):
            return self._sequence(indent)
        if _KEY_RE.match(_strip_comment(line[2])):
            return self._mapping(indent)
        # plain scalar, possibly folded over deeper indented lines
        parts = []
        while True:
            line = self.peek()
            if line is None or line[1] < indent:
                break
            parts.append(_strip_comment(line[2]))
            self.pos += 1
        return _scalar(" ".join(parts))

    def _sequence(self, indent):
        items = []
        while True:
            line = self.peek()
            if line is None or line[1] != indent or not (line[2] == "-" or line[2].startswith("- ")):
                break
            number, _, content, _ = line
            rest = _strip_comment(content[1:].strip())
            self.pos += 1
            if not rest:
                nxt = self.peek()
                items.append(self._block(nxt[1]) if nxt and nxt[1] > indent else None)
            elif _KEY_RE.match(rest):
                # inline first key of a mapping whose keys sit at indent + 2
                virtual = indent + 2
                self.lines.insert(self.pos, (number, virtual, rest, rest))
                items.append(self._mapping(virtual))
            else:
                self._check_unsupported(rest, number)
                items.append(_scalar(rest))
        return items

    def _mapping(self, indent):
        result = {}
        while True:
            line = self.peek()
            if line is None or line[1] != indent:
                break
            match = _KEY_RE.match(_strip_comment(line[2]))
            if not match:
                break
            number = line[0]
            key = str(_scalar(match.group(1).strip()))
            raw_value = (match.group(2) or "").strip()
            self.pos += 1
            if key in result:
                self.problems.append(f"line {number}: duplicate key {key}")
            if key == "<<":
                self.problems.append(f"line {number}: merge keys are not supported")
            if raw_value in ("|", ">", "|-", ">-", "|+", ">+"):
                result[key] = self._block_scalar(indent, folded=raw_value.startswith(">"))
                continue
            if raw_value:
                self._check_unsupported(raw_value, number)
                nxt = self.peek()
                if nxt and nxt[1] > indent and not raw_value.startswith(("[", "{", '"', "'")):
                    folded = [raw_value]
                    while True:
                        nxt = self.peek()
                        if nxt is None or nxt[1] <= indent:
                            break
                        folded.append(_strip_comment(nxt[2]))
                        self.pos += 1
                    result[key] = _scalar(" ".join(folded))
                else:
                    result[key] = _scalar(raw_value)
                continue
            nxt = self.peek()
            if nxt is None or nxt[1] < indent:
                result[key] = None
            elif nxt[1] == indent and (nxt[2] == "-" or nxt[2].startswith("- ")):
                result[key] = self._sequence(indent)
            elif nxt[1] > indent:
                result[key] = self._block(nxt[1])
            else:
                result[key] = None
        if self.problems:
            raise Refusal(self.problems)
        return result

    def _block_scalar(self, parent_indent, folded):
        collected = []
        base = None
        while True:
            line = self.peek()
            if line is None or line[1] <= parent_indent:
                break
            if base is None:
                base = line[1]
            collected.append(" " * max(0, line[1] - base) + line[2])
            self.pos += 1
        if folded:
            return " ".join(part.strip() for part in collected).strip()
        return "\n".join(collected).strip("\n")

    def _check_unsupported(self, raw, number):
        if raw.startswith("&") or raw.startswith("*") or raw.startswith("!"):
            self.problems.append(f"line {number}: anchors, aliases, and tags are not supported")


def parse_yaml(text):
    return _Parser(text).parse()
