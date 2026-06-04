"""Daily Tech Brief Generator — core package.

Pipeline: fetch news (Google News RSS) -> analyze with Claude
(per-article 2-bullet summaries + Political Heat Score + executive summary)
-> assemble a downloadable Brief (Markdown / PDF).
"""

__version__ = "1.0.0"
