"""Claude-powered analysis of fetched articles.

A single batched request analyses *all* articles at once and returns, via a
forced tool call (guaranteed-valid JSON):

  * 2 bullet summary points per article
  * a Political Heat Score (1-5) per article, with a one-sentence justification
  * a 3-4 sentence executive summary of the whole topic

Doing this in one call (rather than one call per article) is cheaper, faster,
and keeps the executive summary consistent with the per-article analysis.
The whole analysis is cached by topic for the configured TTL.
"""

from __future__ import annotations

import json
from typing import List

import anthropic

from . import cache, config
from .news import Article

# Tool schema that forces Claude to return well-structured analysis.
ANALYSIS_TOOL = {
    "name": "record_brief",
    "description": "Record the structured analysis of the news articles.",
    "input_schema": {
        "type": "object",
        "properties": {
            "executive_summary": {
                "type": "string",
                "description": (
                    "A neutral, executive-ready summary of the overall situation "
                    "across all articles, 3 to 4 sentences."
                ),
            },
            "articles": {
                "type": "array",
                "description": "Per-article analysis, in the same order as the input.",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {
                            "type": "integer",
                            "description": "The article number provided in the input.",
                        },
                        "summary_bullets": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 2,
                            "maxItems": 2,
                            "description": "Exactly two concise bullet points.",
                        },
                        "heat_score": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 5,
                            "description": (
                                "Political Heat Score: 1 = politically neutral / "
                                "routine, 5 = highly politically charged or contentious."
                            ),
                        },
                        "heat_justification": {
                            "type": "string",
                            "description": "One sentence justifying the heat score.",
                        },
                    },
                    "required": [
                        "index",
                        "summary_bullets",
                        "heat_score",
                        "heat_justification",
                    ],
                },
            },
        },
        "required": ["executive_summary", "articles"],
    },
}

SYSTEM_PROMPT = (
    "You are a senior policy and technology analyst preparing an executive "
    "brief for busy decision-makers. You write in clear, neutral, factual "
    "language and avoid speculation. The Political Heat Score measures how "
    "politically sensitive or contentious a development is (1 = routine/"
    "apolitical, 5 = highly charged, partisan, or likely to provoke strong "
    "political reaction), not whether the news is good or bad. Always call "
    "the record_brief tool with your analysis."
)


class LLMError(RuntimeError):
    """Raised when the analysis cannot be produced."""


def _build_user_prompt(topic: str, articles: List[Article]) -> str:
    lines = [
        f'Topic: "{topic}"',
        "",
        f"Analyse the following {len(articles)} recent news articles. For each "
        "article write exactly two summary bullets, assign a Political Heat "
        "Score (1-5) with a one-sentence justification, and then write a 3-4 "
        "sentence executive summary covering the whole topic.",
        "",
    ]
    for i, art in enumerate(articles):
        lines.append(f"--- Article {i} ---")
        lines.append(f"Title: {art.title}")
        lines.append(f"Source: {art.source}")
        if art.snippet:
            lines.append(f"Snippet: {art.snippet}")
        lines.append("")
    return "\n".join(lines)


def _call_claude(topic: str, articles: List[Article]) -> dict:
    if not config.api_key_available():
        raise LLMError(
            "ANTHROPIC_API_KEY is not set. Add it to your .env locally or to "
            "the app's Secrets when deployed."
        )

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    try:
        response = client.messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            tools=[ANALYSIS_TOOL],
            tool_choice={"type": "tool", "name": "record_brief"},
            messages=[
                {"role": "user", "content": _build_user_prompt(topic, articles)}
            ],
        )
    except anthropic.APIError as exc:  # network / auth / rate limit
        raise LLMError(f"Anthropic API error: {exc}") from exc

    for block in response.content:
        if block.type == "tool_use" and block.name == "record_brief":
            return block.input
    raise LLMError("Model did not return a structured analysis.")


def analyze(topic: str, articles: List[Article]) -> tuple[dict, bool]:
    """Return ``(analysis, from_cache)`` for the given topic and articles.

    ``analysis`` is the validated tool input: ``executive_summary`` (str) and
    ``articles`` (list of per-article dicts keyed by ``index``).
    """
    if not articles:
        raise LLMError("No articles to analyse.")

    # Cache key reflects the topic, model, and the exact article set so a new
    # set of headlines invalidates stale analysis.
    fingerprint = "|".join(a.title for a in articles)
    cache_key = f"analysis::{config.ANTHROPIC_MODEL}::{topic.strip().lower()}::{fingerprint}"

    analysis, from_cache = cache.get_or_compute(
        cache_key, lambda: _call_claude(topic, articles)
    )
    return analysis, from_cache
