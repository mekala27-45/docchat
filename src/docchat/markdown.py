from __future__ import annotations

import re

from .models import Chunk
from .redact import redact_text

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_ENDPOINT = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/[A-Za-z0-9_\-/{}.]+)")


def parse_markdown(text, source="guide.md"):
    """Split a Markdown guide into heading sections with stable chunk ids."""
    chunks = []
    title = "Overview"
    lines = []
    in_fence = False

    def flush():
        body = redact_text("\n".join(lines).strip())
        if body or chunks == []:
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "section"
            chunks.append(Chunk(
                chunk_id=f"md:{source}:{slug}-{len(chunks)}", title=title,
                body=body, source=source, kind="guide"))

    for raw in text.splitlines():
        if raw.strip().startswith("```"):
            in_fence = not in_fence
            lines.append(raw)
            continue
        match = None if in_fence else _HEADING.match(raw)
        if match and len(match.group(1)) <= 3:
            if lines or chunks:
                flush()
            title = match.group(2).strip()
            lines = []
        else:
            lines.append(raw)
    flush()
    return [chunk for chunk in chunks if chunk.body]


def mentioned_endpoints(text):
    return sorted({f"{method} {path}" for method, path in _ENDPOINT.findall(text or "")})
