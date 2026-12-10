"""LLM-callable tools for egIA."""

from agent.tools.google_fact_check import (
    GOOGLE_FACT_CHECK_TOOL_NAME,
    GOOGLE_FACT_CHECK_TOOL_SCHEMA,
    GoogleFactCheckTool,
)

__all__ = [
    "GOOGLE_FACT_CHECK_TOOL_NAME",
    "GOOGLE_FACT_CHECK_TOOL_SCHEMA",
    "GoogleFactCheckTool",
]
