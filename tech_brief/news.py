"""Fetch recent articles for a topic from Google News RSS.

Google News exposes a public RSS endpoint that needs no API key and no
signup, which makes it ideal for a lightweight internal tool:

    https://news.google.com/rss/search?q=<topic>&hl=en-IN&gl=IN&ceid=IN:en

Results are cached for the configured TTL (default 1 hour) keyed by topic.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from dataclasses import asdict, dataclass
from typing import List

import feedparser

from . import cache, config

RSS_TEMPLATE = (
    "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
)

_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Article:
    title: str
    link: str
    source: str
    published: str
    snippet: str

    def to_dict(self) -> dict:
        return asdict(self)


def _clean(text: str) -> str:
    """Strip HTML tags/entities and collapse whitespace."""
    if not text:
        return ""
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _build_url(topic: str) -> str:
    query = urllib.parse.quote_plus(topic.strip())
    return RSS_TEMPLATE.format(query=query)


def _parse_entries(parsed, limit: int) -> List[Article]:
    articles: List[Article] = []
    for entry in parsed.entries[:limit]:
        title = _clean(entry.get("title", ""))
        if not title:
            continue
        source = ""
        # feedparser exposes the <source> element when present.
        src = entry.get("source")
        if isinstance(src, dict):
            source = _clean(src.get("title", ""))
        if not source:
            source = _clean(entry.get("author", ""))

        articles.append(
            Article(
                title=title,
                link=entry.get("link", ""),
                source=source or "Unknown source",
                published=entry.get("published", ""),
                snippet=_clean(entry.get("summary", "")),
            )
        )
    return articles


def fetch_articles(topic: str, limit: int | None = None) -> tuple[List[Article], bool]:
    """Return recent articles for ``topic``.

    Returns ``(articles, from_cache)``. Network calls are skipped when a fresh
    cached result exists for the topic.
    """
    limit = config.MAX_ARTICLES if limit is None else limit
    cache_key = f"news::{topic.strip().lower()}::{limit}"

    def _compute() -> List[dict]:
        parsed = feedparser.parse(_build_url(topic))
        return [a.to_dict() for a in _parse_entries(parsed, limit)]

    raw, from_cache = cache.get_or_compute(cache_key, _compute)
    articles = [Article(**item) for item in raw]
    return articles, from_cache
