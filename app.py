"""Daily Tech Brief Generator — Streamlit UI.

Run locally:   streamlit run app.py
Deploy:        Streamlit Community Cloud (set GOOGLE_API_KEY in Secrets).
"""

from __future__ import annotations

import datetime as dt
import html
import re

import streamlit as st

from tech_brief import config
from tech_brief.export import to_markdown, to_pdf
from tech_brief.llm import LLMError
from tech_brief.pipeline import Brief, generate_brief

st.set_page_config(
    page_title="Daily Tech Brief Generator",
    page_icon="📰",
    layout="wide",
)

# --------------------------------------------------------------------------- #
# Styling
# --------------------------------------------------------------------------- #
CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@600;700;800&family=Inter:wght@400;500;600&display=swap');

.stApp {
  background:
    radial-gradient(1100px 520px at 88% -8%, rgba(232,161,58,0.16), transparent 60%),
    radial-gradient(900px 480px at -5% 8%, rgba(58,47,41,0.10), transparent 55%),
    linear-gradient(160deg, #f1e7d4 0%, #e9dcc4 55%, #e3d6bd 100%);
  background-attachment: fixed;
}
header[data-testid="stHeader"] { background: transparent; }
.block-container { max-width: 940px; padding-top: 1.6rem; padding-bottom: 3rem; }
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* Hero banner */
.hero {
  background: linear-gradient(120deg, #1f2533 0%, #2d3346 55%, #3a2f29 100%);
  border-radius: 22px;
  padding: 2.7rem 2.6rem;
  color: #fff;
  box-shadow: 0 20px 45px rgba(31,37,51,0.28);
  margin-bottom: 0.4rem;
}
.hero h1 {
  font-family: 'Poppins', sans-serif; font-weight: 800;
  font-size: 2.6rem; line-height: 1.08; margin: 0; letter-spacing: -0.6px;
}
.hero .accent { color: #e8a13a; }
.hero p {
  font-family: 'Inter', sans-serif; font-size: 1.04rem;
  color: #d7d2c8; margin: 0.8rem 0 0; max-width: 640px; line-height: 1.55;
}
.hero .pill {
  display: inline-block; margin-top: 1.2rem; padding: 6px 15px;
  background: rgba(232,161,58,0.14); color: #f0b860;
  border: 1px solid rgba(232,161,58,0.45); border-radius: 999px;
  font-size: 0.8rem; font-weight: 600; letter-spacing: 0.3px;
}

/* Section headings */
.section-title {
  font-family: 'Poppins', sans-serif; font-weight: 700; font-size: 1.4rem;
  color: #1f2533; margin: 2rem 0 0.6rem;
}

/* Metric cards */
.metric-row { display: flex; gap: 16px; margin-top: 0.4rem; }
.metric-card {
  flex: 1; background: #fff; border-radius: 14px; padding: 1.1rem 1.25rem;
  box-shadow: 0 6px 18px rgba(0,0,0,0.05); border: 1px solid #efe9e0;
}
.metric-card .label {
  font-size: 0.74rem; color: #8a8377; text-transform: uppercase;
  letter-spacing: 0.6px; font-weight: 600;
}
.metric-card .value {
  font-family: 'Poppins', sans-serif; font-weight: 700;
  font-size: 1.75rem; color: #1f2533; margin-top: 2px;
}

/* Executive summary */
.exec {
  background: #fff; border-left: 4px solid #e8a13a; border-radius: 12px;
  padding: 1.25rem 1.45rem; box-shadow: 0 6px 18px rgba(0,0,0,0.04);
  font-size: 1.03rem; line-height: 1.65; color: #33302b;
}

/* Article cards */
.article {
  background: #fff; border-radius: 14px; padding: 1.25rem 1.4rem;
  margin-bottom: 14px; box-shadow: 0 6px 18px rgba(0,0,0,0.05);
  border: 1px solid #efe9e0;
}
.article .a-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; }
.article .a-title { font-family: 'Poppins', sans-serif; font-weight: 600; font-size: 1.08rem; color: #1f2533; }
.article .a-meta { font-size: 0.82rem; color: #9a9286; margin: 4px 0 12px; }
.article ul { margin: 0 0 12px 1.15rem; padding: 0; }
.article li { margin-bottom: 6px; color: #3a3631; font-size: 0.97rem; line-height: 1.5; }
.article .a-link a { color: #c77f1a; text-decoration: none; font-weight: 600; font-size: 0.86rem; }
.article .a-link a:hover { text-decoration: underline; }

/* Heat badge */
.heat {
  display: inline-block; padding: 5px 12px; border-radius: 999px;
  font-size: 0.8rem; font-weight: 700; white-space: nowrap;
}
.heat-note { font-size: 0.88rem; color: #6d675d; margin-top: 6px; font-style: italic; }

/* Submit button */
div[data-testid="stFormSubmitButton"] button {
  background: linear-gradient(120deg, #e8a13a, #d8861f); color: #fff;
  border: none; font-weight: 700; padding: 0.6rem; font-size: 1.02rem;
  border-radius: 10px;
}
div[data-testid="stFormSubmitButton"] button:hover { filter: brightness(1.05); }
.stDownloadButton button { border-radius: 10px; font-weight: 600; border: 1px solid #e0d8cb; }
</style>
"""

HEAT_LABEL = {1: "Very Low", 2: "Low", 3: "Moderate", 4: "High", 5: "Very High"}
# (background, text) colours per heat level.
HEAT_COLORS = {
    1: ("#e6f4ea", "#1e7a3d"),
    2: ("#e6f4ea", "#1e7a3d"),
    3: ("#fdf3d7", "#9a6b00"),
    4: ("#fce6d6", "#b35316"),
    5: ("#fbe0e0", "#b3261e"),
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "brief"


def _heat_badge(score: int) -> str:
    bg, fg = HEAT_COLORS.get(score, ("#eee", "#555"))
    label = HEAT_LABEL.get(score, "?")
    return (
        f'<span class="heat" style="background:{bg};color:{fg};">'
        f"🔥 {score}/5 · {label}</span>"
    )


def _render_brief(brief: Brief) -> None:
    if brief.from_cache:
        st.info("⚡ Served from cache (generated within the last hour).")
    for note in brief.warnings:
        st.warning(note)

    # Headline metrics
    st.markdown(
        f"""
        <div class="metric-row">
          <div class="metric-card">
            <div class="label">Articles analysed</div>
            <div class="value">{len(brief.articles)}</div>
          </div>
          <div class="metric-card">
            <div class="label">Avg. Political Heat</div>
            <div class="value">{brief.average_heat:.1f} <span style="font-size:1rem;color:#9a9286;">/ 5</span></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Executive summary
    st.markdown('<div class="section-title">📋 Executive Summary</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="exec">{html.escape(brief.executive_summary)}</div>',
        unsafe_allow_html=True,
    )

    # Article breakdown
    if brief.articles:
        st.markdown('<div class="section-title">🗞️ Article Breakdown</div>', unsafe_allow_html=True)
    for i, art in enumerate(brief.articles, start=1):
        bullets = "".join(f"<li>{html.escape(b)}</li>" for b in art.summary_bullets)
        meta = html.escape(art.source)
        if art.published:
            meta += f" · {html.escape(art.published)}"
        link = ""
        if art.link:
            safe_link = html.escape(art.link, quote=True)
            link = f'<div class="a-link"><a href="{safe_link}" target="_blank">Read full article ↗</a></div>'
        st.markdown(
            f"""
            <div class="article">
              <div class="a-head">
                <div class="a-title">{i}. {html.escape(art.title)}</div>
                <div>{_heat_badge(art.heat_score)}</div>
              </div>
              <div class="a-meta">{meta}</div>
              <ul>{bullets}</ul>
              <div class="heat-note">Why this score: {html.escape(art.heat_justification)}</div>
              {link}
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Downloads
    st.markdown('<div class="section-title">⬇️ Download Brief</div>', unsafe_allow_html=True)
    base = f"tech-brief-{_slug(brief.topic)}"
    dcol1, dcol2 = st.columns(2)
    dcol1.download_button(
        "Markdown (.md)",
        data=to_markdown(brief),
        file_name=f"{base}.md",
        mime="text/markdown",
        use_container_width=True,
    )
    try:
        dcol2.download_button(
            "PDF (.pdf)",
            data=to_pdf(brief),
            file_name=f"{base}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
    except Exception as exc:  # PDF generation should never break the app
        dcol2.error(f"PDF unavailable: {exc}")


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

    # Hero banner
    st.markdown(
        """
        <div class="hero">
          <h1>Daily Tech <span class="accent">Brief</span> Generator</h1>
          <p>Turn any policy or technology topic into an executive-ready brief in
          seconds — recent news, AI-written summaries, and a political relevance
          score, ready to download.</p>
          <span class="pill">Powered by Google Gemini · Google News</span>
        </div>
        """,
        unsafe_allow_html=True,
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
        st.write(f"**Model:** `{config.GEMINI_MODEL}`")
        st.write(f"**Articles per topic:** {config.MAX_ARTICLES}")
        st.write(f"**Cache window:** {config.CACHE_TTL_SECONDS // 60} min")
        if not config.api_key_available():
            st.error("⚠️ GOOGLE_API_KEY not configured.")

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
                "GOOGLE_API_KEY is not configured. Add it to a local .env "
                "file or to the app's Secrets on Streamlit Community Cloud."
            )
            return

        generated_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        try:
            with st.spinner("Fetching news and analysing with Gemini…"):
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
