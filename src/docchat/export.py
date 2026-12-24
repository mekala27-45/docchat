from __future__ import annotations

import html
import json
from dataclasses import asdict

from .drift import verdict
from .redact import redact_text


def answer_dict(answer):
    return {
        "question": answer.question,
        "intent": answer.intent,
        "endpoint": answer.endpoint_key,
        "refused": answer.refused,
        "reason": answer.reason,
        "answer": redact_text(answer.text),
        "citations": [asdict(c) for c in answer.citations],
        "snippets": answer.snippets,
    }


def answer_markdown(answer):
    lines = [f"## {answer.question}", "", redact_text(answer.text), ""]
    if answer.citations:
        lines.append("Sources:")
        for citation in answer.citations:
            lines.append(f"- [{citation.index}] {citation.title} ({citation.source})")
    return "\n".join(lines) + "\n"


def drift_dict(old, new, changes):
    counts = {level: sum(1 for c in changes if c.severity == level)
              for level in ("breaking", "major", "minor")}
    return {
        "from_version": old.version, "to_version": new.version,
        "verdict": verdict(changes), "counts": counts,
        "changes": [asdict(c) for c in changes],
    }


def drift_markdown(old, new, changes):
    data = drift_dict(old, new, changes)
    lines = [f"# Drift {old.title} {old.version} to {new.version}", "",
             f"Verdict: {data['verdict']}. Breaking {data['counts']['breaking']}, "
             f"major {data['counts']['major']}, minor {data['counts']['minor']}.", ""]
    for change in changes:
        lines.append(f"- [{change.severity}] {change.endpoint}: {change.detail} ({change.kind})")
    if not changes:
        lines.append("- No changes detected.")
    return "\n".join(lines) + "\n"


def drift_html(old, new, changes):
    data = drift_dict(old, new, changes)
    rows = "".join(
        f"<tr><td>{html.escape(c.severity)}</td><td>{html.escape(c.endpoint)}</td>"
        f"<td>{html.escape(c.detail)}</td><td>{html.escape(c.kind)}</td></tr>"
        for c in changes)
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>Drift {html.escape(old.title)}</title></head><body>"
            f"<h1>Drift {html.escape(old.title)} {html.escape(old.version)} to {html.escape(new.version)}</h1>"
            f"<p>Verdict: {html.escape(data['verdict'])}</p>"
            f"<table><thead><tr><th>Severity</th><th>Endpoint</th><th>Detail</th><th>Kind</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></body></html>\n")


def to_json(data):
    return json.dumps(data, indent=2, sort_keys=True) + "\n"
