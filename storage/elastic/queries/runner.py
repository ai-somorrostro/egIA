"""CLI and programmatic runner for egIA Elasticsearch catalog queries."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storage.elastic.queries.catalog import (
    QUERY_CATALOG,
    QueryDefinition,
    get_query_definition,
    list_query_definitions,
)
from storage.elastic.sync import ElasticConfig, build_es_client


def _try_load_dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(override=False)
    except ImportError:
        pass


def format_devtools_block(definition: QueryDefinition, *, index_name: str) -> str:
    """Render a query as a ready-to-paste Kibana Dev Tools request."""
    body_json = json.dumps(definition.build(), ensure_ascii=False, indent=2)
    return (
        f"# {definition.query_id}: {definition.question}\n"
        f"GET {index_name}/_search\n"
        f"{body_json}"
    )


def execute_query_definition(
    client: Any,
    definition: QueryDefinition,
    *,
    index_name: str,
    query_kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute one ``QueryDefinition`` against Elasticsearch and interpret its result."""
    body = definition.build(**(query_kwargs or {}))
    response = dict(client.search(index=index_name, **body))
    interpreted = definition.interpret(response)
    return {
        "query_id": definition.query_id,
        "index_name": index_name,
        "question": definition.question,
        "description": definition.description,
        "techniques": list(definition.techniques),
        "optimization_notes": definition.optimization_notes,
        "request_body": body,
        "interpretation": interpreted,
    }


def run_queries(
    query_ids: list[str] | None = None,
    *,
    index_name: str | None = None,
    es_client: Any | None = None,
    es_config: ElasticConfig | None = None,
) -> list[dict[str, Any]]:
    """Run selected catalog queries (or all when ``query_ids`` is omitted)."""
    cfg = es_config or ElasticConfig.from_env(index_name=index_name)
    target_index = index_name or cfg.index_name
    client = es_client or build_es_client(cfg)

    definitions = (
        [get_query_definition(qid) for qid in query_ids]
        if query_ids
        else list_query_definitions()
    )
    return [
        execute_query_definition(client, definition, index_name=target_index)
        for definition in definitions
    ]


def render_markdown_report(
    results: list[dict[str, Any]],
    *,
    index_name: str,
) -> str:
    """Format executed query results and interpretations into a Markdown report."""
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# Informe de ejecución de consultas Elasticsearch (`egIA`)",
        "",
        f"- **Índice consultado:** `{index_name}`",
        f"- **Generado:** {generated_at}",
        f"- **Consultas ejecutadas:** {len(results)}",
        "",
    ]
    for item in results:
        interp = item["interpretation"]
        lines.extend(
            [
                f"## `{item['query_id']}`",
                "",
                f"- **Pregunta:** {item['question']}",
                f"- **Técnicas:** {', '.join(f'`{t}`' for t in item['techniques'])}",
                f"- **Optimización:** {item['optimization_notes']}",
                f"- **Latencia (`took`):** {interp['took_ms']} ms | **Total hits:** {interp['total_hits']}",
                f"- **Interpretación:** {interp['summary']}",
                "",
            ]
        )
        samples = interp.get("samples") or []
        buckets = interp.get("buckets") or []
        if samples:
            lines.append("**Muestra de resultados:**")
            lines.append("")
            for idx, s in enumerate(samples[:3], start=1):
                title = s.get("title") or "(sin título)"
                media = s.get("media") or "-"
                pub = s.get("published_at") or "-"
                lines.append(f"{idx}. **[{media}]** {title} (`{pub}`, score={s.get('score')})")
                hl = s.get("highlight") or {}
                for field_frags in hl.values():
                    if field_frags:
                        lines.append(f"   - Fragmento resaltado: {field_frags[0]}")
                        break
            lines.append("")
        if buckets:
            lines.append("**Resumen de agregaciones (top buckets):**")
            lines.append("")
            lines.append("```json")
            lines.append(json.dumps(buckets[:5], ensure_ascii=False, indent=2))
            lines.append("```")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _resolve_selected_ids(args: argparse.Namespace) -> list[str]:
    if args.all or not args.query:
        return list(QUERY_CATALOG.keys())
    return list(args.query)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Execute or export documented Elasticsearch queries for egIA."
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all catalog queries and the questions they answer.",
    )
    parser.add_argument(
        "--query",
        action="append",
        help="Query ID to run/export (repeatable). Defaults to all with --all.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run or export all queries in the catalog.",
    )
    parser.add_argument(
        "--index",
        default=None,
        help="Override target Elasticsearch index (default from ES_INDEX_ARTICLES / egia-articles-chunks).",
    )
    parser.add_argument(
        "--export-devtools",
        action="store_true",
        help="Print Kibana Dev Tools blocks without contacting Elasticsearch.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON output instead of human-readable text.",
    )
    parser.add_argument(
        "--save-report",
        type=Path,
        default=None,
        help="Optional Markdown file path to save execution results and interpretations.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    es_client: Any | None = None,
    es_config: ElasticConfig | None = None,
) -> int:
    _try_load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = es_config or ElasticConfig.from_env(index_name=args.index)
    target_index = args.index or cfg.index_name

    if args.list:
        for definition in list_query_definitions():
            print(f"{definition.query_id}: {definition.question}")
            print(f"  Técnicas: {', '.join(definition.techniques)}")
        return 0

    try:
        selected_ids = _resolve_selected_ids(args)
        definitions = [get_query_definition(qid) for qid in selected_ids]
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.export_devtools:
        blocks = [format_devtools_block(d, index_name=target_index) for d in definitions]
        print("\n\n".join(blocks))
        return 0

    results = run_queries(
        selected_ids,
        index_name=target_index,
        es_client=es_client,
        es_config=cfg,
    )

    if args.save_report is not None:
        report_text = render_markdown_report(results, index_name=target_index)
        args.save_report.parent.mkdir(parents=True, exist_ok=True)
        args.save_report.write_text(report_text, encoding="utf-8")

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for item in results:
            interp = item["interpretation"]
            print(f"[{item['query_id']}] {item['question']}")
            print(f"  -> {interp['summary']}")
        if args.save_report is not None:
            print(f"\nInforme guardado en: {args.save_report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
