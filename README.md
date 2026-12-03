<div align="center">

<img src="yomiori/web/favicon.svg" width="88" alt="读织 Yomiori">

# 读织 Yomiori

**直接在 PDF 上读论文。选中文字、点一下图表或公式，就能问 AI。**

本地文献库 · 云同步 · 原页阅读 · 图表公式自动识别 · 每天自动收新论文 · 接 Claude Code、Codex、WorkBuddy、DeepSeek

**简体中文** · [English](README.en.md)

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Desktop](https://img.shields.io/badge/%E6%A1%8C%E9%9D%A2%E7%89%88-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-1f2937)
![Local](https://img.shields.io/badge/%E6%96%87%E7%8C%AE%E5%BA%93-%E5%9C%A8%E4%BD%A0%E8%87%AA%E5%B7%B1%E7%9A%84%E7%94%B5%E8%84%91%E5%92%8C%E7%BD%91%E7%9B%98%E9%87%8C-22c55e)
![Models](https://img.shields.io/badge/%E6%A8%A1%E5%9E%8B-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20WorkBuddy%20%C2%B7%20DeepSeek-d9480f)
![Sync](https://img.shields.io/badge/%E4%BA%91%E5%90%8C%E6%AD%A5-OneDrive%20%C2%B7%20iCloud%20%C2%B7%20Dropbox%20%C2%B7%20%E5%9D%9A%E6%9E%9C%E4%BA%91-0ea5e9)
![OpenAlex](https://img.shields.io/badge/%E6%A3%80%E7%B4%A2-OpenAlex%20%C2%B7%20Crossref-7c3aed)
![Zotero](https://img.shields.io/badge/Zotero-%E5%AF%BC%E5%85%A5%20%C2%B7%20%E6%8E%A8%E9%80%81-cc2936)
![License](https://img.shields.io/badge/license-MIT-blue)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/yomiori/hero-dark.png">
  <img src="docs/images/yomiori/hero.png" alt="读织的文献库和阅读器：悬停在图 1 上自动框出范围，右侧是 AI 对这张图的解释" width="100%">
</picture>

<sub>阅读器和文献库截图里都是公开的 arXiv 论文 · 深色截图跟随 GitHub 的深色模式</sub>

</div>

---

## ✅ 能做什么

| | 功能 | 怎么用 |
|---|---|---|
| 📄 | **在 PDF 上问 AI** | PDF 原页就是主视图。悬停图、表、公式自动框出，单击就问；选中文字弹出「解释 · 翻译 · 问 AI」；别的地方拖一个框 |
| 🖍️ | **划线和笔记** | 四色荧光笔、笔记、提问，按页列出，点一下跳回原处；导出 Markdown |
| 🔍 | **原页上的导航** | Ctrl+F 搜全文，PDF 书签做目录，页上的引用和链接能点、带预览；AI 回答里的「图 3」「表 2」点了就跳过去 |
| 🗂️ | **文献库** | 分类是文件夹（可以嵌套），标签另起一套；在读 / 已读 / 星标和阅读进度；全库搜索，对整个分类问 AI |
| 🏷️ | **自动加标签** | 按条件自动归类：「文献类型 是 期刊论文」「年份 不早于 2025」「标题 包含 …」，满足就加上标签 |
| 🔎 | **发现论文** | 检索 OpenAlex 收录的期刊、会议和 arXiv 论文，一键入库，PDF 和题录自动补全 |
| 📬 | **每日更新** | 写几个关注的主题，每天自动收新发表的论文，AI 先筛一遍，放进对应分类 |
| 🌐 | **取文浏览器** | 下不到 PDF 的付费论文在内置浏览器里打开，用学校或出版社账号登录后点开 PDF，就自动入库 |
| 🤖 | **模型** | 本机的 Claude Code、Codex、WorkBuddy 自动列出；DeepSeek、智谱、Kimi 等填 API key 就能用 |
| 📚 | **Zotero 和引用** | 从 Zotero 导入，把论文和笔记推回 Zotero；导出 BibTeX 等引用格式 |
| 📁 | **自动导入** | 指定一个文件夹，放进去的 PDF 自动入库；文献库可以放在自选的网盘里同步 |
| 🖥️ | **桌面版** | Windows、macOS、Linux 安装包；深色模式；中英文界面 |

## ✨ 亮点

<table>
<tr>
<td width="33%" valign="top">

### 🎯 指哪问哪
不用先复制、再粘贴、再描述位置。图、表、公式自动识别，点一下，截图和附近的文字一起交给模型。

</td>
<td width="33%" valign="top">

### 🧮 回答带公式
回答里的公式用 KaTeX 渲染，提到的图表编号能跳回原页；好的回答一键放到页边。

</td>
<td width="33%" valign="top">

### 📖 PDF 不变形
读的就是原页，排版、公式、图表都在原处。要译文时再按页翻译，不是主线。

</td>
</tr>
<tr>
<td valign="top">

### 📬 新论文自己来
每天按主题查 OpenAlex，AI 按你写的说明筛掉不相关的，能下 PDF 的直接入库，下不到的列进「待取全文」。

</td>
<td valign="top">

### 🧾 题录不用填
检索入库、粘贴 DOI、在取文浏览器里打开 PDF，题名、作者、期刊、年份、DOI、摘要都自动补齐。

</td>
<td valign="top">

### 🏷️ 规则你来定
标签的规则是你自己写的：按文献类型、年份、期刊、入库方式、分类……新论文进来就自动归好。

</td>
</tr>
<tr>
<td valign="top">

### 🔌 用你已有的模型
已经登录的 Claude Code、Codex、WorkBuddy 直接可用，不用另外填 key；DeepSeek 等 API 填一个 key 就行。模型设置只剩下拉框。

</td>
<td valign="top">

### 💾 数据在本机
文献库就是本机的一个文件夹，可以放进网盘同步。只有你提问时，相关内容才发给你选的模型。

</td>
<td valign="top">

### 🔗 和 Zotero 互通
从 Zotero 导入，把论文、分类、标签和笔记推回 Zotero，两边都能用。

</td>
</tr>
</table>

## 📄 在 PDF 上直接问

PDF 原页就是主视图。图、表、公式不用自己框，悬停就自动框出范围，单击就问；选中一段文字，就近弹出「解释 · 翻译 · 问 AI」（快捷键 E / T / Enter）。回答在右侧面板里，带公式渲染，可以放到页边或导出。

<table>
<tr>
<td width="50%"><img src="docs/images/yomiori/pdf-figure.jpg" alt="悬停在图 1 上"></td>
<td width="50%"><img src="docs/images/yomiori/pdf-select.jpg" alt="选中文字"></td>
</tr>
<tr>
<td align="center"><sub>悬停在图、表、公式上，自动框出范围，单击就问</sub></td>
<td align="center"><sub>选中一段文字，就近弹出「解释 · 翻译 · 问 AI」</sub></td>
</tr>
</table>

识别图、表、公式不调用模型：本地服务用 pdfplumber 按题注（Figure 1、表 2）和公式编号 (n) 找范围，每页算一次后缓存。

![在 PDF 上问 AI 的流程](docs/images/yomiori/ask-flow.svg)

## 🗂️ 文献库

论文按分类放进文件夹，标签另起一套；在读、已读、星标和阅读进度一眼看清。全库搜索标题、作者、分类和摘要，也能对整个分类问 AI；「智能分类」选一篇主论文，让 AI 找出库里相近的论文归到一起。

<p align="center"><img src="docs/images/yomiori/library.jpg" alt="文献库：按分类整理的论文，带标签、阅读进度和星标" width="100%"></p>

<table>
<tr>
<td width="50%"><img src="docs/images/yomiori/library-dark.jpg" alt="深色模式下的文献库"></td>
<td width="50%"><img src="docs/images/yomiori/settings.jpg" alt="模型设置"></td>
</tr>
<tr>
<td align="center"><sub>深色模式跟随系统，也可以随手切换</sub></td>
<td align="center"><sub>模型设置只剩下拉框，本机的 Claude Code、Codex、WorkBuddy 自动列出，DeepSeek 等 API 填 key 即可</sub></td>
</tr>
</table>

## 🔎 发现论文

文献库右上角的「发现论文」。关键词、题名、作者都能检索，也可以直接粘贴 DOI 或论文链接；按年份、相关度、最新、被引最多筛选。点「加入文献库」，能下到 PDF 的直接入库，题录自动补齐；下不到的在取文浏览器里打开出版社页面，登录后点开 PDF 就自动入库。

<p align="center"><img src="docs/images/yomiori/discover.jpg" alt="发现论文：检索结果，每条可以一键加入文献库" width="100%"></p>

**每日更新**：写几个关注的主题（检索词支持 AND / OR），可以附一段说明让 AI 筛掉不相关的。服务开着时每天自动跑一次，新论文放进主题对应的分类，下不到全文的列进「待取全文」。

<p align="center"><img src="docs/images/yomiori/daily.jpg" alt="每日更新：关注的主题、待取全文和最近入库" width="100%"></p>

<sub>检索用 [OpenAlex](https://openalex.org)，不用注册；免费额度按 IP 共享，用完时自动改查 Crossref。填上自己的免费 OpenAlex key 有单独额度。</sub>

## 🏷️ 自动加标签

侧栏「标签」旁的齿轮。每条规则是几行「字段 · 条件 · 值」，满足全部或任一，就给论文加上标签。论文入库、读完题录后自动跑一遍，也能对已有论文跑一遍。只加不删。

<table>
<tr>
<td width="46%"><img src="docs/images/yomiori/rules.jpg" alt="自动加标签的规则"></td>
<td valign="top">

**能用的字段**

- 标题、作者、摘要、DOI
- 期刊 / 会议、年份
- 文献类型：期刊论文、会议论文、预印本、书和章节
- 入库方式：检索加入、每日更新、粘贴 DOI、取文浏览器、导入
- 分类、已有标签

**条件**：包含、不包含、是、不是、为空、不为空、不早于、不晚于、匹配正则

</td>
</tr>
</table>

## 🚀 运行

**桌面版**：到 [Releases](https://github.com/Shuyangzero/Yomiori/releases) 下载安装包。

- Windows：`Yomiori-Setup-<版本>.exe`
- macOS（Apple 芯片）：`Yomiori-<版本>-arm64.dmg`
- Linux：`Yomiori-<版本>.AppImage`

macOS 版目前是临时签名，首次打开要在系统设置里允许。

**从源码运行**：需要 Python 3.10+。

- Windows：双击 `start.cmd`
- macOS / Linux：运行 `./start.sh`

脚本会建好虚拟环境再启动。也可以自己装：

```bash
pip install git+https://github.com/Shuyangzero/Yomiori
yomiori serve --open
```

浏览器会打开 `http://127.0.0.1:8765`。数据目录：从源码目录运行时就是源码目录，用 pip 安装后是 `~/Yomiori`；想放到别处，启动前设置环境变量 `YOMIORI_HOME`。

问 AI 需要本机已登录的 [Claude Code](https://docs.anthropic.com/claude-code)、[Codex CLI](https://github.com/openai/codex) 或 WorkBuddy，也可以在设置里填 DeepSeek、智谱、Kimi 等的 API key。详细用法见[使用指南](docs/guide.md)。

## 🔒 隐私

- 文献库、笔记、设置都在本机的数据目录里，不上传到任何服务器。
- 只有你提问、翻译或让 AI 筛选时，相关的文字和截图才发给你选的模型。
- 发现论文只把检索词发给 OpenAlex / Crossref；取文浏览器用的是本机 Chrome / Edge 的独立配置，登录状态只留在数据目录里。

## 许可与致谢

MIT，见 [LICENSE](LICENSE)。

- [EasyRead](https://github.com/Edwardxlai/easyread)：LiangXiLin 和贡献者，MIT。读织的大部分代码来自这里。
- [WhalePaper](https://github.com/datawhalechina/whale-paper-pal)：Datawhale。读织借鉴了它在 PDF 上选中即问的交互，没有使用它的代码。
- [PaperRead](https://github.com/YuriyLin/PaperRead)：YuriyLin、LiangXiLin，MIT。AI 划重点、原页手写、写进 Obsidian 和导图一键展开/收起参考了它的做法，按读织的原版 PDF 阅读重新实现。
- 阅读器截图里的论文是 Rafailov 等人的 *Direct Preference Optimization: Your Language Model is Secretly a Reward Model*（[arXiv:2305.18290](https://arxiv.org/abs/2305.18290)，CC BY 4.0），回答由 GPT-6-Astra 通过 Codex CLI 生成。文献库截图列出的是 Transformer 以来公开 arXiv 论文的题录和首页缩略图；发现论文截图是 Crossref 上的公开题录。
- 论文检索：[OpenAlex](https://openalex.org)（CC0）、[Crossref](https://www.crossref.org)。
- 字体：Outfit、Noto Serif（SIL OFL）；公式渲染：KaTeX（MIT）。
