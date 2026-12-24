from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .answer import ask
from .drift import compare, verdict
from .evaluate import run_evaluation
from .export import answer_dict, answer_markdown, drift_dict, drift_html, drift_markdown, to_json
from .index import Index
from .models import Refusal
from .openapi import load_spec_text, parse_openapi
from .sample import SAMPLE_GUIDE, sample_spec
from .snippets import make_snippets


def _load(path):
    return load_spec_text(Path(path).read_text(encoding="utf-8"), source=Path(path).name)


def _index_for(args):
    doc = _load(args.spec) if getattr(args, "spec", None) else parse_openapi(sample_spec("1.0.0"), source="sample")
    guides = []
    for guide in getattr(args, "guide", None) or []:
        guides.append((Path(guide).name, Path(guide).read_text(encoding="utf-8")))
    if not getattr(args, "spec", None) and not guides:
        guides = [("guide.md", SAMPLE_GUIDE)]
    return Index(doc, guides=guides)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="docchat",
                                     description="Ask an OpenAPI spec and its guides, with citations.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("demo", help="run the planted Harbor Orders sample")
    sub.add_parser("eval", help="run labeled evaluation gates")

    ask_parser = sub.add_parser("ask", help="ask a question")
    ask_parser.add_argument("question")
    ask_parser.add_argument("--spec")
    ask_parser.add_argument("--guide", action="append")
    ask_parser.add_argument("--format", choices=("text", "markdown", "json"), default="text")

    search_parser = sub.add_parser("search", help="search endpoints and guide sections")
    search_parser.add_argument("query")
    search_parser.add_argument("--spec")
    search_parser.add_argument("--guide", action="append")
    search_parser.add_argument("--limit", type=int, default=5)

    index_parser = sub.add_parser("index", help="show index statistics")
    index_parser.add_argument("--spec")
    index_parser.add_argument("--guide", action="append")

    snippet_parser = sub.add_parser("snippets", help="print call snippets for an endpoint")
    snippet_parser.add_argument("endpoint", help="for example POST /orders or createOrder")
    snippet_parser.add_argument("--spec")

    drift_parser = sub.add_parser("drift", help="compare two spec versions")
    drift_parser.add_argument("old")
    drift_parser.add_argument("new")
    drift_parser.add_argument("--format", choices=("markdown", "json", "html"), default="markdown")
    drift_parser.add_argument("--out", help="directory for drift.md, drift.json, drift.html")

    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            index = _index_for(argparse.Namespace(spec=None, guide=None))
            print(json.dumps(index.stats(), indent=2, sort_keys=True))
            for question in (
                "How do I authenticate with a bearer token?",
                "What are the required fields for POST /orders?",
                "Show me a curl example for createOrder",
                "What is the pricing for the enterprise plan?",
            ):
                answer = ask(index, question)
                print(f"\nQ: {question}\n{answer.text}")
                for citation in answer.citations:
                    print(f"  [{citation.index}] {citation.title} ({citation.source})")
            old = parse_openapi(sample_spec("1.0.0"), source="v1")
            new = parse_openapi(sample_spec("2.0.0"), source="v2")
            print("\n" + drift_markdown(old, new, compare(old, new)))
            return 0
        if args.command == "eval":
            gates = run_evaluation()
            failed = 0
            for name, ok, detail in gates:
                print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
                failed += 0 if ok else 1
            print(f"{len(gates) - failed}/{len(gates)} gates passed")
            return 1 if failed else 0
        if args.command == "ask":
            answer = ask(_index_for(args), args.question)
            if args.format == "json":
                print(to_json(answer_dict(answer)), end="")
            elif args.format == "markdown":
                print(answer_markdown(answer), end="")
            else:
                print(answer.text)
                for citation in answer.citations:
                    print(f"[{citation.index}] {citation.title} ({citation.source})")
            return 2 if answer.refused else 0
        if args.command == "search":
            index = _index_for(args)
            for score, chunk in index.search(args.query, limit=args.limit):
                print(f"{score:.3f} {chunk.chunk_id} {chunk.title}")
            return 0
        if args.command == "index":
            print(json.dumps(_index_for(args).stats(), indent=2, sort_keys=True))
            return 0
        if args.command == "snippets":
            doc = _load(args.spec) if args.spec else parse_openapi(sample_spec("1.0.0"), source="sample")
            endpoint = doc.endpoint(args.endpoint)
            if endpoint is None:
                raise Refusal([f"unknown endpoint {args.endpoint}"])
            for language, code in make_snippets(doc, endpoint).items():
                print(f"# {language}\n{code}\n")
            return 0
        if args.command == "drift":
            old, new = _load(args.old), _load(args.new)
            changes = compare(old, new)
            if args.out:
                out = Path(args.out)
                out.mkdir(parents=True, exist_ok=True)
                (out / "drift.md").write_text(drift_markdown(old, new, changes), encoding="utf-8")
                (out / "drift.json").write_text(to_json(drift_dict(old, new, changes)), encoding="utf-8")
                (out / "drift.html").write_text(drift_html(old, new, changes), encoding="utf-8")
                print(f"wrote drift reports to {out}")
            elif args.format == "json":
                print(to_json(drift_dict(old, new, changes)), end="")
            elif args.format == "html":
                print(drift_html(old, new, changes), end="")
            else:
                print(drift_markdown(old, new, changes), end="")
            return 1 if verdict(changes) == "breaking" else 0
    except Refusal as refusal:
        for problem in refusal.problems:
            print(f"refused: {problem}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
