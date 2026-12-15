<div align="center">

<img src="yomiori/web/favicon.svg" width="88" alt="Yomiori">

# Yomiori 读织

**Read papers right on the PDF. Select text, or click a figure, table or equation, and ask AI about it.**

Local library · cloud sync · reading on the original pages · figures, tables and equations found automatically · new papers collected daily · works with Claude Code, Codex, WorkBuddy, DeepSeek and more

[简体中文](README.md) · **English**

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Desktop](https://img.shields.io/badge/desktop-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-1f2937)
![Local](https://img.shields.io/badge/library-on%20your%20computer%20and%20your%20cloud%20drive-22c55e)
![Models](https://img.shields.io/badge/models-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20WorkBuddy%20%C2%B7%20DeepSeek-d9480f)
![Sync](https://img.shields.io/badge/cloud%20sync-OneDrive%20%C2%B7%20iCloud%20%C2%B7%20Dropbox%20%C2%B7%20Nutstore-0ea5e9)
![OpenAlex](https://img.shields.io/badge/search-OpenAlex%20%C2%B7%20Crossref-7c3aed)
![Zotero](https://img.shields.io/badge/Zotero-import%20%C2%B7%20push-cc2936)
![License](https://img.shields.io/badge/license-MIT-blue)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/yomiori/hero-dark.png">
  <img src="docs/images/yomiori/hero.png" alt="Yomiori's library and reader: hovering Figure 1 outlines it, and the side panel explains the figure" width="100%">
</picture>

<sub>All papers in the reader and library screenshots are public arXiv papers · the dark screenshots follow GitHub's dark mode · the interface shown is Chinese, its default; switch with the <b>EN</b> button</sub>

</div>

---

## ✅ What it does

| | Feature | How |
|---|---|---|
| 📄 | **Ask AI on the PDF** | The original page is the main view. Hover a figure, table or equation and it is outlined; click to ask. Select text for explain · translate · ask, or drag a box around anything else |
| 🖍️ | **Highlights and notes** | Four highlight colours, notes and questions, listed by page and linked back to the place; export to Markdown |
| 🔍 | **Navigating the pages** | Ctrl+F searches every page, the PDF's bookmarks become the outline, citations and links on the page are clickable with a preview, and "Figure 3" in an AI answer jumps there |
| 🗂️ | **Library** | Categories are nested folders, labels are a separate set; reading, read, starred and progress; search everything, or ask AI about a whole category |
| 🏷️ | **Automatic labels** | Rules on any field: "item type is journal article", "year on or after 2025", "title contains …" adds the labels you choose |
| 🔎 | **Discover** | Search journals, conferences and arXiv through OpenAlex and add a paper in one click, with the PDF and metadata filled in |
| 📬 | **Daily updates** | Name a few topics; newly published papers are collected every day, screened by AI and filed into the right category |
| 🌐 | **Capture browser** | Paywalled papers open in a built-in browser; sign in with your institution or the publisher, open the PDF, and it is added |
| 🤖 | **Models** | Claude Code, Codex and WorkBuddy on your computer are listed automatically; DeepSeek, Zhipu, Kimi and others work with just an API key |
| 📚 | **Zotero and citations** | Import from Zotero and push papers and notes back; export BibTeX and other citation formats |
| 📁 | **Automatic import** | PDFs dropped into a watched folder are added; the library can live in a cloud-synced folder of your choice |
| 🖥️ | **Desktop app** | Installers for Windows, macOS and Linux; dark mode; Chinese and English interface |

## ✨ Highlights

<table>
<tr>
<td width="33%" valign="top">

### 🎯 Point and ask
No copying, pasting and describing where something is. Figures, tables and equations are found for you; one click sends the image and nearby text to the model.

</td>
<td width="33%" valign="top">

### 🧮 Answers with math
Equations in answers are rendered with KaTeX, figure and table numbers jump back to the page, and a good answer can be pinned to the margin.

</td>
<td width="33%" valign="top">

### 📖 The PDF stays the PDF
You read the original pages, with layout, equations and figures where they belong. Page-by-page translation is there when you want it.

</td>
</tr>
<tr>
<td valign="top">

### 📬 New papers come to you
Topics are checked against OpenAlex every day; AI drops what doesn't match your description, papers with a PDF are added, and the rest wait under "full text needed".

</td>
<td valign="top">

### 🧾 No metadata to type
Whether a paper comes from search, a pasted DOI or the capture browser, title, authors, venue, year, DOI and abstract are filled in.

</td>
<td valign="top">

### 🏷️ Your own rules
Write label rules on item type, year, venue, how a paper was added, its category… and new papers are sorted as they arrive.

</td>
</tr>
<tr>
<td valign="top">

### 🔌 Models you already have
Signed-in Claude Code, Codex and WorkBuddy work as they are, with no extra keys; DeepSeek and other APIs need just a key. Model settings are plain dropdowns.

</td>
<td valign="top">

### 💾 Your data stays local
The library is a folder on your computer, which you can sync with a cloud drive. Content goes to the model you chose only when you ask.

</td>
<td valign="top">

### 🔗 Works with Zotero
Import from Zotero, and push papers, categories, labels and notes back so both stay usable.

</td>
</tr>
</table>

## 📄 Ask right on the PDF

The original page is the main view. Figures, tables and equations don't need a box: hover to outline one, click to ask. Select a passage and explain · translate · ask appears next to it (E / T / Enter). Answers appear in the side panel with rendered math, and can be pinned to the margin or exported.

<table>
<tr>
<td width="50%"><img src="docs/images/yomiori/pdf-figure.jpg" alt="Hovering Figure 1"></td>
<td width="50%"><img src="docs/images/yomiori/pdf-select.jpg" alt="Selecting text"></td>
</tr>
<tr>
<td align="center"><sub>Hover a figure, table or equation to outline it; click to ask</sub></td>
<td align="center"><sub>Select a passage for explain · translate · ask</sub></td>
</tr>
</table>

Finding figures, tables and equations doesn't call a model: the local server uses pdfplumber to locate captions (Figure 1, Table 2) and equation numbers (n), once per page, and caches the result.

![How asking on the PDF works](docs/images/yomiori/ask-flow.svg)

## 🗂️ Library

Papers go into category folders, with labels as a separate set; reading state, stars and progress are visible at a glance. Search titles, authors, categories and abstracts across the library, or ask AI about a whole category. "Smart categorize" takes one paper and finds the related papers in your library.

<p align="center"><img src="docs/images/yomiori/library.jpg" alt="The library: papers by category, with labels, reading progress and stars" width="100%"></p>

<table>
<tr>
<td width="50%"><img src="docs/images/yomiori/library-dark.jpg" alt="The library in dark mode"></td>
<td width="50%"><img src="docs/images/yomiori/settings.jpg" alt="Model settings"></td>
</tr>
<tr>
<td align="center"><sub>Dark mode follows the system, or switch it any time</sub></td>
<td align="center"><sub>Model settings are dropdowns; Claude Code, Codex and WorkBuddy are listed automatically, and DeepSeek and other APIs need just a key</sub></td>
</tr>
</table>

## 🔎 Discover

"Discover papers" at the top right of the library. Search by keywords, titles or authors, or paste a DOI or paper link; filter by year and sort by relevance, newest or most cited. "Add to library" adds papers whose PDF can be downloaded, with metadata filled in. Others open on the publisher's page in the capture browser; sign in, open the PDF, and it is added.

<p align="center"><img src="docs/images/yomiori/discover.jpg" alt="Discover: search results, each with a one-click add" width="100%"></p>

**Daily updates**: name the topics you follow (AND / OR queries), optionally with a description AI uses to drop unrelated papers. While the server is running it checks once a day, files new papers into each topic's category, and lists the ones without full text under "full text needed".

<p align="center"><img src="docs/images/yomiori/daily.jpg" alt="Daily updates: topics, papers needing full text, and recent additions" width="100%"></p>

<sub>Search uses [OpenAlex](https://openalex.org) with no sign-up. Its free quota is shared per IP; when it runs out, Crossref is used instead. A free OpenAlex key of your own gets a separate quota.</sub>

## 🏷️ Automatic labels

The gear next to "Labels" in the sidebar. Each rule is a few rows of field · condition · value; when all (or any) match, the paper gets the labels. Rules run when a paper is added and when its metadata is read, and can be applied to existing papers. They only add labels, never remove them.

<table>
<tr>
<td width="46%"><img src="docs/images/yomiori/rules.jpg" alt="Automatic label rules"></td>
<td valign="top">

**Fields**

- Title, authors, abstract, DOI
- Journal / conference, year
- Item type: journal article, conference paper, preprint, book or chapter
- Added via: Discover search, daily updates, pasted DOI, capture browser, import
- Category, existing labels

**Conditions**: contains, does not contain, is, is not, is empty, is not empty, on or after, on or before, matches regex

</td>
</tr>
</table>

## 🚀 Run it

**Desktop app**: download an installer from [Releases](https://github.com/Shuyangzero/Yomiori/releases).

- Windows: `Yomiori-Setup-<version>.exe`
- macOS (Apple silicon): `Yomiori-<version>-arm64.dmg`
- Linux: `Yomiori-<version>.AppImage`

The macOS build is ad-hoc signed for now; allow it in System Settings the first time you open it.

**From source**: Python 3.10+.

- Windows: double-click `start.cmd`
- macOS / Linux: run `./start.sh`

The script sets up a virtual environment and starts the app. Or install it yourself:

```bash
pip install git+https://github.com/Shuyangzero/Yomiori
yomiori serve --open
```

Your browser opens `http://127.0.0.1:8765`. Data lives in the source folder when run from source, and in `~/Yomiori` after a pip install; set `YOMIORI_HOME` before starting to put it elsewhere.

Asking AI needs a signed-in [Claude Code](https://docs.anthropic.com/claude-code), [Codex CLI](https://github.com/openai/codex) or WorkBuddy on your computer, or an API key for DeepSeek, Zhipu, Kimi and others in settings. See the [guide](docs/guide.en.md) for details.

## 🔒 Privacy

- The library, notes and settings stay in the data folder on your computer and are not uploaded anywhere.
- Text and images go to the model you chose only when you ask, translate, or let AI screen new papers.
- Discover sends only your search terms to OpenAlex / Crossref. The capture browser uses a separate Chrome / Edge profile, and its sign-ins stay in your data folder.

## License and credits

MIT, see [LICENSE](LICENSE).

- [EasyRead](https://github.com/Edwardxlai/easyread): LiangXiLin and contributors, MIT. Most of Yomiori's code comes from it.
- [WhalePaper](https://github.com/datawhalechina/whale-paper-pal): Datawhale. Yomiori borrows its select-and-ask interaction on the PDF; none of its code is used.
- [PaperRead](https://github.com/YuriyLin/PaperRead): YuriyLin and LiangXiLin, MIT. AI key-point marks, handwriting on the page, export to Obsidian and one-click mind map folding follow its approach, reimplemented for Yomiori's original-PDF reading.
- The paper in the reader screenshots is Rafailov et al., *Direct Preference Optimization: Your Language Model is Secretly a Reward Model* ([arXiv:2305.18290](https://arxiv.org/abs/2305.18290), CC BY 4.0); the answers were generated by GPT-6-Astra through the Codex CLI. The library screenshots list metadata and first-page thumbnails of public arXiv papers since the Transformer; the Discover screenshots show public Crossref records.
- Paper search: [OpenAlex](https://openalex.org) (CC0) and [Crossref](https://www.crossref.org).
- Fonts: Outfit, Noto Serif (SIL OFL); math rendering: KaTeX (MIT).
