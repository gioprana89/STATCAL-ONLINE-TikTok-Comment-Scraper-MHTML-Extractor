from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple
from urllib.parse import urlparse

import pandas as pd
from bs4 import BeautifulSoup, Tag
from dateutil.relativedelta import relativedelta


COMMENT_COLUMNS = [
    "row_number",
    "comment_id",
    "comment_id_is_generated",
    "parent_comment_id",
    "comment_level",
    "comment_type",
    "author_name",
    "author_username",
    "author_profile_url",
    "author_avatar_url",
    "published_time_text",
    "published_at",
    "published_year",
    "published_month",
    "published_day",
    "date_is_derived",
    "comment_text",
    "word_count",
    "character_count",
    "like_count_display",
    "like_count",
    "is_liked_by_viewer",
    "contains_url",
    "hashtag_count",
    "mention_count",
    "video_id",
    "video_url",
    "source_mode",
    "source_filename",
]


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def parse_compact_number(value: Any) -> Optional[int]:
    text = clean_text(value).replace(",", "")
    if not text:
        return None
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*([KMB]?)", text, re.I)
    if not match:
        return None
    number = float(match.group(1))
    suffix = match.group(2).upper()
    multiplier = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[suffix]
    return int(round(number * multiplier))


def extract_username_from_url(url: str) -> str:
    if not url:
        return ""
    match = re.search(r"tiktok\.com/@([^/?#]+)", url, re.I)
    return match.group(1) if match else ""


def extract_video_id(url: str) -> str:
    match = re.search(r"/video/(\d+)", url or "")
    return match.group(1) if match else ""


def _tag_text(soup: BeautifulSoup, data_e2e: str) -> str:
    tag = soup.find(attrs={"data-e2e": data_e2e})
    return clean_text(tag.get_text(" ", strip=True)) if tag else ""


def _tag_href(soup: BeautifulSoup, data_e2e: str) -> str:
    tag = soup.find(attrs={"data-e2e": data_e2e})
    return clean_text(tag.get("href")) if tag else ""


def _parse_capture_date(message) -> Optional[datetime]:
    date_header = message.get("Date")
    if not date_header:
        return None
    try:
        return parsedate_to_datetime(date_header)
    except Exception:
        return None


def _extract_html_from_mhtml(raw_bytes: bytes) -> Tuple[str, Dict[str, Any]]:
    message = BytesParser(policy=policy.default).parsebytes(raw_bytes)
    html = ""
    for part in message.walk():
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            html = payload.decode(charset, errors="replace")
            break
    if not html:
        raise ValueError("The uploaded MHTML archive does not contain an HTML document.")

    metadata = {
        "MHTML Subject": clean_text(message.get("Subject")),
        "MHTML Capture Date": _parse_capture_date(message),
        "Snapshot URL": clean_text(message.get("Snapshot-Content-Location")),
    }
    return html, metadata


def derive_calendar_date(displayed_time: str, capture_date: Optional[datetime]) -> Tuple[Optional[datetime], bool]:
    text = clean_text(displayed_time).lower()
    if not text or capture_date is None:
        return None, False

    base = capture_date
    # Strip timezone information because Excel cannot store timezone-aware datetimes.
    if base.tzinfo is not None:
        base = base.replace(tzinfo=None)

    patterns = [
        (r"^(\d+)\s*s(?:ec(?:ond)?s?)?\s*ago$", lambda n: base - timedelta(seconds=n)),
        (r"^(\d+)\s*m(?:in(?:ute)?s?)?\s*ago$", lambda n: base - timedelta(minutes=n)),
        (r"^(\d+)\s*h(?:r|our)?s?\s*ago$", lambda n: base - timedelta(hours=n)),
        (r"^(\d+)\s*d(?:ay)?s?\s*ago$", lambda n: base - timedelta(days=n)),
        (r"^(\d+)\s*w(?:eek)?s?\s*ago$", lambda n: base - timedelta(weeks=n)),
        (r"^(\d+)\s*mo(?:nth)?s?\s*ago$", lambda n: base - relativedelta(months=n)),
        (r"^(\d+)\s*y(?:ear)?s?\s*ago$", lambda n: base - relativedelta(years=n)),
    ]
    for pattern, operation in patterns:
        match = re.match(pattern, text)
        if match:
            return operation(int(match.group(1))), True

    if text in {"just now", "now"}:
        return base, True
    if text == "yesterday":
        return base - timedelta(days=1), True

    # Common absolute TikTok formats such as 7-24, 2025-7-24, Jul 24, or July 24.
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m-%d", "%m/%d", "%b %d", "%B %d"):
        try:
            parsed = datetime.strptime(text.title(), fmt)
            if "%Y" not in fmt:
                parsed = parsed.replace(year=base.year)
                if parsed > base + timedelta(days=2):
                    parsed = parsed.replace(year=base.year - 1)
            return parsed, False
        except ValueError:
            continue
    return None, False


def _nearest_comment_card(comment_tag: Tag) -> Tag:
    """Return the smallest useful comment card across several TikTok desktop layouts."""
    current = comment_tag
    ancestors = []
    for _ in range(12):
        if not isinstance(current, Tag):
            break
        ancestors.append(current)
        current = current.parent if isinstance(current.parent, Tag) else None

    # Older layouts expose a numeric TikTok comment ID on an ancestor.
    for candidate in ancestors:
        candidate_id = clean_text(candidate.get("id"))
        if candidate_id and re.fullmatch(r"\d{8,}", candidate_id):
            return candidate

    # Newer layouts split the avatar and content into a DivCommentItemWrapper.
    for candidate in ancestors:
        class_text = " ".join(candidate.get("class", []))
        if re.search(
            r"Comment(?:ItemWrapper|ItemContainer|ObjectWrapper|ContentContainer)",
            class_text,
            re.I,
        ):
            return candidate

    return comment_tag.parent if isinstance(comment_tag.parent, Tag) else comment_tag


def _find_within(card: Tag, data_e2e_prefix: str) -> Optional[Tag]:
    return card.find(attrs={"data-e2e": re.compile(rf"^{re.escape(data_e2e_prefix)}(?:-\d+)?$", re.I)})


def _looks_like_comment_time(value: str) -> bool:
    text = clean_text(value).lower().lstrip("·").strip()
    if not text:
        return False
    patterns = [
        r"^\d+\s*(?:s|sec(?:ond)?s?|m|min(?:ute)?s?|h|hr|hour?s?|d|day?s?|w|week?s?|mo|month?s?|y|year?s?)\s*ago$",
        r"^(?:just now|now|yesterday)$",
        r"^\d{1,4}[-/]\d{1,2}(?:[-/]\d{1,4})?$",
        r"^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:,\s*\d{4})?$",
    ]
    return any(re.match(pattern, text, re.I) for pattern in patterns)


def _extract_time_text(card: Tag) -> str:
    explicit = _find_within(card, "comment-time")
    if explicit:
        return clean_text(explicit.get_text(" ", strip=True)).lstrip("·").strip()

    # Current layouts frequently render the time as an unlabelled placeholder-colour span.
    candidates = []
    for tag in card.find_all(["span", "p", "div"]):
        value = clean_text(tag.get_text(" ", strip=True))
        if _looks_like_comment_time(value):
            candidates.append(value.lstrip("·").strip())
    return candidates[0] if candidates else ""


def _extract_like_data(card: Tag) -> Tuple[str, Optional[int], Optional[bool]]:
    explicit = _find_within(card, "comment-like-count")
    if explicit:
        display = clean_text(explicit.get_text(" ", strip=True))
        count = parse_compact_number(display)
        wrapper = explicit.find_parent(attrs={"aria-label": re.compile(r"like", re.I)})
    else:
        wrapper = card.find(attrs={"aria-label": re.compile(r"\blike\b", re.I)})
        display = ""
        count = None
        if wrapper is not None:
            label = clean_text(wrapper.get("aria-label"))
            match = re.search(r"([\d.,]+\s*[KMB]?)\s+likes?\b", label, re.I)
            if match:
                display = clean_text(match.group(1))
                count = parse_compact_number(display)
            if not display:
                text_values = [clean_text(x.get_text(" ", strip=True)) for x in wrapper.find_all(["span", "strong"])]
                text_values = [x for x in text_values if parse_compact_number(x) is not None]
                if text_values:
                    display = text_values[-1]
                    count = parse_compact_number(display)

    is_liked = None
    if wrapper is not None and wrapper.has_attr("aria-pressed"):
        is_liked = str(wrapper.get("aria-pressed")).lower() == "true"
    return display, count, is_liked


def _stable_comment_id(
    stored_id: str,
    author_username: str,
    author_name: str,
    time_text: str,
    comment_text: str,
    level: int,
    sequence: int,
) -> Tuple[str, bool]:
    stored = clean_text(stored_id)
    if stored and re.fullmatch(r"\d{6,}", stored):
        return stored, False
    payload = "|".join(
        [author_username, author_name, time_text, comment_text, str(level), str(sequence)]
    ).encode("utf-8", errors="ignore")
    return f"generated_{hashlib.sha1(payload).hexdigest()[:20]}", True


def _numeric_from_aria(container: Optional[Tag], pattern: str) -> Tuple[str, Optional[int]]:
    if container is None:
        return "", None
    tag = container.find(attrs={"aria-label": re.compile(pattern, re.I)})
    if tag is None:
        return "", None
    label = clean_text(tag.get("aria-label"))
    match = re.search(r"([\d.,]+\s*[KMB]?)", label, re.I)
    display = clean_text(match.group(1)) if match else ""
    return display, parse_compact_number(display)


def _extract_comment_records(
    soup: BeautifulSoup,
    capture_date: Optional[datetime],
    video_id: str,
    video_url: str,
    source_mode: str,
    source_filename: str,
    derive_dates: bool,
) -> pd.DataFrame:
    comment_nodes = soup.find_all(attrs={"data-e2e": re.compile(r"^comment-level-\d+$", re.I)})
    records = []
    seen_cards = set()
    last_top_level_id = ""

    for sequence, node in enumerate(comment_nodes, start=1):
        level_match = re.search(r"comment-level-(\d+)", node.get("data-e2e", ""), re.I)
        level = int(level_match.group(1)) if level_match else 1
        card = _nearest_comment_card(node)
        card_key = id(card)
        if card_key in seen_cards:
            continue
        seen_cards.add(card_key)

        username_tag = _find_within(card, "comment-username")
        author_name = clean_text(username_tag.get_text(" ", strip=True)) if username_tag else ""
        profile_anchor = None
        if username_tag:
            profile_anchor = username_tag.find("a", href=True) or username_tag.find_parent("a", href=True)
        if profile_anchor is None:
            profile_anchor = card.find("a", href=re.compile(r"tiktok\.com/@", re.I))
        author_profile_url = clean_text(profile_anchor.get("href")) if profile_anchor else ""
        author_username = extract_username_from_url(author_profile_url)

        avatar_tag = _find_within(card, "comment-avatar")
        avatar_img = avatar_tag.find("img") if avatar_tag else card.find("img")
        avatar_url = clean_text(avatar_img.get("src")) if avatar_img else ""

        time_text = _extract_time_text(card)
        published_at, date_is_derived = (None, False)
        if derive_dates:
            published_at, date_is_derived = derive_calendar_date(time_text, capture_date)

        comment_text = clean_text(node.get_text(" ", strip=True))
        like_display, like_count, is_liked_by_viewer = _extract_like_data(card)

        stored_id = clean_text(card.get("id"))
        if not re.fullmatch(r"\d{6,}", stored_id or ""):
            ancestor_with_id = card.find_parent(id=re.compile(r"^\d{6,}$"))
            stored_id = clean_text(ancestor_with_id.get("id")) if ancestor_with_id else ""
        comment_id, id_is_generated = _stable_comment_id(
            stored_id,
            author_username,
            author_name,
            time_text,
            comment_text,
            level,
            sequence,
        )

        if level == 1:
            last_top_level_id = comment_id
            parent_comment_id = ""
        else:
            parent_comment_id = last_top_level_id

        records.append(
            {
                "comment_id": comment_id,
                "comment_id_is_generated": id_is_generated,
                "parent_comment_id": parent_comment_id,
                "comment_level": level,
                "comment_type": "Top-level comment" if level == 1 else "Reply",
                "author_name": author_name,
                "author_username": author_username,
                "author_profile_url": author_profile_url,
                "author_avatar_url": avatar_url,
                "published_time_text": time_text,
                "published_at": published_at,
                "published_year": published_at.year if published_at else pd.NA,
                "published_month": published_at.month if published_at else pd.NA,
                "published_day": published_at.day if published_at else pd.NA,
                "date_is_derived": date_is_derived,
                "comment_text": comment_text,
                "word_count": len(comment_text.split()) if comment_text else 0,
                "character_count": len(comment_text),
                "like_count_display": like_display,
                "like_count": like_count if like_count is not None else 0,
                "is_liked_by_viewer": is_liked_by_viewer,
                "contains_url": bool(re.search(r"https?://|www\.", comment_text, re.I)),
                "hashtag_count": len(re.findall(r"(?<!\w)#\w+", comment_text)),
                "mention_count": len(re.findall(r"(?<!\w)@[\w.]+", comment_text)),
                "video_id": video_id,
                "video_url": video_url,
                "source_mode": source_mode,
                "source_filename": source_filename,
            }
        )

    df = pd.DataFrame(records)
    if df.empty:
        return pd.DataFrame(columns=COMMENT_COLUMNS)

    for col in ["published_year", "published_month", "published_day"]:
        df[col] = pd.array(df[col], dtype="Int64")
    df.insert(0, "row_number", range(1, len(df) + 1))
    return df.reindex(columns=COMMENT_COLUMNS)


def _extract_metadata(soup: BeautifulSoup, base_metadata: Dict[str, Any], source_mode: str) -> Dict[str, Any]:
    source_url = base_metadata.get("Snapshot URL", "")
    browse_link = _tag_href(soup, "browse-video-link")
    video_url = browse_link or source_url
    video_id = extract_video_id(video_url)

    # Select the target feed card. The first card is normally the opened video.
    feed_cards = soup.find_all(attrs={"data-e2e": "feed-video"})
    video_card = None
    if video_id:
        for card in feed_cards:
            if card.find(id=re.compile(rf"{re.escape(video_id)}")):
                video_card = card
                break
    if video_card is None and feed_cards:
        video_card = feed_cards[0]

    nickname_text = _tag_text(soup, "browser-nickname")
    author_username = _tag_text(soup, "browse-username")
    published_display = ""

    if video_card is not None:
        author_anchor = video_card.find("a", href=re.compile(r"tiktok\.com/@", re.I))
        if author_anchor:
            author_username = extract_username_from_url(clean_text(author_anchor.get("href"))) or clean_text(
                author_anchor.get_text(" ", strip=True)
            )
        for candidate in video_card.find_all(["span", "p"]):
            value = clean_text(candidate.get_text(" ", strip=True)).lstrip("·").strip()
            if _looks_like_comment_time(value):
                published_display = value
                break
        nickname_text = clean_text(" · ".join(x for x in [author_username, published_display] if x))

    if not published_display and "·" in nickname_text:
        published_display = clean_text(nickname_text.split("·", 1)[1])

    capture_date = base_metadata.get("MHTML Capture Date")
    video_published_at, video_date_derived = derive_calendar_date(published_display, capture_date)

    def scoped_text(data_e2e: str) -> str:
        if video_card is not None:
            tag = video_card.find(attrs={"data-e2e": data_e2e})
            if tag:
                return clean_text(tag.get_text(" ", strip=True))
        return _tag_text(soup, data_e2e)

    video_likes_display = scoped_text("browse-like-count") or scoped_text("like-count")
    video_comments_display = scoped_text("browse-comment-count") or scoped_text("comment-count")
    video_favorites_display = scoped_text("browse-favorite-count") or scoped_text("favorite-count")

    if not video_likes_display:
        video_likes_display, _ = _numeric_from_aria(video_card, r"Like video")
    if not video_comments_display:
        video_comments_display, _ = _numeric_from_aria(video_card, r"comments?")
    if not video_favorites_display:
        video_favorites_display, _ = _numeric_from_aria(video_card, r"Favorites?")

    description = scoped_text("browse-video-desc") or scoped_text("video-desc")
    music = scoped_text("browse-music") or scoped_text("video-music")

    profile_username = _tag_text(soup, "user-subtitle") or author_username
    profile_display = _tag_text(soup, "user-title") or author_username
    profile_link = _tag_href(soup, "user-link")
    if not profile_link and author_username:
        profile_link = f"https://www.tiktok.com/@{author_username}"

    metadata = {
        "Source Mode": source_mode,
        "Source URL": source_url,
        "Video URL": video_url,
        "Video ID": video_id,
        "Profile Display Name": profile_display,
        "Profile Username": profile_username,
        "Profile Bio": _tag_text(soup, "user-bio"),
        "Profile Link": profile_link,
        "Following Display": _tag_text(soup, "following-count"),
        "Following": parse_compact_number(_tag_text(soup, "following-count")),
        "Followers Display": _tag_text(soup, "followers-count"),
        "Followers": parse_compact_number(_tag_text(soup, "followers-count")),
        "Profile Likes Display": _tag_text(soup, "likes-count"),
        "Profile Likes": parse_compact_number(_tag_text(soup, "likes-count")),
        "Video Author Username": author_username,
        "Video Author and Time": nickname_text,
        "Video Published Display": published_display,
        "Video Published At": video_published_at,
        "Video Date Is Derived": video_date_derived,
        "Video Description": description,
        "Music": music,
        "Video Likes Display": video_likes_display,
        "Video Likes": parse_compact_number(video_likes_display),
        "Video Comments Display": video_comments_display,
        "Video Comments": parse_compact_number(video_comments_display),
        "Video Favorites Display": video_favorites_display,
        "Video Favorites": parse_compact_number(video_favorites_display),
        "MHTML Subject": base_metadata.get("MHTML Subject", ""),
        "MHTML Capture Date": capture_date,
    }
    return metadata


def parse_tiktok_html(
    html: str,
    source_mode: str,
    source_filename: str = "",
    source_url: str = "",
    capture_date: Optional[datetime] = None,
    derive_dates: bool = True,
    deduplicate: bool = True,
) -> Tuple[pd.DataFrame, Dict[str, Any], Dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    base_metadata = {
        "MHTML Subject": clean_text(soup.title.get_text(" ", strip=True)) if soup.title else "",
        "MHTML Capture Date": capture_date,
        "Snapshot URL": source_url,
    }
    metadata = _extract_metadata(soup, base_metadata, source_mode)
    video_url = metadata.get("Video URL", "") or source_url
    video_id = metadata.get("Video ID", "") or extract_video_id(video_url)

    df = _extract_comment_records(
        soup=soup,
        capture_date=capture_date,
        video_id=video_id,
        video_url=video_url,
        source_mode=source_mode,
        source_filename=source_filename,
        derive_dates=derive_dates,
    )

    before_dedup = len(df)
    if deduplicate and not df.empty:
        if df["comment_id"].astype(str).str.strip().ne("").any():
            nonblank = df["comment_id"].astype(str).str.strip().ne("")
            with_id = df[nonblank].drop_duplicates(subset=["comment_id"], keep="first")
            without_id = df[~nonblank].drop_duplicates(
                subset=["author_name", "published_time_text", "comment_text"], keep="first"
            )
            df = pd.concat([with_id, without_id], ignore_index=True)
        else:
            df = df.drop_duplicates(
                subset=["author_name", "published_time_text", "comment_text"], keep="first"
            )
        df = df.reset_index(drop=True)
        df["row_number"] = range(1, len(df) + 1)

    diagnostics = {
        "Comment Elements Detected": int(len(soup.find_all(attrs={"data-e2e": re.compile(r"^comment-level-\d+$", re.I)}))),
        "Comments Extracted Before Deduplication": int(before_dedup),
        "Comments Retained": int(len(df)),
        "Top-level Comments": int((df.get("comment_type") == "Top-level comment").sum()) if not df.empty else 0,
        "Replies": int((df.get("comment_type") == "Reply").sum()) if not df.empty else 0,
        "Comments with Identifiers": int(df.get("comment_id", pd.Series(dtype=str)).astype(str).str.strip().ne("").sum()) if not df.empty else 0,
        "Comments with Likes": int((pd.to_numeric(df.get("like_count"), errors="coerce").fillna(0) > 0).sum()) if not df.empty else 0,
        "Total Displayed Comment Likes": int(pd.to_numeric(df.get("like_count"), errors="coerce").fillna(0).sum()) if not df.empty else 0,
        "Maximum Displayed Comment Likes": int(pd.to_numeric(df.get("like_count"), errors="coerce").fillna(0).max()) if not df.empty else 0,
        "Duplicate Records Removed": int(before_dedup - len(df)),
    }
    return df.reindex(columns=COMMENT_COLUMNS), metadata, diagnostics


def extract_from_mhtml_bytes(
    raw_bytes: bytes,
    source_filename: str,
    derive_dates: bool = True,
    deduplicate: bool = True,
) -> Tuple[pd.DataFrame, Dict[str, Any], Dict[str, Any]]:
    html, mhtml_metadata = _extract_html_from_mhtml(raw_bytes)
    soup = BeautifulSoup(html, "lxml")
    metadata = _extract_metadata(soup, mhtml_metadata, "Uploaded MHTML")
    df = _extract_comment_records(
        soup=soup,
        capture_date=mhtml_metadata.get("MHTML Capture Date"),
        video_id=metadata.get("Video ID", ""),
        video_url=metadata.get("Video URL", ""),
        source_mode="Uploaded MHTML",
        source_filename=source_filename,
        derive_dates=derive_dates,
    )
    before_dedup = len(df)
    if deduplicate and not df.empty:
        if df["comment_id"].astype(str).str.strip().ne("").any():
            nonblank = df["comment_id"].astype(str).str.strip().ne("")
            df = pd.concat(
                [
                    df[nonblank].drop_duplicates(subset=["comment_id"], keep="first"),
                    df[~nonblank].drop_duplicates(
                        subset=["author_name", "published_time_text", "comment_text"], keep="first"
                    ),
                ],
                ignore_index=True,
            )
        else:
            df = df.drop_duplicates(
                subset=["author_name", "published_time_text", "comment_text"], keep="first"
            )
        df = df.reset_index(drop=True)
        df["row_number"] = range(1, len(df) + 1)

    diagnostics = {
        "Comment Elements Detected": int(len(soup.find_all(attrs={"data-e2e": re.compile(r"^comment-level-\d+$", re.I)}))),
        "Comments Extracted Before Deduplication": int(before_dedup),
        "Comments Retained": int(len(df)),
        "Top-level Comments": int((df.get("comment_type") == "Top-level comment").sum()) if not df.empty else 0,
        "Replies": int((df.get("comment_type") == "Reply").sum()) if not df.empty else 0,
        "Comments with Identifiers": int(df.get("comment_id", pd.Series(dtype=str)).astype(str).str.strip().ne("").sum()) if not df.empty else 0,
        "Comments with Likes": int((pd.to_numeric(df.get("like_count"), errors="coerce").fillna(0) > 0).sum()) if not df.empty else 0,
        "Total Displayed Comment Likes": int(pd.to_numeric(df.get("like_count"), errors="coerce").fillna(0).sum()) if not df.empty else 0,
        "Maximum Displayed Comment Likes": int(pd.to_numeric(df.get("like_count"), errors="coerce").fillna(0).max()) if not df.empty else 0,
        "Duplicate Records Removed": int(before_dedup - len(df)),
    }
    return df.reindex(columns=COMMENT_COLUMNS), metadata, diagnostics


def validate_tiktok_url(url: str) -> str:
    url = clean_text(url)
    if not re.match(r"^https?://", url, re.I):
        raise ValueError("Enter a complete TikTok URL beginning with http:// or https://.")
    parsed = urlparse(url)
    if "tiktok.com" not in parsed.netloc.lower():
        raise ValueError("The URL must use the tiktok.com domain.")
    return url


def scrape_live_tiktok(
    url: str,
    target_comments: int = 100,
    max_scrolls: int = 30,
    wait_seconds: float = 1.5,
    headless: bool = True,
    click_replies: bool = True,
    derive_dates: bool = True,
    deduplicate: bool = True,
) -> Tuple[pd.DataFrame, Dict[str, Any], Dict[str, Any]]:
    """Best-effort browser extraction. TikTok may require login or show a CAPTCHA."""
    url = validate_tiktok_url(url)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run 'pip install playwright' and 'playwright install chromium'."
        ) from exc

    html = ""
    final_url = url
    profile_dir = Path.cwd() / ".tiktok_browser_profile"
    profile_dir.mkdir(exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=headless,
            viewport={"width": 1440, "height": 1000},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(4_000)

        # Best-effort dismissal of consent/login overlays.
        for label in ["Accept all", "Allow all", "Not now", "Continue as guest", "Close"]:
            try:
                page.get_by_role("button", name=re.compile(label, re.I)).first.click(timeout=800)
            except Exception:
                pass

        previous_count = -1
        stable_rounds = 0
        for _ in range(max_scrolls):
            if click_replies:
                for pattern in [r"view.*repl", r"more repl", r"show.*repl"]:
                    try:
                        buttons = page.get_by_text(re.compile(pattern, re.I))
                        for index in range(min(buttons.count(), 10)):
                            try:
                                buttons.nth(index).click(timeout=300)
                            except Exception:
                                pass
                    except Exception:
                        pass

            try:
                page.evaluate(
                    """
                    () => {
                      const box = document.querySelector('[data-e2e="search-comment-container"]');
                      if (box) box.scrollBy(0, Math.max(box.clientHeight * 0.85, 700));
                      window.scrollBy(0, 900);
                    }
                    """
                )
            except Exception:
                page.mouse.wheel(0, 1200)
            page.wait_for_timeout(int(wait_seconds * 1000))

            count = page.locator('[data-e2e^="comment-level-"]').count()
            if count >= target_comments:
                break
            if count == previous_count:
                stable_rounds += 1
            else:
                stable_rounds = 0
            previous_count = count
            if stable_rounds >= 5:
                break

        html = page.content()
        final_url = page.url
        context.close()

    capture_date = datetime.now()
    df, metadata, diagnostics = parse_tiktok_html(
        html=html,
        source_mode="Live TikTok URL",
        source_filename="",
        source_url=final_url,
        capture_date=capture_date,
        derive_dates=derive_dates,
        deduplicate=deduplicate,
    )
    diagnostics.update(
        {
            "Target Comments": int(target_comments),
            "Maximum Scroll Cycles": int(max_scrolls),
            "Headless Browser": bool(headless),
            "Reply Expansion Attempted": bool(click_replies),
        }
    )
    return df, metadata, diagnostics
