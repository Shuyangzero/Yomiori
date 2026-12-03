# 本机接口约定（给外部工具）

Zotero 插件、脚本等外部工具接入 Yomiori 时，只依赖本页列出的接口。这些接口保持兼容；不兼容的改动会把 API 版本加 1，并提前写进 CHANGELOG。本页没列的 `/api/*` 都是界面内部用的，随时可能改。

阅读器内部的引用导入沿用原有 PDF 导入与关联操作。有链接时使用 `ref`；只有引文时可用 `citation_text` 查找标题相符的论文。两种方式都用 `ref_id` 和 `fingerprint` 绑定原条目。引用导入默认仅入库；JSON 请求传 `translate: true` 或 PDF 上传传查询参数 `translate=1` 时，按当前翻译设置调度任务。

当前 API 版本：**1**（Yomiori 1.3.1 起）。

## 找到服务

Yomiori 运行时把地址写在数据目录的 `.server.json`（默认 `~/Yomiori/.server.json`，设置了 `YOMIORI_HOME` 时在那个目录下）：

```json
{ "url": "http://127.0.0.1:52341", "pid": 12345, "started": "2026-10-03T12:00:00Z" }
```

端口每次启动可能不同，不要写死。服务只监听 `127.0.0.1`。读到地址后先请求 `/api/version` 确认服务还活着、版本是否支持。

## 论文怎么标识

- **论文 id** = 原 PDF 完整 SHA-256 的前 12 位（小写十六进制）。同一个 PDF 重复导入得到同一个 id，不会建第二篇。
- **段落 id** 是 `paper.json` 里块的 `id`（如 `p3-2`、`eq4`、`fig2`），定下后不变，见 [data-format.md](data-format.md)。

## 接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/version` | `{"api": 1, "version": "1.3.1"}`；`api` 是本页约定的版本，`version` 是应用版本 |
| GET | `/api/library` | 文献库列表 `items`（每篇的 `id`、标题、作者、DOI、进度、笔记数等）和写操作要用的 `token` |
| GET | `/api/p/<id>/answer-templates` | 返回三种内置回答方式的实际提示词，标准回答中的语言按当前论文解析 |
| POST | `/api/chat/templates` | 传 `action`（默认 `create`，也可 `update`、`delete`）与自建模板 `id`；新建、编辑另传 `name` 和 `prompt`。编辑、删除可附上操作前的模板 `previous` 来检查并发更改。返回更新后的 `answer_prompts` |
| POST | `/api/p/<id>/chat` | 阅读器流式问答。`answer_style` 可指定内置模式或自定义模板 ID。省略时继承当前对话，新对话取 `config.answer_prompts.default`。可选 `library_scope` 为 `{}`（全库）、`{"category":"…"}` 或 `{"papers":[…]}`。检索后返回 `sources` 和 `missing` 事件，并保存到该条回答。省略或传 null 使用当前论文 |
| POST | `/api/library/ask` | 传 `query`；自动检索可附 `category`，手动选文献则传 `papers` ID 数组。返回回答、来源、用量和未提供正文的所选论文 |
| POST | `/api/p/{id}/suggest-categories` | 用默认问答模型生成分类候选；若已有待审建议，返回该建议 |
| POST | `/api/p/{id}/review-categories` | 传建议 `id` 和确认的 `categories` 数组，空数组表示跳过 |
| POST | `/api/import?name=<文件名>&translate=0\|1` | 请求体是 PDF 原始字节，请求头带 `X-Token`。返回 `{"id", "new", "queued"}`；已有同一 PDF 时 `new` 为 false |
| GET | `/api/p/{id}/part/paper` | `{"data": paper.json, "version": …}`：标题、段落原文和译文 |
| GET | `/api/p/{id}/part/reader` | `{"data": reader.json, "version": …}`：划线、批注、整篇心得 |
| GET | `/api/p/{id}/part/discussion` | `{"data": discussion.json, "version": …}`：保存到页边的 AI 回答 |
| GET | `/api/p/{id}/visual-regions?page=<页码>` | `{"regions": [{"kind": "figure"\|"table"\|"formula", "num", "box"}]}`：原版 PDF 这一页上按题注和公式编号找出的图、表、公式范围，`box` 是相对页面的 `[x0, y0, x1, y1]`（0–1）；结果缓存在 `extract/page-NNN.visual.json` |
| GET | `/api/p/{id}/pdf-nav` | `{"outline": [{"title", "level", "page", "top"}], "links": {"页码": [{"rect": [l, t, w, h], "url"} 或 {"rect", "page", "top"}]}, "figures": {"fig": {"编号": 页码}, "tab": {...}}, "sections": {"2.1": [页码, top]}}`：直接读 PDF 时用。PDF 自带的书签、页上的链接（网址只保留 http、https、mailto）、按题注找到的图表所在页、带编号的书签对应的节；位置都是相对页面左上角的比例。书签和链接缓存在 `extract/pdf-nav.json` |
| GET | `/api/p/{id}/smart-marks` | AI 划重点的进度和建议（smart-marks.json，见 [data-format.md](data-format.md)），另附图例 `legend` |
| POST | `/api/p/{id}/smart-marks/start` | 开始划重点。可传 `pages`（`[起, 止]`，省略为全文）、`intensity`（`concise`、`standard`、`detailed`）、`focus`、`model`。在后台按段调用问答模型 |
| POST | `/api/p/{id}/smart-marks/stop` | 停止这一轮，已找到的建议保留 |
| POST | `/api/p/{id}/smart-marks/mark` | 传 `ids` 和 `status`（`accepted`、`rejected`、`pending`）记录处理结果；传 `clear: true` 清空建议 |
| POST | `/api/p/{id}/obsidian` | 传 `vault`（库的绝对路径）、`folder`（库里的文件夹，默认 `Yomiori`）、`markdown`（导出的笔记正文），写进库里这篇的笔记；只更新 `yomiori:managed` 标记之间的部分。返回 `path`、`relative`、`created`、`uri`。`check: true` 只返回记住的库和文件夹 |
| GET | `/read/{id}` | 阅读页，可加 `#段落id` 定位 |
| GET | `/open?sha256=<完整 SHA-256>&block=<段落 id>` | 按指纹打开论文；也可用 `id=<论文 id>`。找到就跳到阅读页，找不到回文献库 |

`/api/p/{id}/state` 是阅读页自己用的：会把论文标记成"打开过"、触发补图，外部工具读数据请用上面的 `part/*`。

写操作（POST）都要带 `X-Token` 请求头，值从 `/api/library` 取；token 每次启动都会变。

智能分类使用内部接口 `POST /api/library/similar`。传主论文 ID `focus` 和选填备注 `note`，立即返回后台任务 `id`。默认问答模型分批比较 AI 目录中其他论文的标题和摘要。有备注时按备注筛选。通过 `GET /api/library/similar` 取回任务状态与推荐的论文 ID。失败时可向启动接口追加 `retry`（原任务 ID）从进度断点继续。搜索结果可带 `suggested_folder`。旧结果可用 `POST /api/library/similar/recommend` 传任务 `id` 和已有分类 `folders` 请求推荐名称。确认时向 `POST /api/library/similar/file` 传任务 `id`、文件夹名称 `folder` 及勾选的推荐论文 ID 列表 `papers`，主论文自动计入，同一请求可以安全重试。向 `POST /api/library/similar/delete` 传 `id` 可删除该查找记录，并取消尚未完成的查找。

单篇核对原文的内部接口 `POST /api/p/{id}/match-category` 接受 `rule`。返回状态为 `match` 时附可核对的 `quote`、`page` 和可用的 `anchor`，其余状态为 `no_match`、`no_source` 或 `excluded`。

## 桌面版打开链接

桌面版（1.3.1 起）注册了 `yomiori://` 协议：

```
yomiori://open?sha256=<完整 SHA-256>&block=<段落 id>
yomiori://open?id=<论文 id>
```

点击后打开（或唤起）Yomiori 窗口并定位到该段落，参数含义同 `/open`。参数只接受字母、数字、`-`、`_`，其余内容会被忽略。没装桌面版时，用浏览器打开 `<url>/open?...` 效果相同。

## 数据格式

`part/*` 返回的 JSON 结构见 [data-format.md](data-format.md)。其中字段只会增加，不会改名或改含义；改了算不兼容，按上面的规则升 API 版本。

### 阅读字体与自动导入

`GET /api/fonts` 返回本机字体族名数组 `fonts`。文件夹的 `POST /api/migrate/scan` 返回 `watch`（未启用为 null）。`POST /api/migrate/watch` 接收绝对路径 `path`、布尔值 `enabled`，以及可选的 `link` 和 `keep_filename`。启用后会收取该目录已有和新增的完整 PDF，沿用普通分类；取消只停止监听。

### 发现论文（检索、每日更新、取文浏览器）

页面在 `/discover`。检索和每日更新查 OpenAlex（期刊、会议、arXiv）；OpenAlex 额度用完或连不上时改查 Crossref，结果里带 `notice`。OpenAlex key 读环境变量 `OPENALEX_API_KEY`，没有再读“每日更新”里保存的 key。

- `GET /api/discover/search?q=&page=&from=&to=&sort=relevance|date|cited&oa=1`：返回 `total`、`page`、`results`。每条有 `title`、`authors`、`venue`、`year`、`date`、`doi`、`arxiv`、`abstract`、`cited_by`、`pdf_url`、`landing`、`oa`，已在库中的带 `in_library`（论文 id）。
- `POST /api/discover/add {rec, category?}`：能下到 PDF 就入库，返回 `{id, new}`；下不到时在取文浏览器打开 `landing`，返回 `{needs_browser: true, browser: true}`。`browser: false` 只试下载。
- `POST /api/discover/open {rec}` 或 `{ref}`：在取文浏览器打开一条记录、一个 DOI 或链接；空 `ref` 只打开浏览器。
- `POST /api/p/<id>/find-pdf`：只有网页的条目（待补全文）在取文浏览器打开它的 DOI / arXiv / 网址页面，自动打开出版社标的全文链接（`citation_pdf_url`、ScienceDirect 的 pdfft 等）；截到这篇的 PDF 就按 `attach-pdf` 的规则补进这一条（分类、标签、星标、题录带过去，旧条目进回收站），`/api/discover/capture` 的 `recent` 里那一项带 `from`（原条目）和 `id`（PDF 条目）。
- `GET /api/discover/capture`：取文浏览器状态 `running`、`waiting`（还在等 PDF 的条数）、`recent`（最近截到的 PDF：`state` 为 adding / added / exists / error，入库后带 `id`）。
- `GET /api/discover/state`：主题、每天几点之后跑（`hour`）、`pending`（待取全文）、`log`、`running`，以及 `capture`。
- `POST /api/discover/topics {topics}`、`/settings {hour?, openalex_key?}`、`/run {topic?}`、`/dismiss {key}`。

取文浏览器是本机 Chrome / Edge 的独立窗口，配置目录在数据目录的 `capture-browser/`（登录状态留在这里，下载也落在这里的 `downloads/`）。在里面打开的 PDF 会原样显示，同时入库：元数据按打开的那条记录或 PDF 第一页的 DOI / arXiv 编号补全（题名、作者、出处、年份、DOI、摘要写进 `meta_override`），文献类型（期刊 / 会议 / 预印本 / 书）写进 `item.work_type`，主题的分类写进 `tags`，`item.found_by` 记来源。每日更新的状态在数据目录的 `discover/<文献库哈希>.json`。

### 自动加标签的规则

在文献库侧栏“标签”标题的齿轮里编辑，存在偏好 `library.rules`（`POST /api/prefs {library: {rules}}`）。每条规则 `{id, name, enabled, match: all|any, conditions: [{field, op, value}], labels}`：`field` 可以是 title、authors、venue、year、abstract、doi、kind（journal / conference / preprint / book）、source（search / daily / doi / capture / import）、category、label；`op` 可以是 contains、not_contains、is、is_not、empty、not_empty、gte、lte（年份）、regex。论文入库和第一次抽完题录后各跑一次，只加标签不删。`POST /api/rules/apply` 对已有论文跑一遍，返回 `{changed}`。
