import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from docchat.answer import ask, detect_intent
from docchat.cli import main
from docchat.drift import compare, verdict
from docchat.evaluate import run_evaluation
from docchat.export import answer_dict, drift_html, drift_markdown
from docchat.index import Index, tokenize
from docchat.markdown import mentioned_endpoints, parse_markdown
from docchat.models import Refusal
from docchat.openapi import load_spec_text, parse_openapi
from docchat.redact import contains_secret, redact_text, redact_value
from docchat.sample import SAMPLE_GUIDE, sample_spec
from docchat.snippets import make_snippets
from docchat.yamlmini import parse_yaml

ROOT = Path(__file__).resolve().parents[1]


def sample_index():
    doc = parse_openapi(sample_spec("1.0.0"), source="sample")
    return Index(doc, guides=[("guide.md", SAMPLE_GUIDE)])


class YamlTests(unittest.TestCase):
    def test_nested_maps_and_sequences(self):
        data = parse_yaml("a:\n  b: 1\n  c:\n    - x\n    - name: y\n      v: 2\n")
        self.assertEqual(data, {"a": {"b": 1, "c": ["x", {"name": "y", "v": 2}]}})

    def test_scalars_and_flow(self):
        data = parse_yaml("a: true\nb: 3.5\nc: [one, 2]\nd: {k: v}\ne: 'it''s'\nf: null\n")
        self.assertEqual(data, {"a": True, "b": 3.5, "c": ["one", 2],
                                "d": {"k": "v"}, "e": "it's", "f": None})

    def test_block_scalar_and_comments(self):
        data = parse_yaml("# note\ndescription: |\n  line one\n  line two # kept\nnext: 1 # dropped\n")
        self.assertEqual(data["description"], "line one\nline two # kept")
        self.assertEqual(data["next"], 1)

    def test_folded_scalar(self):
        data = parse_yaml("description: >\n  folded over\n  two lines\n")
        self.assertEqual(data["description"], "folded over two lines")

    def test_anchors_refused(self):
        with self.assertRaises(Refusal):
            parse_yaml("a: &x 1\n")

    def test_duplicate_key_refused(self):
        with self.assertRaises(Refusal):
            parse_yaml("a: 1\na: 2\n")

    def test_example_yaml_spec(self):
        doc = load_spec_text((ROOT / "examples/openapi.yaml").read_text(), source="openapi.yaml")
        self.assertEqual([ep.key for ep in doc.endpoints], ["GET /orders", "POST /orders"])
        self.assertEqual(doc.endpoint("GET /orders").parameters[0].enum,
                         ["pending", "paid", "shipped", "cancelled"])


class OpenApiTests(unittest.TestCase):
    def setUp(self):
        self.doc = parse_openapi(sample_spec("1.0.0"), source="sample")

    def test_endpoints_and_auth(self):
        self.assertEqual(len(self.doc.endpoints), 6)
        self.assertEqual(sorted(self.doc.auth_schemes), ["apiKeyAuth", "bearerAuth"])
        self.assertEqual(self.doc.base_url, "https://api.harbor.example.com/v1")

    def test_refs_resolved_into_fields(self):
        get_order = self.doc.endpoint("getOrder")
        names = [f.name for f in get_order.responses[0].fields]
        self.assertIn("total_cents", names)
        error_fields = [f.name for f in get_order.responses[1].fields]
        self.assertEqual(error_fields, ["code", "message", "request_id"])

    def test_shared_path_parameters(self):
        delete = self.doc.endpoint("DELETE /orders/{order_id}")
        self.assertEqual([p.name for p in delete.parameters], ["order_id"])
        self.assertTrue(delete.parameters[0].required)

    def test_nested_request_fields(self):
        create = self.doc.endpoint("createOrder")
        names = [f.name for f in create.request_fields]
        self.assertIn("items[].sku", names)
        self.assertIn("items[].quantity", names)

    def test_invalid_specs_refused_with_problems(self):
        for bad in ("{}", '{"openapi": "3.1.0", "info": {}, "paths": {}}', "not a spec"):
            with self.assertRaises(Refusal):
                load_spec_text(bad, source="bad")

    def test_external_ref_refused(self):
        spec = sample_spec("1.0.0")
        spec["paths"]["/orders"]["get"]["responses"]["200"] = {"$ref": "https://example.com/x.json"}
        with self.assertRaises(Refusal):
            parse_openapi(spec)


class RedactTests(unittest.TestCase):
    def test_bearer_and_api_key(self):
        self.assertNotIn("abcdef1234567890", redact_text("Authorization: Bearer abcdef1234567890XYZ"))
        self.assertNotIn("hunter2secret", redact_text("api_key=hunter2secret"))
        self.assertTrue(contains_secret("Authorization: Bearer abcdef1234567890XYZ"))

    def test_sensitive_keys_masked_deep(self):
        value = redact_value({"user": "ajay", "password": "p", "nested": {"access_token": "t"}})
        self.assertEqual(value, {"user": "ajay", "password": "<redacted>",
                                 "nested": {"access_token": "<redacted>"}})

    def test_plain_text_untouched(self):
        text = "Send a bearer token in the Authorization header."
        self.assertEqual(redact_text(text), text)


class IndexAnswerTests(unittest.TestCase):
    def setUp(self):
        self.index = sample_index()

    def test_tokenize_aliases(self):
        self.assertIn("auth", tokenize("Authentication"))
        self.assertIn("cancel", tokenize("cancellation"))

    def test_search_ranks_cancel_first_among_endpoints(self):
        hits = self.index.search("cancel order refund", limit=5)
        endpoint_hits = [c for _, c in hits if c.kind == "endpoint"]
        self.assertEqual(endpoint_hits[0].endpoint_key, "POST /orders/{order_id}/cancel")

    def test_auth_answer_cited(self):
        answer = ask(self.index, "How do I authenticate with a bearer token?")
        self.assertFalse(answer.refused)
        self.assertEqual(answer.intent, "auth")
        self.assertIn("bearerAuth", answer.text)
        self.assertIn("[1]", answer.text)

    def test_short_auth_question(self):
        answer = ask(self.index, "How do I authenticate?")
        self.assertFalse(answer.refused)

    def test_errors_answer(self):
        answer = ask(self.index, "What errors can POST /orders return?")
        self.assertIn("400", answer.text)
        self.assertIn("401", answer.text)
        self.assertNotIn("201", answer.text)

    def test_parameters_answer(self):
        answer = ask(self.index, "What are the required fields for POST /orders?")
        self.assertIn("customer_id (string, required)", answer.text)
        self.assertIn("note (string, optional)", answer.text)

    def test_unsupported_refused(self):
        for question in ("What is the pricing for the enterprise plan?",
                         "Does the API support GraphQL subscriptions?",
                         "How do I reset my account password by email?"):
            answer = ask(self.index, question)
            self.assertTrue(answer.refused, question)
            self.assertEqual(answer.citations, [])

    def test_guide_answer_cites_guide(self):
        answer = ask(self.index, "How does pagination work with next_cursor?")
        self.assertFalse(answer.refused)
        self.assertIn("next_cursor", answer.text)
        self.assertTrue(any(c.source == "guide.md" for c in answer.citations))

    def test_intent_detection(self):
        self.assertEqual(detect_intent("show curl code"), "snippet")
        self.assertEqual(detect_intent("which status code on failure"), "errors")

    def test_answer_dict_is_json_ready(self):
        data = answer_dict(ask(self.index, "What errors can POST /orders return?"))
        json.dumps(data)
        self.assertEqual(data["endpoint"], "POST /orders")


class SnippetTests(unittest.TestCase):
    def setUp(self):
        self.doc = parse_openapi(sample_spec("1.0.0"), source="sample")

    def test_three_languages(self):
        snippets = make_snippets(self.doc, self.doc.endpoint("createOrder"))
        self.assertEqual(sorted(snippets), ["curl", "python", "typescript"])
        self.assertIn("requests.post", snippets["python"])
        self.assertIn("fetch(", snippets["typescript"])
        self.assertIn("customer_id", snippets["curl"])

    def test_path_and_query_filled(self):
        snippets = make_snippets(self.doc, self.doc.endpoint("getOrder"))
        self.assertIn("/orders/ord_123", snippets["curl"])
        listing = make_snippets(self.doc, self.doc.endpoint("listOrders"))
        self.assertNotIn("status=", listing["curl"])  # optional params stay out

    def test_placeholders_not_secrets(self):
        snippets = make_snippets(self.doc, self.doc.endpoint("createOrder"))
        joined = "\n".join(snippets.values())
        self.assertIn("<token>", joined)
        self.assertNotIn("abcdef", joined)


class DriftTests(unittest.TestCase):
    def setUp(self):
        self.old = parse_openapi(sample_spec("1.0.0"), source="v1")
        self.new = parse_openapi(sample_spec("2.0.0"), source="v2")
        self.changes = compare(self.old, self.new)

    def test_verdict_breaking(self):
        self.assertEqual(verdict(self.changes), "breaking")

    def test_expected_kinds(self):
        kinds = {(c.kind, c.severity) for c in self.changes}
        for expected in (("endpoint_removed", "breaking"), ("endpoint_added", "minor"),
                         ("required_request_field_added", "breaking"),
                         ("enum_value_removed", "breaking"),
                         ("response_field_removed", "breaking"),
                         ("auth_changed", "breaking"), ("deprecated", "major")):
            self.assertIn(expected, kinds)

    def test_identical_stable(self):
        self.assertEqual(compare(self.old, self.old), [])
        self.assertEqual(verdict([]), "stable")

    def test_exports_escape(self):
        markdown = drift_markdown(self.old, self.new, self.changes)
        self.assertIn("Verdict: breaking", markdown)
        page = drift_html(self.old, self.new, self.changes)
        self.assertIn("<table>", page)
        self.assertNotIn("<script", page)


class MarkdownCliEvalTests(unittest.TestCase):
    def test_markdown_chunks_and_mentions(self):
        chunks = parse_markdown(SAMPLE_GUIDE, source="guide.md")
        titles = [c.title for c in chunks]
        self.assertIn("Pagination", titles)
        self.assertIn("GET /orders", mentioned_endpoints(SAMPLE_GUIDE))
        joined = "\n".join(c.body for c in chunks)
        self.assertNotIn("abcdef1234567890", joined)

    def test_evaluation_gates(self):
        gates = run_evaluation()
        self.assertTrue(all(ok for _, ok, _ in gates), gates)

    def test_cli_eval_and_ask(self):
        self.assertEqual(main(["eval"]), 0)
        self.assertEqual(main(["ask", "What errors can POST /orders return?"]), 0)
        self.assertEqual(main(["ask", "What is the enterprise pricing?"]), 2)

    def test_cli_drift_breaking_exit(self):
        code = main(["drift", str(ROOT / "examples/openapi.json"),
                     str(ROOT / "examples/openapi-v2.json")])
        self.assertEqual(code, 1)

    def test_cli_unknown_endpoint_refused(self):
        self.assertEqual(main(["snippets", "GET /nope"]), 2)


if __name__ == "__main__":
    unittest.main()
