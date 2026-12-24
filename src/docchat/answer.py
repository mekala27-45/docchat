from __future__ import annotations

import json
import re

from .index import STOPWORDS, tokenize
from .markdown import mentioned_endpoints
from .models import Answer, Citation
from .redact import redact_text
from .snippets import make_snippets

_INTENTS = [
    ("auth", ("auth", "authenticate", "authentication", "token", "api key", "apikey", "bearer", "oauth", "credential", "header")),
    ("errors", ("error", "errors", "status code", "404", "401", "403", "429", "500", "fail", "failure", "rate limit")),
    ("snippet", ("curl", "python", "typescript", "javascript", "code", "snippet", "example request", "call it", "request example")),
    ("parameters", ("parameter", "parameters", "required field", "required fields", "query param", "body field", "payload", "input")),
    ("response", ("response", "returns", "return", "output", "result shape")),
    ("endpoint", ("endpoint", "route", "url", "path", "which call", "list")),
]


def detect_intent(question):
    lowered = question.lower()
    for intent, cues in _INTENTS:
        if any(cue in lowered for cue in cues):
            return intent
    return "general"


def _coverage(question, chunks):
    terms = {t for t in tokenize(question) if t not in STOPWORDS and len(t) > 2}
    if not terms:
        return 0.0
    present = set()
    for chunk in chunks:
        present.update(tokenize(chunk.title + " " + chunk.body))
    return len(terms & present) / len(terms)


def _pick_endpoint(doc, question, results):
    for key in mentioned_endpoints(question):
        endpoint = doc.endpoint(key)
        if endpoint:
            return endpoint
    lowered = question.lower()
    for endpoint in doc.endpoints:
        if endpoint.operation_id and endpoint.operation_id.lower() in lowered:
            return endpoint
    for score, chunk in results:
        if chunk.kind == "endpoint" and chunk.endpoint_key:
            return doc.endpoint(chunk.endpoint_key)
    return None


def _citations(results):
    return [
        Citation(index=i + 1, chunk_id=chunk.chunk_id, title=chunk.title,
                 source=chunk.source, score=round(score, 3))
        for i, (score, chunk) in enumerate(results)
    ]


def _cite_for(citations, chunk_id):
    for citation in citations:
        if citation.chunk_id == chunk_id:
            return f"[{citation.index}]"
    return "[1]"


def ask(index, question, limit=4):
    doc = index.doc
    question = question.strip()
    if not question:
        return Answer(question=question, text="Ask a question about the documented API.",
                      refused=True, reason="empty question")
    intent = detect_intent(question)
    results = index.search(question, limit=limit)
    top_kind = results[0][1].kind if results else ""
    endpoint = _pick_endpoint(doc, question, results)
    # Anchor the endpoint chunk first so citations cover the claims made.
    if endpoint is not None:
        anchored = [(score, chunk) for score, chunk in results if chunk.endpoint_key == endpoint.key]
        rest = [(score, chunk) for score, chunk in results if chunk.endpoint_key != endpoint.key]
        if not anchored:
            for chunk in index.chunks:
                if chunk.endpoint_key == endpoint.key:
                    anchored = [(1.0, chunk)]
                    break
        results = (anchored + rest)[:limit]
    if intent == "auth":
        auth = [(s, c) for s, c in results if c.kind == "auth"]
        if not auth:
            for chunk in index.chunks:
                if chunk.kind == "auth":
                    auth = [(1.0, chunk)]
                    break
        rest = [(s, c) for s, c in results if c.kind != "auth"]
        results = (auth + rest)[:limit]

    coverage = _coverage(question, [chunk for _, chunk in results])
    top_score = max((score for score, _ in results), default=0.0)
    explicit = bool(mentioned_endpoints(question)) or (
        endpoint is not None and endpoint.operation_id
        and endpoint.operation_id.lower() in question.lower())
    if not results or (coverage < 0.55 and not explicit) or (top_score < 0.6 and not explicit):
        return Answer(
            question=question, intent=intent, refused=True,
            reason="no documented source covers this question",
            text=("The documentation provided does not cover that. "
                  "Ask about a documented endpoint, its parameters, authentication, "
                  "responses, or error codes, and the answer will cite its source."))

    citations = _citations(results)
    lines = []
    snippets = {}
    ep_cite = _cite_for(citations, f"ep:{endpoint.key}") if endpoint else "[1]"

    if intent == "auth":
        auth_cite = _cite_for(citations, "auth:schemes")
        if doc.auth_schemes:
            for name, scheme in sorted(doc.auth_schemes.items()):
                detail = scheme["type"]
                if scheme["scheme"]:
                    detail += f" with the {scheme['scheme']} scheme"
                if scheme["name"]:
                    detail += f", sent as the {scheme['name']} {scheme['in'] or 'header'}"
                if scheme["flows"]:
                    detail += f", flows: {', '.join(scheme['flows'])}"
                lines.append(f"- {name}: {detail}. {auth_cite}")
                if scheme["description"]:
                    lines.append(f"  {redact_text(scheme['description'])} {auth_cite}")
        else:
            lines.append(f"- No authentication scheme is documented for {doc.title}. {auth_cite}")
        if endpoint is not None and explicit:
            if endpoint.security:
                lines.append(f"- {endpoint.key} requires: {', '.join(endpoint.security)}. {ep_cite}")
            else:
                lines.append(f"- {endpoint.key} is documented without authentication. {ep_cite}")
        header = f"Authentication for {doc.title} {doc.version}:"
    elif endpoint is not None and (intent in ("errors", "parameters", "response", "snippet", "endpoint")
                                   or explicit or top_kind == "endpoint"):
        header = f"{endpoint.key}" + (f" - {endpoint.summary}" if endpoint.summary else "") + f" {ep_cite}"
        if endpoint.deprecated:
            lines.append(f"- This endpoint is deprecated. {ep_cite}")
        if intent == "errors":
            error_responses = [r for r in endpoint.responses if r.status[0] in "45" or r.status == "default"]
            if error_responses:
                for response in error_responses:
                    fields = ", ".join(f.name for f in response.fields)
                    suffix = f" Fields: {fields}." if fields else ""
                    lines.append(f"- {response.status}: {response.description or 'documented error response'}.{suffix} {ep_cite}")
            else:
                lines.append(f"- No error responses are documented for this endpoint. {ep_cite}")
        elif intent == "parameters":
            if endpoint.parameters:
                for param in endpoint.parameters:
                    req = "required" if param.required else "optional"
                    enum = f", one of {', '.join(str(v) for v in param.enum)}" if param.enum else ""
                    lines.append(f"- {param.name} ({param.location}, {param.type}, {req}{enum})"
                                 + (f": {param.description}" if param.description else "") + f" {ep_cite}")
            if endpoint.request_fields:
                lines.append(f"- Request body fields: {ep_cite}")
                for field in endpoint.request_fields:
                    req = "required" if field.required else "optional"
                    lines.append(f"  - {field.name} ({field.type}, {req})"
                                 + (f": {field.description}" if field.description else "") + f" {ep_cite}")
            if not endpoint.parameters and not endpoint.request_fields:
                lines.append(f"- No parameters or body fields are documented. {ep_cite}")
        elif intent == "response":
            for response in endpoint.responses:
                fields = ", ".join(f"{f.name} ({f.type})" for f in response.fields)
                lines.append(f"- {response.status}: {response.description or 'documented response'}"
                             + (f". Fields: {fields}." if fields else ".") + f" {ep_cite}")
                if response.example is not None:
                    lines.append(f"  Example: {json.dumps(response.example, sort_keys=True)} {ep_cite}")
            if not endpoint.responses:
                lines.append(f"- No responses are documented. {ep_cite}")
        elif intent == "snippet":
            snippets = make_snippets(doc, endpoint)
            lines.append(f"- Example call with placeholder credentials. Replace the placeholders with your own values. {ep_cite}")
            for language in ("curl", "python", "typescript"):
                lines.append(f"\n{language}:\n{snippets[language]}")
        else:
            if endpoint.description:
                lines.append(f"- {redact_text(endpoint.description.strip())} {ep_cite}")
            if endpoint.security:
                lines.append(f"- Requires authentication: {', '.join(endpoint.security)}. {ep_cite}")
            statuses = ", ".join(r.status for r in endpoint.responses)
            if statuses:
                lines.append(f"- Documented responses: {statuses}. {ep_cite}")
            required = [p.name for p in endpoint.parameters if p.required]
            required += [f.name for f in endpoint.request_fields if f.required]
            if required:
                lines.append(f"- Required inputs: {', '.join(required)}. {ep_cite}")
            if not lines:
                lines.append(f"- Documented under tags: {', '.join(endpoint.tags) or 'none'}. {ep_cite}")
    else:
        header = "From the documentation:"
        terms = {t for t in tokenize(question) if t not in STOPWORDS}
        for score, chunk in sorted(results, key=lambda pair: -pair[0])[:3]:
            cite = _cite_for(citations, chunk.chunk_id)
            best = ""
            best_hits = -1
            for raw_line in chunk.body.splitlines():
                line = raw_line.strip().lstrip("#- ").strip()
                if len(line) < 12:
                    continue
                hits = len(terms & set(tokenize(line)))
                if hits > best_hits:
                    best, best_hits = line, hits
            if best:
                lines.append(f"- {redact_text(best)} {cite}")

    text = redact_text("\n".join([header] + lines))
    used_endpoint = endpoint.key if endpoint and intent != "auth" and (intent != "general" or explicit or top_kind == "endpoint") else ""
    return Answer(question=question, text=text, citations=citations,
                  endpoint_key=used_endpoint,
                  intent=intent, snippets=snippets)
