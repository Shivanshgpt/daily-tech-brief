"""Daily Tech Brief Generator — Streamlit UI.

Run locally:   streamlit run app.py
Deploy:        Streamlit Community Cloud (set ANTHROPIC_API_KEY in Secrets).
"""

from __future__ import annotations

import datetime as dt
import re

import streamlit as st

from tech_brief import config
from tech_brief.export import to_markdown, to_pdf
from tech_brief.llm import LLMError
from tech_brief.pipeline import Brief, generate_brief

st.set_page_config(
    page_title="Daily Tech Brief Generator",
    page_icon="📰",
    layout="centered",
)

HEAT_EMOJI = {1: "🟢", 2: "🟢", 3: "🟡", 4: "🟠", 5: "🔴"}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "brief"


def _render_brief(brief: Brief) -> None:
    if brief.from_cache:
        st.info("⚡ Served from cache (generated within the last hour).")

    for note in brief.warnings:
        st.warning(note)

    # Headline metrics
    col1, col2 = st.columns(2)
    col1.metric("Articles analysed", len(brief.articles))
    col2.metric("Avg. Political Heat", f"{brief.average_heat:.1f} / 5")

    st.subheader("Executive Summary")
    st.write(brief.executive_summary)

    if brief.articles:
        st.subheader("Article Breakdown")
    for i, art in enumerate(brief.articles, start=1):
        emoji = HEAT_EMOJI.get(art.heat_score, "⚪")
        with st.expander(f"{emoji} {i}. {art.title}  ·  Heat {art.heat_score}/5"):
            caption = f"Source: {art.source}"
            if art.published:
                caption += f" · {art.published}"
            st.caption(caption)
            for bullet in art.summary_bullets:
                st.markdown(f"- {bullet}")
            st.markdown(
                f"**Political Heat Score: {art.heat_score}/5** — "
                f"{art.heat_justification}"
            )
            if art.link:
                st.markdown(f"[Read full article ↗]({art.link})")

    # Downloads
    st.divider()
    st.subheader("Download")
    base = f"tech-brief-{_slug(brief.topic)}"
    md = to_markdown(brief)
    dcol1, dcol2 = st.columns(2)
    dcol1.download_button(
        "⬇️ Markdown (.md)",
        data=md,
        file_name=f"{base}.md",
        mime="text/markdown",
        use_container_width=True,
    )
    try:
        pdf_bytes = to_pdf(brief)
        dcol2.download_button(
            "⬇️ PDF (.pdf)",
            data=pdf_bytes,
            file_name=f"{base}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
    except Exception as exc:  # PDF generation should never break the app
        dcol2.error(f"PDF unavailable: {exc}")


def main() -> None:
    st.title("📰 Daily Tech Brief Generator")
    st.caption(
        "Generate an executive-ready brief on any policy or technology topic. "
        "Fetches recent news, summarises it with Claude, and scores political "
        "relevance."
    )

    with st.sidebar:
        st.header("About")
        st.write(
            "Enter a topic such as **semiconductor subsidies** or "
            "**Digital India Act**, then click *Generate Brief*."
        )
        st.write(
            "**Political Heat Score (1–5)** rates how politically sensitive or "
            "contentious each development is."
        )
        st.divider()
        st.write(f"**Model:** `{config.ANTHROPIC_MODEL}`")
        st.write(f"**Articles per topic:** {config.MAX_ARTICLES}")
        st.write(f"**Cache window:** {config.CACHE_TTL_SECONDS // 60} min")
        if not config.api_key_available():
            st.error("⚠️ ANTHROPIC_API_KEY not configured.")

    with st.form("brief_form"):
        topic = st.text_input(
            "Topic",
            placeholder="e.g. semiconductor subsidies",
            help="A policy or technology topic to brief on.",
        )
        submitted = st.form_submit_button(
            "🚀 Generate Brief", use_container_width=True
        )

    if submitted:
        if not topic.strip():
            st.warning("Please enter a topic first.")
            return
        if not config.api_key_available():
            st.error(
                "ANTHROPIC_API_KEY is not configured. Add it to a local .env "
                "file or to the app's Secrets on Streamlit Community Cloud."
            )
            return

        generated_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        try:
            with st.spinner("Fetching news and analysing with Claude…"):
                brief = generate_brief(topic, generated_at)
        except LLMError as exc:
            st.error(f"Analysis failed: {exc}")
            return
        except Exception as exc:  # noqa: BLE001 - surface anything unexpected
            st.error(f"Something went wrong: {exc}")
            return

        st.session_state["brief"] = brief

    # Persist the last brief across reruns (e.g. when clicking download).
    if "brief" in st.session_state:
        _render_brief(st.session_state["brief"])


if __name__ == "__main__":
    main()
