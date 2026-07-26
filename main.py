from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from tiktok_extractor import (
    COMMENT_COLUMNS,
    extract_from_mhtml_bytes,
    scrape_live_tiktok,
)


st.set_page_config(
    page_title="STATCAL ONLINE - TikTok Comment Scraper & MHTML Extractor",
    page_icon="🎵",
    layout="wide",
)

APP_NAME = "STATCAL ONLINE"
APP_TITLE = "TikTok Comment Scraper & MHTML Extractor"
APP_UPDATED = "Last updated on July 26, 2026"
WEBSITE_URL = "https://statcal.com/"
LOGO_PATH = Path("logo_statcal.png")
BRAND_COLOR = "1F4E79"

st.markdown(
    """
    <style>
        .block-container {padding-top: 1.2rem; padding-bottom: 2.5rem;}
        .statcal-card {
            border: 1px solid #D9E2F3;
            border-radius: 12px;
            padding: 1rem 1.1rem;
            background: #F8FBFF;
            margin-bottom: 0.8rem;
        }
        .small-note {font-size: 0.88rem; color: #4D5B6A;}
    </style>
    """,
    unsafe_allow_html=True,
)


def safe_streamlit_image(path: Path, width: int = 220) -> None:
    try:
        if path.exists():
            st.image(str(path), width=width)
        else:
            st.markdown("### STATCAL")
    except Exception:
        st.markdown("### STATCAL")


def make_display_safe_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            try:
                if getattr(out[col].dt, "tz", None) is not None:
                    out[col] = out[col].dt.tz_localize(None)
            except Exception:
                pass
            out[col] = pd.to_datetime(out[col], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
        elif out[col].dtype == "object":
            out[col] = out[col].fillna("").astype(str)
    return out


def make_excel_safe_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    illegal_chars = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")

    for col in out.columns:
        series = out[col]
        if pd.api.types.is_datetime64_any_dtype(series):
            try:
                if getattr(series.dt, "tz", None) is not None:
                    out[col] = series.dt.tz_localize(None)
                else:
                    out[col] = series
            except Exception:
                out[col] = pd.to_datetime(series, errors="coerce")
        elif series.dtype == "object":
            def clean_value(value: Any) -> Any:
                if isinstance(value, pd.Timestamp):
                    if value.tzinfo is not None:
                        value = value.tz_localize(None)
                    return value.to_pydatetime()
                if isinstance(value, datetime):
                    if value.tzinfo is not None:
                        value = value.replace(tzinfo=None)
                    return value
                if isinstance(value, str):
                    return illegal_chars.sub("", value)
                return value
            out[col] = series.map(clean_value)
    return out


def metadata_to_dataframe(*sources: Dict[str, Any]) -> pd.DataFrame:
    rows = []
    for source in sources:
        for key, value in source.items():
            if isinstance(value, pd.Timestamp):
                if value.tzinfo is not None:
                    value = value.tz_localize(None)
                value = value.strftime("%Y-%m-%d %H:%M:%S")
            elif isinstance(value, datetime):
                if value.tzinfo is not None:
                    value = value.replace(tzinfo=None)
                value = value.strftime("%Y-%m-%d %H:%M:%S")
            rows.append({"Item": key, "Value": value})
    return pd.DataFrame(rows)


@st.cache_data(show_spinner=False, max_entries=20)
def cached_extract_mhtml(
    raw_bytes: bytes,
    filename: str,
    derive_dates: bool,
    deduplicate: bool,
):
    return extract_from_mhtml_bytes(
        raw_bytes=raw_bytes,
        source_filename=filename,
        derive_dates=derive_dates,
        deduplicate=deduplicate,
    )


@st.cache_data(show_spinner=False, ttl=900, max_entries=5)
def cached_live_scrape(
    url: str,
    target_comments: int,
    max_scrolls: int,
    wait_seconds: float,
    headless: bool,
    click_replies: bool,
    derive_dates: bool,
    deduplicate: bool,
):
    return scrape_live_tiktok(
        url=url,
        target_comments=target_comments,
        max_scrolls=max_scrolls,
        wait_seconds=wait_seconds,
        headless=headless,
        click_replies=click_replies,
        derive_dates=derive_dates,
        deduplicate=deduplicate,
    )


@st.cache_data(show_spinner=False, max_entries=30)
def build_summaries(df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    if df.empty:
        empty = pd.DataFrame(columns=["Category", "Frequency", "Percentage (%)"])
        return {
            "comment_type": empty,
            "like_group": empty,
            "top_authors": empty,
            "year": empty,
            "top_liked": empty,
            "length_summary": empty,
        }

    total = len(df)
    type_table = (
        df["comment_type"].fillna("Unknown").value_counts().rename_axis("Comment Type").reset_index(name="Frequency")
    )
    type_table["Percentage (%)"] = (type_table["Frequency"] / total * 100).round(2)

    likes = pd.to_numeric(df["like_count"], errors="coerce").fillna(0)
    like_group = pd.cut(
        likes,
        bins=[-1, 0, 5, 20, 100, float("inf")],
        labels=["0", "1-5", "6-20", "21-100", ">100"],
    )
    like_table = like_group.value_counts(sort=False).rename_axis("Like Group").reset_index(name="Frequency")
    like_table["Percentage (%)"] = (like_table["Frequency"] / total * 100).round(2)

    author_table = (
        df["author_name"].replace("", pd.NA).dropna().value_counts().head(20).rename_axis("Author").reset_index(name="Comments")
    )

    years = pd.to_numeric(df["published_year"], errors="coerce").dropna().astype(int)
    year_table = years.value_counts().sort_index().rename_axis("Year").reset_index(name="Frequency")
    if not year_table.empty:
        year_table["Percentage (%)"] = (year_table["Frequency"] / total * 100).round(2)

    top_liked = df.copy()
    top_liked["like_count"] = pd.to_numeric(top_liked["like_count"], errors="coerce").fillna(0).astype(int)
    top_liked = top_liked.sort_values(["like_count", "row_number"], ascending=[False, True]).head(50)
    top_liked = top_liked[["row_number", "author_name", "published_time_text", "comment_text", "like_count"]]

    length_summary = pd.DataFrame(
        {
            "Statistic": ["Count", "Mean", "Median", "Minimum", "Maximum", "Standard Deviation"],
            "Word Count": [
                len(df),
                df["word_count"].mean(),
                df["word_count"].median(),
                df["word_count"].min(),
                df["word_count"].max(),
                df["word_count"].std(),
            ],
            "Character Count": [
                len(df),
                df["character_count"].mean(),
                df["character_count"].median(),
                df["character_count"].min(),
                df["character_count"].max(),
                df["character_count"].std(),
            ],
        }
    ).round(2)

    return {
        "comment_type": type_table,
        "like_group": like_table,
        "top_authors": author_table,
        "year": year_table,
        "top_liked": top_liked,
        "length_summary": length_summary,
    }


def create_bar_chart(table: pd.DataFrame, category: str, value: str, title: str, xlabel: str) -> plt.Figure:
    fig, ax = plt.subplots(figsize=(10, 5.5))
    if not table.empty:
        labels = table[category].astype(str).tolist()
        values = pd.to_numeric(table[value], errors="coerce").fillna(0).tolist()
        bars = ax.bar(labels, values)
        for bar, number in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), f"{int(number):,}", ha="center", va="bottom", fontsize=9)
    ax.set_title(title, fontsize=14, fontweight="bold", pad=14)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(value)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    return fig


def style_workbook(workbook) -> None:
    header_fill = PatternFill(start_color=BRAND_COLOR, end_color=BRAND_COLOR, fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    thin_border = Border(
        left=Side(style="thin", color="D9E2F3"),
        right=Side(style="thin", color="D9E2F3"),
        top=Side(style="thin", color="D9E2F3"),
        bottom=Side(style="thin", color="D9E2F3"),
    )

    for ws in workbook.worksheets:
        ws.freeze_panes = "A2"
        if ws.max_row >= 1 and ws.max_column >= 1:
            ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = thin_border
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.border = thin_border
        for idx in range(1, ws.max_column + 1):
            letter = get_column_letter(idx)
            header = str(ws.cell(1, idx).value or "").lower()
            max_length = 0
            for cell in ws[letter]:
                if cell.value is not None:
                    max_length = max(max_length, len(str(cell.value)))
            width = min(max(max_length + 2, 12), 50)
            if "comment_text" in header or "description" in header:
                width = 60
            elif "url" in header:
                width = 45
            ws.column_dimensions[letter].width = width


def create_excel_bytes(
    df: pd.DataFrame,
    metadata: Dict[str, Any],
    settings: Dict[str, Any],
    diagnostics: Dict[str, Any],
    summaries: Dict[str, pd.DataFrame],
) -> bytes:
    output = BytesIO()
    metadata_df = metadata_to_dataframe(metadata, settings, diagnostics)
    export_df = make_excel_safe_dataframe(df)

    data_dictionary = pd.DataFrame(
        [
            ["comment_id", "Stored TikTok identifier or a stable generated identifier when the page does not expose one."],
            ["comment_id_is_generated", "True when the application generated a stable identifier because TikTok did not store one in the HTML."],
            ["parent_comment_id", "Associated top-level comment identifier for a reply when inferable."],
            ["comment_level", "TikTok comment nesting level detected from the page markup."],
            ["comment_type", "Top-level comment or reply."],
            ["author_name", "Displayed TikTok commenter name."],
            ["author_username", "TikTok username parsed from the profile URL when available."],
            ["published_time_text", "Relative or absolute time shown by TikTok."],
            ["published_at", "Parsed or approximate calendar datetime."],
            ["date_is_derived", "True when the date was estimated from relative time and capture time."],
            ["comment_text", "Comment text stored in the page or MHTML archive."],
            ["like_count", "Normalized displayed number of likes."],
            ["source_mode", "Uploaded MHTML or live TikTok URL."],
        ],
        columns=["Column", "Description"],
    )

    with pd.ExcelWriter(output, engine="openpyxl", datetime_format="yyyy-mm-dd hh:mm:ss") as writer:
        make_excel_safe_dataframe(metadata_df).to_excel(writer, sheet_name="Metadata", index=False)
        export_df.to_excel(writer, sheet_name="Comment Data", index=False)
        make_excel_safe_dataframe(summaries["comment_type"]).to_excel(writer, sheet_name="Comment Type", index=False)
        make_excel_safe_dataframe(summaries["like_group"]).to_excel(writer, sheet_name="Like Groups", index=False)
        make_excel_safe_dataframe(summaries["top_authors"]).to_excel(writer, sheet_name="Top Authors", index=False)
        make_excel_safe_dataframe(summaries["year"]).to_excel(writer, sheet_name="Year Distribution", index=False)
        make_excel_safe_dataframe(summaries["top_liked"]).to_excel(writer, sheet_name="Top Liked Comments", index=False)
        make_excel_safe_dataframe(summaries["length_summary"]).to_excel(writer, sheet_name="Comment Length", index=False)
        data_dictionary.to_excel(writer, sheet_name="Data Dictionary", index=False)
        style_workbook(writer.book)
    output.seek(0)
    return output.getvalue()


for key, default in {
    "comments_df": pd.DataFrame(columns=COMMENT_COLUMNS),
    "tiktok_metadata": {},
    "extraction_settings": {},
    "diagnostics": {},
}.items():
    if key not in st.session_state:
        st.session_state[key] = default


header_left, header_right = st.columns([1, 4])
with header_left:
    safe_streamlit_image(LOGO_PATH)
with header_right:
    st.title(APP_NAME)
    st.subheader(APP_TITLE)
    st.caption(
        "Extract TikTok comments from a live TikTok URL or a locally saved MHTML archive, inspect engagement summaries, and export the resulting dataset to Excel or CSV."
    )

st.markdown(f"**Website:** [{WEBSITE_URL}]({WEBSITE_URL})  \n**{APP_UPDATED}**\n\n---")

acquisition_tab, preview_tab, summary_tab, download_tab, guide_tab = st.tabs(
    [
        "1. Data Acquisition",
        "2. Dataset Preview",
        "3. Summary and Charts",
        "4. Download",
        "5. User and Desktop Guide",
    ]
)


with acquisition_tab:
    st.subheader("TikTok Comment Data Acquisition")
    mode = st.radio(
        "Select the acquisition method",
        ["Upload TikTok MHTML (recommended)", "Live TikTok URL (best effort)"],
        horizontal=True,
    )

    if mode.startswith("Upload"):
        st.markdown(
            """
            <div class="statcal-card">
            Upload a TikTok page saved as <b>Webpage, Single File (.mhtml)</b>. The application extracts only the comment cards that were loaded and stored before the page was saved.
            </div>
            """,
            unsafe_allow_html=True,
        )
        uploaded_file = st.file_uploader("Choose a TikTok .mhtml or .mht file", type=["mhtml", "mht"])
        c1, c2 = st.columns(2)
        with c1:
            derive_dates = st.checkbox("Derive approximate calendar dates", value=True, key="mhtml_dates")
        with c2:
            deduplicate = st.checkbox("Remove duplicate comment records", value=True, key="mhtml_dedup")

        b1, b2 = st.columns([2, 1])
        with b1:
            extract_clicked = st.button("Extract TikTok Comments from MHTML", type="primary", use_container_width=True)
        with b2:
            clear_clicked = st.button("Clear Current Data", use_container_width=True, key="clear_mhtml")

        if extract_clicked:
            if uploaded_file is None:
                st.error("Upload a TikTok MHTML file first.")
            else:
                try:
                    with st.spinner("Reading the MHTML archive and extracting TikTok comments..."):
                        df, metadata, diagnostics = cached_extract_mhtml(
                            uploaded_file.getvalue(), uploaded_file.name, derive_dates, deduplicate
                        )
                    st.session_state.comments_df = df
                    st.session_state.tiktok_metadata = metadata
                    st.session_state.diagnostics = diagnostics
                    st.session_state.extraction_settings = {
                        "Acquisition Method": "Uploaded TikTok MHTML",
                        "Source Filename": uploaded_file.name,
                        "Derive Approximate Dates": derive_dates,
                        "Remove Duplicates": deduplicate,
                        "Processed At": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                    if df.empty:
                        st.warning("No TikTok comment cards were detected in the uploaded archive.")
                    else:
                        st.success(f"Extraction completed. {len(df):,} comment records were retained.")
                except Exception as exc:
                    st.error(f"MHTML extraction failed: {exc}")

    else:
        st.markdown(
            """
            <div class="statcal-card">
            Live extraction uses an automated Chromium browser. TikTok may show a login request, CAPTCHA, consent dialog, or region-specific restriction. MHTML mode is generally more reproducible for research archives.
            </div>
            """,
            unsafe_allow_html=True,
        )
        live_url = st.text_input(
            "TikTok video URL",
            placeholder="https://www.tiktok.com/@username/video/1234567890123456789",
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            target_comments = st.number_input("Target comments", min_value=1, max_value=10_000, value=100, step=25)
        with c2:
            max_scrolls = st.number_input("Maximum scroll cycles", min_value=1, max_value=500, value=30, step=5)
        with c3:
            wait_seconds = st.number_input("Wait per scroll (seconds)", min_value=0.5, max_value=10.0, value=1.5, step=0.5)
        c4, c5, c6, c7 = st.columns(4)
        with c4:
            headless = st.checkbox("Run browser in headless mode", value=True)
        with c5:
            click_replies = st.checkbox("Attempt to open replies", value=True)
        with c6:
            derive_dates = st.checkbox("Derive approximate dates", value=True, key="live_dates")
        with c7:
            deduplicate = st.checkbox("Remove duplicates", value=True, key="live_dedup")

        b1, b2 = st.columns([2, 1])
        with b1:
            live_clicked = st.button("Start Live TikTok Extraction", type="primary", use_container_width=True)
        with b2:
            clear_clicked = st.button("Clear Current Data", use_container_width=True, key="clear_live")

        if live_clicked:
            try:
                with st.spinner("Opening TikTok in Chromium and loading comment cards..."):
                    df, metadata, diagnostics = cached_live_scrape(
                        live_url,
                        int(target_comments),
                        int(max_scrolls),
                        float(wait_seconds),
                        bool(headless),
                        bool(click_replies),
                        bool(derive_dates),
                        bool(deduplicate),
                    )
                st.session_state.comments_df = df
                st.session_state.tiktok_metadata = metadata
                st.session_state.diagnostics = diagnostics
                st.session_state.extraction_settings = {
                    "Acquisition Method": "Live TikTok URL",
                    "Input URL": live_url,
                    "Target Comments": int(target_comments),
                    "Maximum Scroll Cycles": int(max_scrolls),
                    "Wait Per Scroll": float(wait_seconds),
                    "Headless Browser": bool(headless),
                    "Attempt Reply Expansion": bool(click_replies),
                    "Derive Approximate Dates": bool(derive_dates),
                    "Remove Duplicates": bool(deduplicate),
                    "Processed At": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                if df.empty:
                    st.warning("No comments were detected. Try visible-browser mode, log in if required, or use MHTML mode.")
                else:
                    st.success(f"Live extraction completed. {len(df):,} comment records were retained.")
            except Exception as exc:
                st.error(f"Live extraction failed: {exc}")

    if clear_clicked:
        st.session_state.comments_df = pd.DataFrame(columns=COMMENT_COLUMNS)
        st.session_state.tiktok_metadata = {}
        st.session_state.extraction_settings = {}
        st.session_state.diagnostics = {}
        st.success("The current session data have been cleared.")

    if st.session_state.tiktok_metadata:
        st.markdown("---")
        st.subheader("Detected TikTok Information")
        meta = st.session_state.tiktok_metadata
        st.markdown(f"### {meta.get('Profile Display Name') or meta.get('Profile Username') or 'TikTok Page'}")
        st.write(f"**Profile username:** {meta.get('Profile Username', '')}")
        st.write(f"**Video description:** {meta.get('Video Description', '')}")
        st.write(f"**Video URL:** {meta.get('Video URL', '')}")
        metrics = st.columns(5)
        metrics[0].metric("Extracted Comments", f"{len(st.session_state.comments_df):,}")
        metrics[1].metric("Video Likes", meta.get("Video Likes Display") or "-")
        metrics[2].metric("Displayed Comments", meta.get("Video Comments Display") or "-")
        metrics[3].metric("Favorites", meta.get("Video Favorites Display") or "-")
        metrics[4].metric("Followers", meta.get("Followers Display") or "-")


with preview_tab:
    st.subheader("TikTok Comment Dataset")
    df = st.session_state.comments_df
    if df.empty:
        st.info("No data are currently available. Run an extraction in the first tab.")
    else:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Comment Records", f"{len(df):,}")
        m2.metric("Top-level Comments", f"{int((df['comment_type'] == 'Top-level comment').sum()):,}")
        m3.metric("Replies", f"{int((df['comment_type'] == 'Reply').sum()):,}")
        m4.metric("Total Displayed Likes", f"{int(pd.to_numeric(df['like_count'], errors='coerce').fillna(0).sum()):,}")

        with st.expander("Dataset filters", expanded=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                keyword = st.text_input("Search author or comment text")
            with c2:
                type_options = sorted(df["comment_type"].dropna().unique().tolist())
                selected_types = st.multiselect("Comment type", type_options, default=type_options)
            with c3:
                minimum_likes = st.number_input("Minimum likes", min_value=0, value=0, step=1)

        filtered = df.copy()
        if keyword.strip():
            mask = (
                filtered["author_name"].fillna("").str.contains(keyword, case=False, regex=False)
                | filtered["comment_text"].fillna("").str.contains(keyword, case=False, regex=False)
            )
            filtered = filtered[mask]
        if selected_types:
            filtered = filtered[filtered["comment_type"].isin(selected_types)]
        filtered = filtered[pd.to_numeric(filtered["like_count"], errors="coerce").fillna(0) >= minimum_likes]

        st.caption(f"Displaying {len(filtered):,} of {len(df):,} records.")
        st.dataframe(make_display_safe_dataframe(filtered), use_container_width=True, height=620)

        with st.expander("Column diagnostics"):
            info = pd.DataFrame(
                {
                    "Column": df.columns,
                    "Data Type": [str(df[col].dtype) for col in df.columns],
                    "Missing Values": [int(df[col].isna().sum()) for col in df.columns],
                }
            )
            st.dataframe(info, use_container_width=True)


with summary_tab:
    st.subheader("Comment Summary and Engagement Charts")
    df = st.session_state.comments_df
    if df.empty:
        st.info("No data are currently available.")
    else:
        summaries = build_summaries(df)
        t1, t2, t3, t4, t5 = st.tabs(
            ["Comment Type", "Like Groups", "Top Authors", "Year Distribution", "Top Liked Comments"]
        )
        with t1:
            left, right = st.columns([1, 1.5])
            with left:
                st.dataframe(summaries["comment_type"], use_container_width=True)
            with right:
                fig = create_bar_chart(summaries["comment_type"], "Comment Type", "Frequency", "TikTok Comment Type Distribution", "Comment Type")
                st.pyplot(fig)
                plt.close(fig)
        with t2:
            left, right = st.columns([1, 1.5])
            with left:
                st.dataframe(summaries["like_group"], use_container_width=True)
            with right:
                fig = create_bar_chart(summaries["like_group"], "Like Group", "Frequency", "Distribution of Displayed Comment Likes", "Like Group")
                st.pyplot(fig)
                plt.close(fig)
        with t3:
            st.dataframe(summaries["top_authors"], use_container_width=True)
        with t4:
            if summaries["year"].empty:
                st.info("No calendar years could be derived from the stored comment dates.")
            else:
                left, right = st.columns([1, 1.5])
                with left:
                    st.dataframe(summaries["year"], use_container_width=True)
                with right:
                    fig = create_bar_chart(summaries["year"], "Year", "Frequency", "TikTok Comment Distribution by Approximate Year", "Year")
                    st.pyplot(fig)
                    plt.close(fig)
        with t5:
            st.dataframe(make_display_safe_dataframe(summaries["top_liked"]), use_container_width=True, height=520)

        st.markdown("### Comment Length Statistics")
        st.dataframe(summaries["length_summary"], use_container_width=True)


with download_tab:
    st.subheader("Download TikTok Comment Data")
    df = st.session_state.comments_df
    if df.empty:
        st.info("No data are currently available for download.")
    else:
        summaries = build_summaries(df)
        excel_bytes = create_excel_bytes(
            df,
            st.session_state.tiktok_metadata,
            st.session_state.extraction_settings,
            st.session_state.diagnostics,
            summaries,
        )
        video_id = st.session_state.tiktok_metadata.get("Video ID") or "tiktok_video"
        safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", str(video_id))

        st.markdown(
            """
            The Excel workbook contains metadata, complete comment data, comment-type distribution,
            like groups, top authors, year distribution, top-liked comments, comment-length statistics,
            and a data dictionary.
            """
        )
        st.download_button(
            "Download TikTok Comment Dataset (.xlsx)",
            data=excel_bytes,
            file_name=f"tiktok_comments_{safe_stem}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
        csv_bytes = make_display_safe_dataframe(df).to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "Download Raw Comment Data (.csv)",
            data=csv_bytes,
            file_name=f"tiktok_comments_{safe_stem}.csv",
            mime="text/csv",
            use_container_width=True,
        )


with guide_tab:
    st.subheader("User and Desktop Guide")
    st.markdown(
        """
        ### Preparing a reproducible TikTok MHTML archive

        1. Open the required TikTok video in Google Chrome or Microsoft Edge.
        2. Open the comment panel and scroll until the required comment cards have loaded.
        3. Open replies that must be included in the research archive.
        4. Press **Ctrl+S**, select **Webpage, Single File**, and save the page as `.mhtml`.
        5. Upload the archive in this application and select **Extract TikTok Comments from MHTML**.

        ### Important limitations

        - The uploaded MHTML archive contains only page elements that were loaded when it was saved.
        - The displayed TikTok comment total can therefore be larger than the number of extracted comment cards.
        - Relative dates such as `1d ago` are converted to approximate dates using the MHTML capture time.
        - Live URL extraction uses browser automation and may be interrupted by login prompts, CAPTCHA challenges, consent dialogs, regional restrictions, or changes to TikTok's page structure.
        - Use the data responsibly and follow applicable platform terms, privacy requirements, copyright rules, and research ethics.

        ### Running the application on Windows

        1. Extract the application ZIP file into a permanent folder.
        2. Double-click **Install and Run.bat** for the first run.
        3. For later sessions, double-click **Run App.bat**.
        4. Double-click **Create Desktop Shortcut.bat** to create a desktop shortcut.

        The application normally opens at `http://localhost:8501`.
        """
    )
