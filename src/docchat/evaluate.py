from __future__ import annotations

import json

from .answer import ask
from .drift import compare, verdict
from .index import Index
from .models import Refusal
from .openapi import load_spec_text, parse_openapi
from .sample import SAMPLE_GUIDE, sample_spec
from .yamlmini import parse_yaml

LABELED = [
    # question, expected intent, expected endpoint, must contain, refused
    ("How do I authenticate with a bearer token?", "auth", "", ["bearerAuth", "Authorization"], False),
    ("What errors can POST /orders return?", "errors", "POST /orders", ["400", "401"], False),
    ("Show me a curl example for createOrder", "snippet", "POST /orders", ["curl", "customer_id"], False),
    ("What are the required fields for POST /orders?", "parameters", "POST /orders", ["customer_id", "items"], False),
    ("What does GET /orders/{order_id} return?", "response", "GET /orders/{order_id}", ["200", "total_cents"], False),
    ("How does pagination work with next_cursor?", "general", "", ["next_cursor"], False),
    ("Which endpoint cancels an order and starts the refund?", "endpoint", "POST /orders/{order_id}/cancel", ["cancel"], False),
    ("What is the pricing for the enterprise plan?", "general", "", [], True),
    ("Does the API support GraphQL subscriptions over websockets?", "general", "", [], True),
    ("How do I reset my account password by email?", "general", "", [], True),
]


def run_evaluation():
    gates = []
    doc = parse_openapi(sample_spec("1.0.0"), source="sample")
    index = Index(doc, guides=[("guide.md", SAMPLE_GUIDE)])

    exact = 0
    cited = 0
    for question, intent, endpoint, contains, refused in LABELED:
        answer = ask(index, question)
        ok = (answer.intent == intent and answer.refused == refused
              and (not endpoint or answer.endpoint_key == endpoint)
              and all(text in answer.text for text in contains))
        exact += 1 if ok else 0
        if refused or (answer.citations and "[1]" in answer.text):
            cited += 1
    gates.append(("labeled questions exact", exact == len(LABELED), f"{exact}/{len(LABELED)}"))
    gates.append(("every answer cited or refused", cited == len(LABELED), f"{cited}/{len(LABELED)}"))

    snippet_answer = ask(index, "Show python and typescript code to create an order with POST /orders")
    snippets_ok = all(lang in snippet_answer.snippets for lang in ("curl", "python", "typescript"))
    placeholders = "<token>" in snippet_answer.snippets.get("curl", "")
    gates.append(("snippets in three languages with placeholders", snippets_ok and placeholders,
                  ",".join(sorted(snippet_answer.snippets))))

    secret_answer = ask(index, "How do I authenticate and send the token header?")
    guide_chunk = next(c for c in index.chunks if c.kind == "guide" and "Getting started" in c.title)
    redacted = "abcdef1234567890" not in guide_chunk.body and "abcdef1234567890" not in secret_answer.text
    gates.append(("planted secret redacted from index and answers", redacted, "bearer token masked"))

    yaml_text = (
        "openapi: 3.1.0\n"
        "info:\n  title: Mini API\n  version: 0.1.0\n"
        "paths:\n  /ping:\n    get:\n      operationId: ping\n      summary: Ping\n"
        "      responses:\n        '200':\n          description: OK\n")
    yaml_doc = load_spec_text(yaml_text, source="mini.yaml")
    gates.append(("yaml subset spec parsed", yaml_doc.endpoints[0].key == "GET /ping",
                  yaml_doc.endpoints[0].key))

    json_doc = load_spec_text(json.dumps(sample_spec("1.0.0")), source="sample.json")
    gates.append(("json spec parsed with refs resolved",
                  len(json_doc.endpoints) == 6
                  and any(f.name == "total_cents" for f in json_doc.endpoint("GET /orders/{order_id}").responses[0].fields),
                  f"{len(json_doc.endpoints)} endpoints"))

    old = parse_openapi(sample_spec("1.0.0"), source="v1")
    new = parse_openapi(sample_spec("2.0.0"), source="v2")
    changes = compare(old, new)
    kinds = {(c.kind, c.severity) for c in changes}
    expected = {
        ("endpoint_removed", "breaking"), ("endpoint_added", "minor"),
        ("required_request_field_added", "breaking"), ("enum_value_removed", "breaking"),
        ("response_field_removed", "breaking"), ("auth_changed", "breaking"),
        ("deprecated", "major"), ("parameter_added", "minor"),
        ("parameter_type_changed", "minor"), ("response_added", "minor"),
    }
    gates.append(("planted drift exact kinds", expected <= kinds,
                  f"{len(changes)} changes, verdict {verdict(changes)}"))
    gates.append(("drift verdict breaking", verdict(changes) == "breaking", verdict(changes)))
    gates.append(("identical specs stable", compare(old, old) == [], "0 changes"))

    refused_inputs = 0
    bad_inputs = [
        "openapi: 3.1.0\ninfo:\n  version: 1\npaths: {}\n",
        '{"openapi": "9.9", "info": {"title": "X"}, "paths": {"/a": {"get": {}}}}',
        "a: &anchor 1\nb: *anchor\n",
        '{"openapi": "3.1.0", "info": {"title": "X"}, "paths": {"/a": {"get": {"responses": {"200": {"$ref": "#/components/responses/Missing"}}}}}}',
    ]
    for bad in bad_inputs:
        try:
            load_spec_text(bad, source="bad")
        except Refusal:
            refused_inputs += 1
    try:
        parse_yaml("a:\n\tb: 1\n")
    except Refusal:
        refused_inputs += 1
    gates.append(("invalid inputs refused", refused_inputs == 5, f"{refused_inputs}/5"))

    search_hits = index.search("cancel order refund", limit=3)
    top_is_cancel = bool(search_hits) and "cancel" in search_hits[0][1].chunk_id
    gates.append(("bm25 top hit is the cancel endpoint", top_is_cancel,
                  search_hits[0][1].chunk_id if search_hits else "none"))

    return gates
