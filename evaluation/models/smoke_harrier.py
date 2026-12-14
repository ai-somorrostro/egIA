"""Check a running local llama.cpp embedding server with Harrier Q6_K."""

from __future__ import annotations

import json
import math
from urllib.request import Request, urlopen

ENDPOINT = "http://127.0.0.1:8080/v1/embeddings"
QUERY = (
    "Instruct: Given a web search query, retrieve relevant passages that answer the query\n"
    "Query: What is a healthy daily protein intake?"
)
DOCUMENT = "Adults need protein as part of a balanced diet."
EXPECTED_DIMENSIONS = 5376


def main() -> None:
    payload = json.dumps({"input": [QUERY, DOCUMENT]}).encode("utf-8")
    request = Request(
        ENDPOINT,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=120) as response:
        result = json.load(response)

    vectors = [
        item["embedding"]
        for item in sorted(result["data"], key=lambda item: item["index"])
    ]
    if len(vectors) != 2 or any(
        len(vector) != EXPECTED_DIMENSIONS for vector in vectors
    ):
        raise RuntimeError(
            f"Unexpected Harrier vector shapes: {[len(vector) for vector in vectors]}"
        )
    norms = [math.sqrt(sum(value * value for value in vector)) for vector in vectors]
    if any(not math.isclose(norm, 1.0, rel_tol=1e-3, abs_tol=1e-3) for norm in norms):
        raise RuntimeError(f"Harrier vectors are not normalized: {norms}")
    print(f"harrier shape=(2, {EXPECTED_DIMENSIONS}) norms={norms}")


if __name__ == "__main__":
    main()
