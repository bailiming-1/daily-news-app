#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
云端每日早报生成器（双模式自动切换）：
- 模式 A（配置了 GEMINI_API_KEY）：使用官方 google-genai>=3.5.0 Interactions API + Google Search 联网检索，
  生成完整中文 7 大板块权威早报（含中国时政、高价值信息差与 GitHub 热门项目）。
- 模式 B（零 Key 免费模式，纯 Python stdlib）：无 GEMINI_API_KEY 或 --mode rss 时，
  自动抓取公开权威 RSS 与实时 GitHub Trending，零成本生成规范 Markdown 归档供 merge_briefings.py 融合。
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Tuple

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

BJT = timezone(timedelta(hours=8))
PROJECT_ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = "Mozilla/5.0 (compatible; AntigravityMuseDailyBot/1.0; +https://github.com)"

# 零 Key 模式公开权威 RSS 列表：(板块id, 展示名, URL, 最多取条数)
# 优先权威中文信源，海外英文信源与 GitHub 简介将自动翻译为简体中文
RSS_SOURCES: List[Tuple[str, str, str, int]] = [
    ("china-politics", "中国新闻网 (chinanews.com.cn)", "https://www.chinanews.com.cn/rss/importnews.xml", 3),
    ("china-politics", "人民网时政 (people.com.cn)", "http://www.people.com.cn/rss/politics.xml", 2),
    ("world-politics", "BBC 中文 (bbc.com)", "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml", 2),
    ("world-politics", "中国新闻网国际 (chinanews.com.cn)", "https://www.chinanews.com.cn/rss/world.xml", 2),
    ("world-politics", "NPR World (npr.org)", "https://feeds.npr.org/1004/rss.xml", 1),
    ("tech-ai", "36氪 (36kr.com)", "https://36kr.com/feed", 2),
    ("tech-ai", "TechCrunch (techcrunch.com)", "https://techcrunch.com/feed/", 2),
    ("tech-ai", "The Verge (theverge.com)", "https://www.theverge.com/rss/index.xml", 1),
    ("finance", "中国新闻网财经 (chinanews.com.cn)", "https://www.chinanews.com.cn/rss/finance.xml", 2),
    ("finance", "BBC 商业 (bbc.co.uk)", "https://feeds.bbci.co.uk/news/business/rss.xml", 2),
    ("finance", "CNBC 全球财经 (cnbc.com)", "https://www.cnbc.com/id/100727362/device/rss/rss.html", 1),
    ("science-society", "Nature (nature.com)", "https://www.nature.com/nature.rss", 2),
    ("science-society", "ScienceDaily (sciencedaily.com)", "https://www.sciencedaily.com/rss/top/science.xml", 2),
]

SECTION_HEADERS = [
    ("china-politics", "## 🇨🇳 中国时政"),
    ("world-politics", "## 🌍 国际时政"),
    ("tech-ai", "## 🤖 科技与 AI"),
    ("finance", "## 💹 财经与商业"),
    ("science-society", "## 🔬 科学 / 社会 / 综合热点"),
]


def today_bjt() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d")


def fetch_url_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/html, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")


def clean_html_text(raw: str, max_len: int = 180) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip(" ,.;，。；") + "…"
    return text


def needs_chinese_translation(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", s))
    latin_count = len(re.findall(r"[A-Za-z]", s))
    if latin_count < 6:
        return False
    return cjk_count == 0 or (cjk_count / max(1, cjk_count + latin_count)) < 0.15


TRAD_HINT_CHARS = set("國們這來說時對會為與發經過後還開關點個區號體學實當應從業識變邊歷們灣華東車長門問見現網際義聯絡專電視廣傳報導資產戰爭醫藥稅務離託錢")


def looks_traditional(text: str) -> bool:
    s = text or ""
    return sum(1 for ch in s if ch in TRAD_HINT_CHARS) >= 2


def translate_to_zh(text: str) -> str:
    s = (text or "").strip()
    is_trad = looks_traditional(s)
    if not is_trad and not needs_chinese_translation(s):
        return s
    try:
        q = urllib.parse.quote(s[:900])
        src = "zh-TW" if is_trad else "auto"
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={src}&tl=zh-CN&dt=t&q={q}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        translated = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0]).strip()
        return translated or s
    except Exception:
        return s


def parse_rss_or_atom(xml_text: str, limit: int) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    # 清理常见非法控制字符
    xml_clean = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", xml_text)
    # 修复未转义的 & 符号（如 36氪 等源），避免 XML 解析失败
    xml_clean = re.sub(r"&(?!(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);)", "&amp;", xml_clean)
    root = ET.fromstring(xml_clean)

    def local_tag(tag: str) -> str:
        return tag.split("}", 1)[-1].lower()

    # RSS 2.0 / RDF <item>
    for el in root.iter():
        if local_tag(el.tag) == "item":
            title = ""
            link = ""
            desc = ""
            for child in el:
                ct = local_tag(child.tag)
                if ct == "title" and not title:
                    title = clean_html_text(child.text or "", max_len=120)
                elif ct == "link" and not link:
                    link = (child.text or "").strip()
                elif ct in ("description", "summary", "encoded") and not desc:
                    desc = clean_html_text(child.text or "", max_len=190)
            if title:
                items.append({"title": title, "link": link, "summary": desc or title})
            if len(items) >= limit:
                return items

    # Atom <entry>
    for el in root.iter():
        if local_tag(el.tag) == "entry":
            title = ""
            link = ""
            desc = ""
            for child in el:
                ct = local_tag(child.tag)
                if ct == "title" and not title:
                    title = clean_html_text(child.text or "", max_len=120)
                elif ct == "link" and not link:
                    href = child.attrib.get("href", "").strip()
                    rel = child.attrib.get("rel", "alternate")
                    if href and rel in ("alternate", ""):
                        link = href
                elif ct in ("summary", "content") and not desc:
                    desc = clean_html_text(child.text or "", max_len=190)
            if title:
                items.append({"title": title, "link": link, "summary": desc or title})
            if len(items) >= limit:
                return items

    return items


def fetch_github_trending(limit: int = 8) -> List[Dict[str, str]]:
    url = "https://github.com/trending?since=daily"
    html_text = fetch_url_text(url, timeout=15)
    articles = re.findall(r"<article\b[^>]*class=\"Box-row\"[^>]*>(.*?)</article>", html_text, flags=re.S)
    repos: List[Dict[str, str]] = []

    for art in articles:
        href_m = re.search(
            r"<h2[^>]*>.*?<a[^>]*href=\"/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\"[^>]*>",
            art,
            flags=re.S,
        )
        if not href_m:
            continue
        repo = href_m.group(1).strip()

        desc_m = re.search(r"<p\b[^>]*>(.*?)</p>", art, flags=re.S)
        raw_desc = clean_html_text(desc_m.group(1), max_len=180) if desc_m else "GitHub 今日热门开源项目。"
        desc = translate_to_zh(raw_desc)

        lang_m = re.search(r"itemprop=\"programmingLanguage\"[^>]*>(.*?)</span>", art, flags=re.S)
        lang = clean_html_text(lang_m.group(1), max_len=30) if lang_m else "开源项目"

        today_m = re.search(r"([\d,]+)\s+stars\s+today", art, flags=re.I)
        stars_today_int = int(today_m.group(1).replace(",", "")) if today_m else 0
        stars_today_str = f"今日 +{today_m.group(1)} Stars" if today_m else "今日热门"

        repos.append(
            {
                "repo": repo,
                "url": f"https://github.com/{repo}",
                "badge": f"{lang}｜{stars_today_str}",
                "summary": desc,
                "stars_today": str(stars_today_int),
            }
        )

    repos.sort(key=lambda r: int(r["stars_today"]), reverse=True)
    return repos[:limit]


def generate_via_rss(date_str: str) -> str:
    buckets: Dict[str, List[Dict[str, str]]] = {cid: [] for cid, _ in SECTION_HEADERS}
    seen_titles = set()

    for cid, source_label, rss_url, max_n in RSS_SOURCES:
        if len(buckets[cid]) >= 3:
            continue
        try:
            xml_text = fetch_url_text(rss_url, timeout=10)
            parsed = parse_rss_or_atom(xml_text, limit=max_n)
            for item in parsed:
                t_key = item["title"].lower()
                if t_key in seen_titles:
                    continue
                seen_titles.add(t_key)
                item["title"] = translate_to_zh(item["title"])
                item["summary"] = translate_to_zh(item["summary"])
                item["source_label"] = source_label
                buckets[cid].append(item)
                if len(buckets[cid]) >= 3:
                    break
            print(f"[RSS OK] {source_label}: +{len(parsed)} 条", flush=True)
        except Exception as exc:
            print(f"[RSS SKIP] {source_label}: {exc}", flush=True)

    github_repos: List[Dict[str, str]] = []
    try:
        github_repos = fetch_github_trending(limit=8)
        print(f"[GH OK] GitHub Trending: +{len(github_repos)} 个项目", flush=True)
    except Exception as exc:
        print(f"[GH SKIP] GitHub Trending 抓取失败: {exc}", flush=True)

    lines: List[str] = [
        f"# 每日权威早报与 GitHub 热点 | {date_str}",
        "",
        "> 零 Key 云端直采版（公开权威 RSS + 实时 GitHub Trending，北京时间 `Asia/Shanghai`）｜配置免费的 `GEMINI_API_KEY` 后可自动升级为全中文 AI 深度提炼与「高价值信息差」分析。",
        "",
        "---",
        "",
    ]

    for cid, heading in SECTION_HEADERS:
        sec_items = buckets[cid]
        if not sec_items:
            continue
        lines.append(heading)
        lines.append("")
        for idx, it in enumerate(sec_items, 1):
            lines.append(f"{idx}. **{it['title']}**")
            lines.append(f"   {it['summary']}")
            if it.get("link"):
                lines.append(f"   * 权威出处：[{it['source_label']}]({it['link']})")
            else:
                lines.append(f"   * 权威出处：{it['source_label']}")
            lines.append("")
        lines.append("---")
        lines.append("")

    if github_repos:
        lines.append("## 🔥 GitHub 热门项目精选（按今日新增 Stars 由高到低排序）")
        lines.append("")
        for idx, repo in enumerate(github_repos, 1):
            lines.append(f"{idx}. **[{repo['repo']}]({repo['url']})**（{repo['badge']}）")
            lines.append(f"   {repo['summary']}")
            lines.append("")

    return "\n".join(lines).strip() + "\n"


def generate_via_gemini(date_str: str) -> str:
    from google import genai

    model = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
    prompt = f"""请以今天（北京时间 {date_str}，Asia/Shanghai）为基准，使用 Google Search 实时检索过去 24 小时全球与中国权威主流资讯，生成一份结构严谨的「每日权威早报与 GitHub 热点」中文 Markdown 日报。

### 必须严格遵守的格式与反幻觉要求
1. 顶部标题固定为：`# 每日权威早报与 GitHub 热点 | {date_str}`
2. 必须包含以下 7 个二级标题板块（顺序与名称保持一致）：
   - `## 🇨🇳 中国时政`（2–3 条，仅采信新华社、人民网、央视新闻、中国政府网、财政部/各部委官网等权威官媒/官方发布）
   - `## 🌍 国际时政`（2–3 条，仅采信 Reuters、BBC、AP、Al Jazeera、新华社国际等权威媒体）
   - `## 🤖 科技与 AI`（2–3 条，仅采信 TechCrunch、The Verge、Ars Technica、官方博客等一手与权威科技信源）
   - `## 💹 财经与商业`（2–3 条，仅采信 Bloomberg、FT、WSJ、财新、第一财经等权威财经媒体）
   - `## 🔬 科学 / 社会 / 综合热点`（1–2 条，采信 Nature、Science、NASA 或主流媒体重要报道）
   - `## 💡 你可能不知道的高价值信息（信息差精选）`（2–3 条，筛选常规中文热搜容易忽略但极具前瞻价值的国际权威报告、标准/法规变更或科研/开源突破；每条必须附 `* **为什么值得关注**：...`）
   - `## 🔥 GitHub 热门项目精选（按关注度由高到低排序）`（5–7 个当日/近期 GitHub Trending 热门开源仓库，严格按格式 `1. **[owner/repo](https://github.com/owner/repo)**（定位标签）` + 下一行 1–2 句中文亮点介绍）
3. 普通新闻条目的格式必须严格如下：
   ```markdown
   1. **新闻标题**
      1–2 句精炼核心摘要。
      * 权威出处：媒体名称（`官网域名`）
   ```
   （信息差精选板块在 `* 权威出处：` 前多加一行 `* **为什么值得关注**：一句话说明`。）
4. **全中文强制要求**：所有板块的新闻标题、摘要、点评以及 GitHub 热门项目简介必须 **100% 使用自然流畅的简体中文**（仅保留 GitHub 仓库名 `owner/repo`、机构缩写和英文专有名词，禁止出现整句英文标题或英文段落）。
5. **严禁**输出任何 `vertexaisearch.cloud.google.com/grounding-api-redirect/` 超长跳转中转链接；严禁编造 URL 或 Star 数字；总字数控制在 2,200–3,200 字，直接输出 Markdown 正文，不要包裹在额外代码块里。"""

    client = genai.Client()
    interaction = client.interactions.create(
        model=model,
        input=prompt,
        tools=[{"type": "google_search"}],
    )
    text = (interaction.output_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:markdown|md)?\s*\n", "", text)
        text = re.sub(r"\n```\s*$", "", text).strip()
    if "## " not in text or len(text) < 400:
        raise RuntimeError(f"Gemini 输出内容过短或缺少板块结构（len={len(text)}）")
    return text + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="云端每日早报生成器（Gemini / 零 Key RSS 双模式）")
    parser.add_argument("--date", default=today_bjt(), help="目标日期 YYYY-MM-DD（默认今日北京时间）")
    parser.add_argument(
        "--out-dir",
        default=str(PROJECT_ROOT / "archive"),
        help="Markdown 归档输出目录（默认 archive/）",
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "gemini", "rss"),
        default="auto",
        help="生成模式：auto（有 GEMINI_API_KEY 用 Gemini，否则自动零 Key RSS）| gemini | rss",
    )
    parser.add_argument("--force", action="store_true", help="即使当日归档已存在也强制重新生成")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{args.date}.md"

    if target.is_file() and not args.force:
        print(f"[SKIP] 当日早报归档已存在：{target}（如需重生成请传 --force）", flush=True)
        return 0

    has_gemini_key = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    md_text = ""

    if args.mode == "gemini" or (args.mode == "auto" and has_gemini_key):
        print(f"[INFO] 使用 Gemini Interactions API + Google Search 生成 {args.date} 早报...", flush=True)
        try:
            md_text = generate_via_gemini(args.date)
        except Exception as exc:
            if args.mode == "gemini":
                print(f"[ERROR] Gemini 生成失败: {exc}", file=sys.stderr, flush=True)
                return 1
            print(f"[WARN] Gemini 调用失败（{exc}），自动降级至零 Key RSS + GitHub Trending 模式...", flush=True)
            md_text = generate_via_rss(args.date)
    else:
        print(
            f"[INFO] 未配置 GEMINI_API_KEY，启用零 Key 免费模式（公开权威 RSS + 实时 GitHub Trending）生成 {args.date} 早报...",
            flush=True,
        )
        md_text = generate_via_rss(args.date)

    target.write_text(md_text, encoding="utf-8")
    print(f"[OK] 已生成当日早报归档：{target}（{len(md_text)} 字符）", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
