# docchat

Ask an OpenAPI spec and its Markdown guides questions, and get answers that
cite the exact endpoint or guide section they came from. When the docs do not
cover a question, docchat refuses instead of guessing.

Live demo: https://mekala27-45.github.io/docchat/

Python standard library only. No dependencies, no network calls, no keys.
Everything runs offline against files you already have.

## What it does

- Parses OpenAPI 3.x and 2.x documents in JSON or a YAML subset (block maps
  and sequences, quoted scalars, block scalars, flow collections). Anchors,
  aliases, tags, and merge keys are refused by name with the line number.
- Resolves local `$ref` pointers into endpoint parameters, request fields,
  response fields, examples, and authentication schemes.
- Indexes every endpoint plus each Markdown guide section with BM25,
  title weighted, with light term normalization for auth and cancel wording.
- Answers by intent: authentication, error codes, required parameters and
  body fields, response shape, example calls, endpoint lookup, and general
  guide questions. Every claim carries a citation like `[1]` that maps to a
  named source.
- Refuses unsupported questions. Coverage of the question terms against the
  retrieved sources must clear a threshold, so pricing, GraphQL, or password
  reset questions against an orders API get a refusal, not a hallucination.
- Generates curl, Python, and TypeScript snippets with path and required
  query values filled in and placeholder credentials.
- Redacts secret shaped text (bearer and basic credentials, API keys,
  tokens, JWTs, sensitive example fields) before indexing, so a leaked token
  in a guide never reaches an answer or export.
- Compares two spec versions and grades drift as breaking, major, or minor:
  removed endpoints, new required inputs, enum value loss, response field
  removal, type changes, authentication changes, deprecations, and additions.

## Quick start

```bash
PYTHONPATH=src python -m docchat demo
PYTHONPATH=src python -m docchat eval
PYTHONPATH=src python -m docchat ask "What errors can POST /orders return?"
PYTHONPATH=src python -m docchat ask --spec examples/openapi.yaml --guide examples/guide.md \
  "How does pagination work with next_cursor?"
PYTHONPATH=src python -m docchat search "cancel order refund"
PYTHONPATH=src python -m docchat snippets "POST /orders"
PYTHONPATH=src python -m docchat drift examples/openapi.json examples/openapi-v2.json
```

Exit codes: 0 success, 1 evaluation failure or breaking drift, 2 refused
input or an unsupported question.

## Sample

The planted Harbor Orders API has 6 endpoints, bearer and API key schemes,
nested line items, and a guide with pagination, refunds, and rate limits.
Version 2 removes an endpoint, adds a required field, drops an enum value
and a response field, tightens authentication, and deprecates a customer
endpoint, so the drift report verdict is breaking with 8 breaking, 1 major,
and 8 minor changes.

## Verification

- 38 unit tests across the YAML subset, OpenAPI parsing, redaction, index,
  answers, snippets, drift, exports, and the command line.
- Evaluation gates: 10 labeled questions exact on intent, endpoint, and
  refusal; every non refused answer cited; snippets in three languages with
  placeholders; planted secret redacted; YAML and JSON specs parsed with
  references resolved; planted drift kinds exact; identical specs stable;
  5 invalid inputs refused.
- Continuous integration runs tests, evaluation, and an example question on
  Python 3.11, 3.12, and 3.13.

## Architecture

See `docs/architecture.md` for module boundaries, the refusal rule, drift
grading, and tradeoffs. The demo page at `docs/index.html` is self contained
with sample data and no external assets.

## Limits

- YAML support is a subset. Full YAML features are refused, not misparsed.
- Only local `#/` references resolve. External reference files are refused.
- Answers are extractive and structured from the spec. There is no language
  model, so phrasing follows the documentation.
- Drift grading is a documented heuristic. A removed optional request field
  is major, not breaking; teams with stricter contracts should treat the
  report as a review list.

## Roadmap

- OpenAPI callbacks and webhooks as indexable chunks.
- Multi file specs with relative reference resolution.
- Answer confidence display from retrieval coverage.
- Drift allowlist file for accepted breaking changes.
