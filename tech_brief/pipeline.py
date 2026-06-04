"""Orchestrates the end-to-end brief generation.

fetch articles (news.py) -> analyse (llm.py) -> assemble a Brief object that
the UI renders and the exporters serialise.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from . import config
from .llm import analyze
from .news import Article, fetch_articles


@dataclass
class AnalyzedArticle:
    title: str
    link: str
    source: str
    published: str
    summary_bullets: List[str]
    heat_score: int
    heat_justification: str


@dataclass
class Brief:
    topic: str
    generated_at: str  # human-readable timestamp, supplied by caller
    executive_summary: str
    articles: List[AnalyzedArticle]
    from_cache: bool = False
    warnings: List[str] = field(default_factory=list)

    @property
    def average_heat(self) -> float:
        if not self.articles:
            return 0.0
        return sum(a.heat_score for a in self.articles) / len(self.articles)


def _merge(articles: List[Article], analysis: dict) -> List[AnalyzedArticle]:
    """Combine raw articles with their per-article analysis, by index."""
    by_index = {item.get("index"): item for item in analysis.get("articles", [])}
    merged: List[AnalyzedArticle] = []
    for i, art in enumerate(articles):
        a = by_index.get(i, {})
        score = a.get("heat_score", 1)
        try:
            score = max(1, min(5, int(score)))
        except (TypeError, ValueError):
            score = 1
        merged.append(
            AnalyzedArticle(
                title=art.title,
                link=art.link,
                source=art.source,
                published=art.published,
                summary_bullets=list(a.get("summary_bullets", []))[:2]
                or ["(No summary available.)"],
                heat_score=score,
                heat_justification=a.get("heat_justification", "")
                or "No justification provided.",
            )
        )
    return merged


def generate_brief(topic: str, generated_at: str) -> Brief:
    """Run the full pipeline for ``topic`` and return a populated Brief.

    ``generated_at`` is passed in by the caller (the UI) so this module stays
    free of wall-clock side effects and remains easy to test.
    """
    topic = topic.strip()
    if not topic:
        raise ValueError("Topic must not be empty.")

    warnings: List[str] = []

    articles, news_cached = fetch_articles(topic, limit=config.MAX_ARTICLES)
    if not articles:
        return Brief(
            topic=topic,
            generated_at=generated_at,
            executive_summary=(
                "No recent news articles were found for this topic. Try a "
                "broader or differently worded query."
            ),
            articles=[],
            from_cache=news_cached,
            warnings=["No articles returned from Google News RSS."],
        )

    analysis, llm_cached = analyze(topic, articles)
    merged = _merge(articles, analysis)

    return Brief(
        topic=topic,
        generated_at=generated_at,
        executive_summary=analysis.get("executive_summary", "").strip()
        or "No executive summary was produced.",
        articles=merged,
        from_cache=news_cached and llm_cached,
        warnings=warnings,
    )
