"""Agent loop coordinating LLM tool calling with Google Fact Check verification."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agent.tools.google_fact_check import (
    GOOGLE_FACT_CHECK_TOOL_NAME,
    GOOGLE_FACT_CHECK_TOOL_SCHEMA,
    FactCheckToolExecution,
    GoogleFactCheckTool,
)
from api.schemas import FactCheckClaim
from api.services.synthesis import LLMChatClient, ToolCallingUnsupportedError

logger = logging.getLogger("egia.agent.loop")

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)
_STOPWORDS_ES = {
    "que", "qué", "como", "cómo", "cuando", "cuándo", "cual", "cuál", "donde", "dónde",
    "quien", "quién", "por", "para", "con", "sin", "sobre", "entre", "desde", "hasta",
    "hacia", "segun", "según", "del", "las", "los", "una", "uno", "unos", "unas",
    "este", "esta", "estos", "estas", "ese", "esa", "eso", "cierto", "verdad", "falso",
    "pasa", "paso", "pasado", "ocurre", "ocurrido", "sabe", "sabemos", "dice", "dicen",
    "hay", "son", "esta", "está", "estan", "están", "era", "fue", "han", "has", "habia",
    "acuerdo", "alcanzado", "llegaria", "llegaría", "tributa", "supero", "superó",
    "espana", "españa", "nivel", "respecto", "mas", "más", "menos", "nuevo", "nueva",
    "nuevos", "nuevas", "noticias", "noticia", "medios",
}


def _keyword_fallback_query(question: str, *, max_terms: int = 3) -> str:
    tokens = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]+", question)
    kept: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        low = tok.lower()
        if len(low) < 3 or low in _STOPWORDS_ES or low in seen:
            continue
        seen.add(low)
        kept.append(tok)
    if not kept:
        return question.strip()
    # Prefer proper nouns / longer terms while preserving natural order of top candidates.
    ranked = sorted(
        enumerate(kept),
        key=lambda item: (-(1 if item[1][0].isupper() else 0), -len(item[1]), item[0]),
    )[:max_terms]
    ranked.sort(key=lambda item: item[0])
    return " ".join(tok for _, tok in ranked)

FACT_CHECK_AGENT_SYSTEM_PROMPT = (
    "Eres el agente verificador de egIA. Tu misión es contrastar el consenso de las "
    "noticias recuperadas con la verdad verificada mediante la herramienta "
    "`google_fact_check_search`. Primero llama a la herramienta `google_fact_check_search` "
    "con una consulta breve y clara que resuma la afirmación principal de la pregunta. "
    "Después de recibir los resultados de verificación, devuelve EXCLUSIVAMENTE un objeto "
    "JSON válido con estas claves:\n"
    '- "consensus_truth_percentage": número entre 0 y 100 indicando qué porcentaje de '
    "veracidad tiene el consenso de los medios frente a la verificación oficial.\n"
    '- "reality_summary": resumen claro en español (2-4 frases) explicando cuál es la '
    "realidad comprobada según la noticia de fact check.\n"
    '- "comparison_explanation": breve explicación en español (1-2 frases) comparando '
    "el consenso de los medios con la verificación de Google Fact Check."
)

COMPARISON_ONLY_SYSTEM_PROMPT = (
    "Eres el verificador de egIA. Compara el consenso de los medios con los resultados "
    "obtenidos de Google Fact Check y responde EXCLUSIVAMENTE con un objeto JSON válido:\n"
    '- "consensus_truth_percentage": número entre 0 y 100.\n'
    '- "reality_summary": resumen claro en español (2-4 frases) de la noticia real según el fact check.\n'
    '- "comparison_explanation": breve explicación en español (1-2 frases) comparando consenso y realidad.'
)


@dataclass(frozen=True, slots=True)
class FactCheckAgentResult:
    """Outcome of running the Google Fact Check tool loop and LLM truth comparison."""

    execution: FactCheckToolExecution
    tool_called: bool
    llm_invoked_tool: bool
    consensus_truth_percentage: float | None = None
    reality_summary: str | None = None
    comparison_explanation: str | None = None


def parse_comparison_json(raw_text: str | None) -> dict[str, Any] | None:
    """Extract structured comparison JSON from an LLM response."""
    if not raw_text or not raw_text.strip():
        return None
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()

    candidate_strings = [cleaned]
    match = _JSON_BLOCK_RE.search(cleaned)
    if match:
        candidate_strings.append(match.group(0))

    for candidate in candidate_strings:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            continue
    return None


def _coerce_percentage(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if 0.0 <= num <= 1.0 and str(value).strip().startswith("0."):
        num *= 100.0
    return round(max(0.0, min(100.0, num)), 1)


def _format_claims_for_prompt(claims: list[FactCheckClaim]) -> str:
    blocks: list[str] = []
    for idx, claim in enumerate(claims[:5], start=1):
        lines = [f"Afirmación {idx}: {claim.text}"]
        if claim.claimant:
            lines.append(f"Origen afirmación: {claim.claimant}")
        for rev in claim.reviews[:3]:
            pub = rev.publisher_name or rev.publisher_site or "Verificador"
            rating = rev.textual_rating or rev.verdict
            title = rev.title or ""
            url = rev.url or ""
            lines.append(
                f"  - Verificador: {pub} | Calificación: {rating} ({rev.verdict}) | "
                f"Título: {title} | Enlace: {url}"
            )
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


class FactCheckAgentLoop:
    """Runs tool-calling verification with Google Fact Check and compares with consensus."""

    def __init__(
        self,
        *,
        fact_check_tool: GoogleFactCheckTool,
        chat_client: LLMChatClient | None = None,
        claim_filter: Callable[[str, list[FactCheckClaim]], list[FactCheckClaim]] | None = None,
    ) -> None:
        self.fact_check_tool = fact_check_tool
        self.chat_client = chat_client
        self.claim_filter = claim_filter

    def _apply_claim_filter(
        self,
        question: str,
        execution: FactCheckToolExecution,
    ) -> FactCheckToolExecution:
        if self.claim_filter is None or not execution.claims:
            return execution
        filtered = self.claim_filter(question, execution.claims)
        serialized = [claim.model_dump(mode="json") for claim in filtered]
        status = "checked" if filtered else "no_claims_found"
        return FactCheckToolExecution(
            status=status,
            query_used=execution.query_used,
            claims=filtered,
            payload={
                "status": status,
                "query_used": execution.query_used,
                "claims_count": len(filtered),
                "claims": serialized,
            },
            error=execution.error,
        )

    def _extract_fields(
        self, raw_text: str | None
    ) -> tuple[float | None, str | None, str | None]:
        parsed = parse_comparison_json(raw_text)
        if not parsed:
            return None, None, None
        pct = _coerce_percentage(parsed.get("consensus_truth_percentage"))
        reality = parsed.get("reality_summary")
        comparison = parsed.get("comparison_explanation")
        reality_str = str(reality).strip() if isinstance(reality, str) and reality.strip() else None
        comp_str = (
            str(comparison).strip()
            if isinstance(comparison, str) and comparison.strip()
            else None
        )
        return pct, reality_str, comp_str

    def _generate_search_query(self, question: str) -> str:
        if self.chat_client is None:
            return _keyword_fallback_query(question)
        try:
            raw = self.chat_client.complete(
                [
                    {
                        "role": "system",
                        "content": (
                            "Extrae ÚNICAMENTE entre 2 y 3 palabras clave del tema principal "
                            "para buscar verificaciones en Google Fact Check. Sin comillas, "
                            "sin signos de interrogación ni explicaciones."
                        ),
                    },
                    {"role": "user", "content": question.strip()},
                ],
                max_tokens=24,
            )
            cleaned = re.sub(r'["\'¿?¡!.,;:]+', " ", raw).strip()
            cleaned = re.sub(r"\s+", " ", cleaned)
            words = cleaned.split()
            if 1 <= len(words) <= 5:
                return cleaned
        except Exception as exc:
            logger.debug("Falling back to deterministic keyword extraction: %s", exc)
        return _keyword_fallback_query(question)

    def _compare_without_tools(
        self,
        *,
        question: str,
        consensus_summary: str,
        claims: list[FactCheckClaim],
    ) -> tuple[float | None, str | None, str | None]:
        if self.chat_client is None or not claims:
            return None, None, None
        user_prompt = (
            f"Pregunta del usuario: {question.strip()}\n\n"
            f"Consenso común de los medios:\n{consensus_summary.strip()}\n\n"
            f"Resultados de Google Fact Check:\n{_format_claims_for_prompt(claims)}\n\n"
            "Devuelve únicamente el JSON solicitado."
        )
        try:
            text = self.chat_client.complete(
                [
                    {"role": "system", "content": COMPARISON_ONLY_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=384,
            )
            return self._extract_fields(text)
        except Exception as exc:
            logger.warning("LLM comparison after fact-check failed: %s", exc)
            return None, None, None

    def run(
        self,
        *,
        question: str,
        consensus_summary: str,
        fallback_query: str | None = None,
    ) -> FactCheckAgentResult:
        """Use LLM tool calling (with graceful fallback) to verify and compare consensus."""
        query_seed = (fallback_query or question).strip()
        if not self.fact_check_tool.is_configured:
            execution = self.fact_check_tool.execute(query_seed)
            return FactCheckAgentResult(
                execution=execution,
                tool_called=False,
                llm_invoked_tool=False,
            )

        if self.chat_client is None:
            execution = self.fact_check_tool.execute(query_seed)
            return FactCheckAgentResult(
                execution=execution,
                tool_called=True,
                llm_invoked_tool=False,
            )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": FACT_CHECK_AGENT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Pregunta del usuario: {question.strip()}\n\n"
                    f"Consenso común de los medios:\n{consensus_summary.strip()}"
                ),
            },
        ]

        execution: FactCheckToolExecution | None = None
        llm_invoked_tool = False

        try:
            first_msg = self.chat_client.complete_message(
                messages,
                tools=[GOOGLE_FACT_CHECK_TOOL_SCHEMA],
                tool_choice="auto",
                max_tokens=384,
            )
            tool_calls = first_msg.get("tool_calls") or []
            if tool_calls:
                messages.append(
                    {
                        "role": "assistant",
                        "content": first_msg.get("content") or "",
                        "tool_calls": tool_calls,
                    }
                )
                for call in tool_calls:
                    fn = call.get("function") or {}
                    if fn.get("name") != GOOGLE_FACT_CHECK_TOOL_NAME:
                        continue
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except ValueError:
                        args = {}
                    tool_query = str(args.get("query") or query_seed).strip() or query_seed
                    lang = args.get("language_code")
                    execution = self._apply_claim_filter(
                        question,
                        self.fact_check_tool.execute(
                            tool_query,
                            language_code=str(lang) if lang else None,
                        ),
                    )
                    llm_invoked_tool = True
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id") or "call_fact_check_1",
                            "name": GOOGLE_FACT_CHECK_TOOL_NAME,
                            "content": json.dumps(execution.payload, ensure_ascii=False),
                        }
                    )
                    break

                if llm_invoked_tool and execution is not None:
                    if not execution.claims:
                        return FactCheckAgentResult(
                            execution=execution,
                            tool_called=True,
                            llm_invoked_tool=True,
                        )
                    second_msg = self.chat_client.complete_message(
                        messages,
                        max_tokens=384,
                    )
                    pct, reality, comp = self._extract_fields(second_msg.get("content"))
                    return FactCheckAgentResult(
                        execution=execution,
                        tool_called=True,
                        llm_invoked_tool=True,
                        consensus_truth_percentage=pct,
                        reality_summary=reality,
                        comparison_explanation=comp,
                    )
        except ToolCallingUnsupportedError as exc:
            logger.info("LLM endpoint does not support native tool calling, falling back: %s", exc)
        except Exception as exc:
            logger.warning("Agent tool loop failed, falling back to direct tool execution: %s", exc)

        # Fallback: extract concise query for Google Fact Check and compare via plain chat completion.
        search_query = self._generate_search_query(query_seed)
        execution = self._apply_claim_filter(
            question,
            self.fact_check_tool.execute(search_query),
        )
        if not execution.claims and execution.status == "no_claims_found":
            compact_kw = _keyword_fallback_query(query_seed, max_terms=2)
            if compact_kw.lower() != search_query.lower():
                retry_exec = self._apply_claim_filter(
                    question,
                    self.fact_check_tool.execute(compact_kw),
                )
                if retry_exec.claims:
                    execution = retry_exec
        if not execution.claims:
            return FactCheckAgentResult(
                execution=execution,
                tool_called=True,
                llm_invoked_tool=False,
            )

        pct, reality, comp = self._compare_without_tools(
            question=question,
            consensus_summary=consensus_summary,
            claims=execution.claims,
        )
        return FactCheckAgentResult(
            execution=execution,
            tool_called=True,
            llm_invoked_tool=False,
            consensus_truth_percentage=pct,
            reality_summary=reality,
            comparison_explanation=comp,
        )
