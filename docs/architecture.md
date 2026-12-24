# Architecture

## Modules

- `yamlmini` parses the YAML subset OpenAPI documents actually use in
  practice: block mappings and sequences, quoted and plain scalars, block
  scalars, flow lists and maps, comments. Anchors, aliases, tags, merge
  keys, tab indentation, and duplicate keys raise a refusal naming the line.
  Refusing beats misparsing a contract.
- `openapi` validates the document, resolves local references with cycle
  protection, and flattens each operation into an endpoint record:
  parameters (shared path level ones included), request fields with nested
  paths like `items[].sku`, responses with fields and examples, security
  requirements, and deprecation.
- `markdown` splits guides into heading sections. Fenced code does not split
  sections. Endpoint mentions in prose are detectable.
- `redact` masks secret shaped text and sensitive example keys. It runs
  before indexing and again on composed answers, so exports inherit the
  protection.
- `index` builds one chunk per endpoint, one for authentication schemes, one
  for the overview, and one per guide section. BM25 with title terms counted
  three times. Tokenization folds simple plurals and maps authentication,
  authorization, cancellation, and pagination wording onto shared terms.
- `answer` classifies intent from cue phrases, anchors the named or best
  endpoint chunk, and composes structured lines per intent. General
  questions extract the best matching line from the top sources.
- `snippets` renders curl, Python, and TypeScript calls. Required query
  parameters and path values are filled from examples, defaults, enums, or
  format aware placeholders. Credentials are always placeholders.
- `drift` compares endpoint records field by field and grades each change.
- `export` renders answers and drift as Markdown, HTML with escaping, and
  JSON from the same objects the command line prints.
- `sample` and `evaluate` hold the planted Harbor Orders API, its version 2,
  the guide, and the labeled gates.

## Refusal rule

An answer needs retrieved sources whose combined vocabulary covers at least
55 percent of the question content terms, with a minimum retrieval score.
Naming an endpoint or operation id explicitly bypasses the coverage gate,
because the user pointed at a documented operation directly. Everything else
below the line returns a refusal that names what can be asked instead. The
threshold was set from the labeled set: supported questions cover 60 percent
or more, unsupported ones 50 percent or less.

## Drift grading

Breaking: removed endpoint, new required parameter or request field,
parameter or field becoming required, removed parameter, enum value loss,
removed success response, removed response field, narrowed type, added
authentication requirement. Major: deprecation, removed error response,
removed request field, loosened authentication. Minor: additions of
endpoints, optional inputs, responses, and response fields, and widening
type moves such as integer to number. The verdict is the worst grade present.

## Tradeoffs

Extractive answers over generated prose: every sentence traces to a spec
field or guide line, which is the point of a documentation assistant.
A YAML subset over a dependency: the standard library has no YAML parser,
and refusing unsupported constructs keeps behavior predictable offline.
BM25 over embeddings: deterministic, inspectable, and strong on the exact
vocabulary of paths, field names, and status codes.
