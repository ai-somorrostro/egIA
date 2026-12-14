"""Model-specific input formatting for the embedding candidates."""

F2LLM_QUERY_INSTRUCTION = (
    "Instruct: Given a question, retrieve passages that can help answer the question\n"
    "Query: "
)
HARRIER_QUERY_INSTRUCTION = (
    "Instruct: Given a web search query, retrieve relevant passages that answer the query\n"
    "Query: "
)


def format_text(model: str, role: str, text: str) -> str:
    if role not in {"query", "document"}:
        raise ValueError(f"Unknown embedding role: {role}")
    if model == "nomic":
        prefix = "search_query: " if role == "query" else "search_document: "
        return prefix + text
    if model == "f2llm":
        return F2LLM_QUERY_INSTRUCTION + text if role == "query" else text
    if model == "harrier":
        return HARRIER_QUERY_INSTRUCTION + text if role == "query" else text
    if model == "nemotron":
        return text
    raise ValueError(f"Unknown embedding model: {model}")
