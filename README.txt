STATCAL ONLINE - TikTok Comment Scraper & MHTML Extractor (V2)
=========================================================

RECOMMENDED APPLICATION NAME
----------------------------
STATCAL ONLINE - TikTok Comment Scraper & MHTML Extractor

MAIN FEATURES
-------------
1. Upload and extract TikTok comments from .mhtml or .mht files.
2. Best-effort live TikTok comment extraction using an automated Chromium browser.
3. Extract TikTok profile and video metadata when stored in the page.
4. Preview, search, and filter comment records.
5. Produce engagement summaries and charts.
6. Export a styled multi-sheet Excel workbook and raw CSV file.
7. Convert timezone-aware datetimes into Excel-compatible timezone-naive values.
8. Use Streamlit caching for repeated MHTML processing and live extraction sessions.

FIRST RUN ON WINDOWS
--------------------
1. Install Python 3.10 or newer and enable Add Python to PATH.
2. Extract this ZIP file into a permanent folder.
3. Double-click Install and Run.bat.
4. The script creates .venv, installs the packages, installs Chromium, and starts Streamlit.

SUBSEQUENT RUNS
---------------
Double-click Run App.bat.

MHTML WORKFLOW
--------------
1. Open a TikTok video in Chrome or Edge.
2. Open the comments panel.
3. Scroll until the required comments are loaded.
4. Open replies that need to be included.
5. Press Ctrl+S and select Webpage, Single File.
6. Upload the saved .mhtml file in the application.

LIVE EXTRACTION NOTES
---------------------
Live extraction is best effort. TikTok can display login prompts, CAPTCHA challenges,
consent dialogs, regional restrictions, or changed page structures. If live extraction
returns no comments, use visible-browser mode or the MHTML workflow.

RESEARCH NOTE
-------------
An MHTML archive contains only elements loaded when the page was saved. The displayed
TikTok comment total may therefore be larger than the extracted dataset.

V2 PARSER IMPROVEMENTS
----------------------
- Supports older TikTok comment cards with numeric HTML IDs.
- Supports newer TikTok desktop cards using DivCommentItemWrapper.
- Extracts unlabelled relative dates such as 8h ago and 2d ago.
- Extracts likes from aria-label values such as "Like video - 12 likes".
- Generates stable transparent comment IDs when TikTok omits stored IDs.
- Reads video engagement metadata from feed-video cards.
