"""Gemini-powered analysis of fetched articles.

A single batched request analyses *all* articles at once and returns, via a
structured JSON schema (guaranteed-valid output):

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

from google import genai
from google.genai import types
from pydantic import BaseModel

from . import cache, config
from .news import Article


# --- Structured-output schema (forces well-formed JSON) ----------------------
class ArticleAnalysis(BaseModel):
    index: int
    summary_bullets: List[str]
    heat_score: int
    heat_justification: str


class BriefAnalysis(BaseModel):
    executive_summary: str
    articles: List[ArticleAnalysis]


SYSTEM_PROMPT = (
    "You are a senior policy and technology analyst preparing an executive "
    "brief for busy decision-makers. You write in clear, neutral, factual "
    "language and avoid speculation. For each article produce exactly two "
    "concise summary bullets and a Political Heat Score from 1 to 5. The "
    "Political Heat Score measures how politically sensitive or contentious a "
    "development is (1 = routine/apolitical, 5 = highly charged, partisan, or "
    "likely to provoke strong political reaction), not whether the news is "
    "good or bad. Give a one-sentence justification for each score. Finally "
    "write a 3-4 sentence executive summary covering the whole topic. Use the "
    "same 'index' value that each article was given in the input."
)


class LLMError(RuntimeError):
    """Raised when the analysis cannot be produced."""


def _build_user_prompt(topic: str, articles: List[Article]) -> str:
    lines = [
        f'Topic: "{topic}"',
        "",
        f"Analyse the following {len(articles)} recent news articles.",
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


def _call_gemini(topic: str, articles: List[Article]) -> dict:
    if not config.api_key_available():
        raise LLMError(
            "GOOGLE_API_KEY is not set. Add it to your .env locally or to the "
            "app's Secrets when deployed."
        )

    client = genai.Client(api_key=config.GOOGLE_API_KEY)
    try:
        response = client.models.generate_content(
            model=config.GEMINI_MODEL,
            contents=_build_user_prompt(topic, articles),
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=BriefAnalysis,
                temperature=0.3,
            ),
        )
    except Exception as exc:  # network / auth / quota / parsing
        raise LLMError(f"Gemini API error: {exc}") from exc

    # Prefer the SDK-parsed object; fall back to manual JSON parsing.
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, BriefAnalysis):
        return parsed.model_dump()

    text = getattr(response, "text", None)
    if not text:
        raise LLMError("Model returned an empty response.")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Could not parse model response as JSON: {exc}") from exc


def analyze(topic: str, articles: List[Article]) -> tuple[dict, bool]:
    """Return ``(analysis, from_cache)`` for the given topic and articles.

    ``analysis`` is a dict with ``executive_summary`` (str) and ``articles``
    (list of per-article dicts keyed by ``index``).
    """
    if not articles:
        raise LLMError("No articles to analyse.")

    # Cache key reflects the topic, model, and the exact article set so a new
    # set of headlines invalidates stale analysis.
    fingerprint = "|".join(a.title for a in articles)
    cache_key = f"analysis::{config.GEMINI_MODEL}::{topic.strip().lower()}::{fingerprint}"

    analysis, from_cache = cache.get_or_compute(
        cache_key, lambda: _call_gemini(topic, articles)
    )
    return analysis, from_cache
