from __future__ import annotations

import json
import math
import re
from collections import Counter

from .markdown import parse_markdown
from .models import Chunk
from .redact import redact_text

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is", "are",
    "how", "what", "which", "when", "where", "who", "why", "do", "does", "can", "i",
    "me", "my", "it", "this", "that", "be", "by", "at", "from", "as", "if", "then",
    "show", "give", "tell", "please", "use", "using", "used",
}

_TOKEN = re.compile(r"[a-z0-9]+")


_ALIASES = {
    "authentication": "auth", "authenticate": "auth", "authenticates": "auth",
    "authorization": "auth", "authorize": "auth", "authorized": "auth",
    "cancellation": "cancel", "cancelled": "cancel", "cancelling": "cancel",
    "pagination": "page", "paginate": "page",
}


def tokenize(text):
    tokens = []
    for raw in _TOKEN.findall(str(text).lower()):
        raw = _ALIASES.get(raw, raw)
        tokens.append(raw)
        # split camelCase already flattened; keep simple plural folding
        if len(raw) > 3 and raw.endswith("s") and not raw.endswith("ss") and raw not in STOPWORDS:
            tokens.append(raw[:-1])
    return tokens


def _field_line(field):
    bits = [field.name, field.type]
    if getattr(field, "format", ""):
        bits.append(field.format)
    bits.append("required" if field.required else "optional")
    if field.enum:
        bits.append("one of " + ", ".join(str(v) for v in field.enum))
    if field.description:
        bits.append(field.description)
    return " ".join(bits)


def endpoint_chunks(doc):
    chunks = []
    for ep in doc.endpoints:
        lines = [f"{ep.key} {ep.summary}", ep.description,
                 "tags " + " ".join(ep.tags), "operation " + ep.operation_id]
        if ep.deprecated:
            lines.append("deprecated")
        for param in ep.parameters:
            lines.append(f"parameter {param.location} " + _field_line(param))
        for field in ep.request_fields:
            lines.append("request body field " + _field_line(field))
        if ep.request_example is not None:
            lines.append("request example " + json.dumps(ep.request_example, sort_keys=True))
        for response in ep.responses:
            lines.append(f"response {response.status} {response.description}")
            for field in response.fields:
                lines.append(f"response {response.status} field " + _field_line(field))
            if response.example is not None:
                lines.append(f"response {response.status} example " + json.dumps(response.example, sort_keys=True))
        if ep.security:
            lines.append("authentication required " + " ".join(ep.security))
        else:
            lines.append("authentication none public")
        chunks.append(Chunk(
            chunk_id=f"ep:{ep.key}", title=f"{ep.key} {ep.summary}".strip(),
            body=redact_text("\n".join(line for line in lines if line.strip())),
            source=doc.source or "spec", kind="endpoint", endpoint_key=ep.key))
    if doc.auth_schemes:
        lines = []
        for name, scheme in sorted(doc.auth_schemes.items()):
            lines.append(
                f"authentication scheme {name} type {scheme['type']} scheme {scheme['scheme']} "
                f"header {scheme['name']} in {scheme['in']} flows {' '.join(scheme['flows'])} {scheme['description']}")
        chunks.append(Chunk(
            chunk_id="auth:schemes", title=f"{doc.title} authentication",
            body=redact_text("\n".join(lines)), source=doc.source or "spec", kind="auth"))
    if doc.description:
        chunks.append(Chunk(
            chunk_id="doc:overview", title=f"{doc.title} overview",
            body=redact_text(doc.description), source=doc.source or "spec", kind="overview"))
    return chunks


class Index:
    """BM25 over endpoint and guide chunks with field weighted titles."""

    def __init__(self, doc, guides=None):
        self.doc = doc
        self.chunks = endpoint_chunks(doc)
        for source, text in (guides or []):
            self.chunks.extend(parse_markdown(text, source=source))
        self._tf = []
        self._lengths = []
        doc_freq = Counter()
        for chunk in self.chunks:
            weighted = tokenize(chunk.title) * 3 + tokenize(chunk.body)
            counts = Counter(weighted)
            self._tf.append(counts)
            self._lengths.append(sum(counts.values()) or 1)
            for token in counts:
                doc_freq[token] += 1
        total = len(self.chunks)
        self._avg_len = sum(self._lengths) / total if total else 1.0
        self._idf = {
            token: math.log(1 + (total - freq + 0.5) / (freq + 0.5))
            for token, freq in doc_freq.items()
        }

    def search(self, query, limit=5):
        terms = [t for t in tokenize(query) if t not in STOPWORDS]
        if not terms:
            return []
        scores = []
        k1, b = 1.5, 0.75
        for i, counts in enumerate(self._tf):
            score = 0.0
            matched = 0
            for term in set(terms):
                freq = counts.get(term, 0)
                if not freq:
                    continue
                matched += 1
                denom = freq + k1 * (1 - b + b * self._lengths[i] / self._avg_len)
                score += self._idf.get(term, 0.0) * freq * (k1 + 1) / denom
            if score > 0:
                coverage = matched / len(set(terms))
                scores.append((score * (0.5 + 0.5 * coverage), self.chunks[i]))
        scores.sort(key=lambda pair: (-pair[0], pair[1].chunk_id))
        return scores[:limit]

    def stats(self):
        return {
            "title": self.doc.title,
            "version": self.doc.version,
            "endpoints": len(self.doc.endpoints),
            "chunks": len(self.chunks),
            "auth_schemes": sorted(self.doc.auth_schemes),
            "tags": sorted({tag for ep in self.doc.endpoints for tag in ep.tags}),
        }
