#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日权威早报与 Muse 简报双源融合引擎（纯 Python 标准库）

功能：
1. 精准解析反重力每日归档 Markdown（如 daily-news-wechat/archive/YYYY-MM-DD.md）的全部 7 大板块与条目；
2. 兼容解析 inbox/muse/YYYY-MM-DD.{md,txt,json} 中的 Muse 简报（编号/无序列表、Markdown 分段、纯文本多行、JSON）；
3. 基于中英文双字/三字词元（CJK bigrams/trigrams）与专有实体重合度实现双源去重与「🔥 双源共振」融合；
4. 输出严格对齐前端数据契约的 public/data/briefings/<YYYY-MM-DD>.json 与 public/data/index.json；
5. 提供 --date 与 --self-test（临时目录运行，绝不污染正式数据）。
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# 强制标准输出使用 UTF-8，避免 Windows GBK 控制台打印 Emoji 报错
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
_LOCAL_ARCHIVE_DIR = PROJECT_ROOT / "archive"
_LEGACY_WIN_ARCHIVE_DIR = Path(
    r"C:\Users\888\.gemini\antigravity\scratch\daily-news-wechat\archive"
)


def _resolve_default_agy_dir() -> Path:
    env_dir = os.environ.get("AGY_ARCHIVE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if _LOCAL_ARCHIVE_DIR.is_dir() and any(_LOCAL_ARCHIVE_DIR.glob("*.md")):
        return _LOCAL_ARCHIVE_DIR
    if _LEGACY_WIN_ARCHIVE_DIR.is_dir():
        return _LEGACY_WIN_ARCHIVE_DIR
    return _LOCAL_ARCHIVE_DIR


DEFAULT_AGY_ARCHIVE_DIR = _resolve_default_agy_dir()
DEFAULT_MUSE_INBOX_DIR = PROJECT_ROOT / "inbox" / "muse"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "public" / "data"

ORIGIN_LABELS = {
    "resonance": "🔥 双源共振",
    "antigravity": "🛰️ 反重力精选",
    "muse": "🌟 Muse 推荐",
}

SECTIONS_META: List[Dict[str, str]] = [
    {"id": "china-politics", "icon": "🇨🇳", "label": "中国时政", "layout": "news"},
    {"id": "world-politics", "icon": "🌍", "label": "国际时政", "layout": "news"},
    {"id": "tech-ai", "icon": "🤖", "label": "科技与 AI", "layout": "news"},
    {"id": "finance", "icon": "💹", "label": "财经与商业", "layout": "news"},
    {"id": "science-society", "icon": "🔬", "label": "科学 / 社会热点", "layout": "news"},
    {"id": "alpha-radar", "icon": "💡", "label": "高价值信息差", "layout": "news"},
    {"id": "github-trending", "icon": "🔥", "label": "GitHub 热门项目", "layout": "github"},
    {"id": "muse-picks", "icon": "🌟", "label": "Muse 独家精选", "layout": "news"},
]

SECTION_MAP: Dict[str, Dict[str, str]] = {s["id"]: s for s in SECTIONS_META}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
URL_RE = re.compile(r"https?://[^\s\)\]>\"'，。；、]+")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s\)]+)\)")
GITHUB_REPO_URL_RE = re.compile(r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:[/#?]|$)")
BACKTICK_DOMAIN_RE = re.compile(r"`([a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s`]*)?)`")

# 英文/数字低信息量泛词（不作为强专有实体）
GENERIC_EN_TOKENS: Set[str] = {
    "ai", "the", "and", "for", "with", "from", "that", "this", "into", "over",
    "new", "top", "hot", "news", "daily", "report", "update", "launch", "model",
    "models", "agent", "agents", "code", "open", "source", "github", "http",
    "https", "www", "com", "org", "net", "gov", "edu", "cn", "io", "app",
    "2024", "2025", "2026", "10", "11", "12", "24", "25",
}

# 中文高频虚词/新闻套话（仅在计算双字词元重合时降噪）
STOP_CJK_BIGRAMS: Set[str] = {
    "表示", "强调", "指出", "发布", "宣布", "显示", "报道", "消息", "今日",
    "最新", "近期", "方面", "有关", "相关", "工作", "会议", "进行", "推进",
    "发展", "全球", "国际", "国内", "市场", "公司", "企业", "行业", "平台",
    "系统", "技术", "产品", "服务", "用户", "数据", "安全", "风险", "问题",
    "影响", "关注", "值得", "出现", "部分", "内部", "持续", "进一步", "同步",
}

# 分类关键词规则（用于 Muse 简报自动归类）
CATEGORY_KEYWORDS: Dict[str, List[Tuple[str, int]]] = {
    "github-trending": [
        ("github.com/", 6), ("github", 4), ("开源项目", 4), ("开源仓库", 4),
        ("trending", 3), ("trendshift", 3), ("星标", 3), ("cli工具", 2),
        ("开源工具", 3), ("开源框架", 3), ("rust编写", 2), ("分布式文件系统", 2),
    ],
    "alpha-radar": [
        ("信息差", 5), ("高价值信息", 5), ("出口管制", 4), ("黑粉", 4),
        ("black mass", 4), ("废旧锂电池", 4), ("幻觉引用", 4), ("幽灵参考文献", 4),
        ("carf", 4), ("oecd", 3), ("crs", 3), ("跨境税务", 3), ("合规边界", 3),
        ("贸易合规", 3), ("bis季报", 4), ("bis 12月", 4), ("供应链合规", 3),
    ],
    "china-politics": [
        ("中共中央", 5), ("政治局", 5), ("民主生活会", 5), ("国务院", 4),
        ("全国财政工作会议", 5), ("财政政策", 3), ("财政部", 4), ("中办", 4),
        ("国办", 4), ("发改委", 4), ("工信部", 4), ("十五五", 4), ("两节", 3),
        ("保供稳价", 4), ("粮食和物资储备", 4), ("大国粮仓", 4), ("元旦春节", 3),
        ("从严治党", 4), ("新华社", 2), ("人民网", 2), ("外交部", 3), ("全国人大", 4),
        ("政协", 3), ("国常会", 4), ("中国时政", 5),
    ],
    "world-politics": [
        ("苏丹", 4), ("埃塞俄比亚", 4), ("加达里夫", 4), ("快速支援部队", 4),
        ("rsf", 3), ("东非", 3), ("俄乌", 4), ("中东", 3), ("联合国", 3),
        ("北约", 3), ("白宫", 3), ("特朗普", 3), ("欧盟", 3), ("欧洲议会", 3),
        ("地缘", 3), ("边境", 3), ("武装交火", 4), ("外交", 2), ("关税", 3),
        ("制裁", 3), ("以色列", 3), ("伊朗", 3), ("日本政府", 3), ("韩国政局", 3),
        ("国际时政", 5), ("全球地缘", 3),
    ],
    "tech-ai": [
        ("openai", 4), ("anthropic", 4), ("claude", 4), ("gemini", 4),
        ("deepseek", 3), ("devin", 4), ("cognition", 3), ("ai agent", 4),
        ("智能体", 3), ("大模型", 3), ("llm", 3), ("人工智能", 3), ("自我保存", 4),
        ("palo alto", 4), ("terra security", 4), ("网络攻击", 3), ("渗透测试", 3),
        ("英伟达", 3), ("nvidia", 3), ("算力芯片", 3), ("半导体", 2), ("光刻机", 3),
        ("编程代理", 3), ("编码代理", 3), ("pull request", 3), ("科技与", 4),
        ("自动驾驶", 3), ("人形机器人", 3), ("苹果", 2), ("谷歌", 2), ("微软", 2),
    ],
    "finance": [
        ("央行", 4), ("货币政策", 4), ("适度宽松", 4), ("流动性", 3),
        ("首席经济学家", 4), ("信心指数", 3), ("银行理财", 4), ("破净", 4),
        ("债市", 3), ("利率", 3), ("降息", 3), ("加息", 3), ("a股", 3),
        ("美股", 3), ("港股", 3), ("股指", 3), ("纳斯达克", 3), ("标普", 3),
        ("财报", 3), ("营收", 3), ("ipo", 3), ("并购", 3), ("融资", 2),
        ("通胀", 3), ("再通胀", 3), ("企业债", 3), ("财经", 4), ("商业", 2),
        ("黄金价格", 3), ("原油", 3), ("比特币", 3), ("加密资产", 2),
    ],
    "science-society": [
        ("北京谱仪", 5), ("besiii", 5), ("胶球", 5), ("glueball", 5),
        ("粒子物理", 4), ("亚原子粒子", 4), ("旅行者 1 号", 5), ("旅行者1号", 5),
        ("voyager", 5), ("nasa", 4), ("星际空间", 4), ("探测器", 3),
        ("航天", 3), ("诺贝尔", 3), ("《nature》", 3), ("nature", 2), ("science", 2),
        ("康奈尔大学", 3), ("医学", 3), ("临床试验", 3), ("基因编辑", 3),
        ("量子计算", 3), ("天文", 3), ("考古", 3), ("气候变化", 3), ("地震", 3),
        ("科研", 2), ("科学", 2), ("社会热点", 4),
    ],
}


def now_bjt_iso() -> str:
    return datetime.now(BJT).replace(microsecond=0).isoformat()


def strip_md_inline(text: str) -> str:
    """清理常见 Markdown 行内标记，保留可读纯文本。"""
    if not text:
        return ""
    # [label](url) -> label
    s = MD_LINK_RE.sub(r"\1", text)
    # **bold** / __bold__
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    # `code`
    s = re.sub(r"`([^`]+)`", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def map_heading_to_category(heading: str) -> Optional[str]:
    h = heading.strip().lower()
    if not h:
        return None
    if "github" in h or "开源项目" in h or "🔥" in h:
        return "github-trending"
    if "中国时政" in h or "国内时政" in h or "国内要闻" in h or "🇨🇳" in h:
        return "china-politics"
    if "国际时政" in h or "国际要闻" in h or "全球时政" in h or "🌍" in h:
        return "world-politics"
    if "科技" in h or "ai" in h or "人工智能" in h or "🤖" in h:
        return "tech-ai"
    if "财经" in h or "商业" in h or "金融" in h or "经济" in h or "💹" in h:
        return "finance"
    if "科学" in h or "社会" in h or "综合热点" in h or "🔬" in h:
        return "science-society"
    if "信息差" in h or "高价值" in h or "alpha" in h or "💡" in h:
        return "alpha-radar"
    if "muse" in h or "独家" in h or "精选" in h or "🌟" in h:
        return "muse-picks"
    return None


def extract_url_from_source(raw_source: str) -> str:
    m = URL_RE.search(raw_source)
    if m:
        return m.group(0).rstrip(".,;)")
    dm = BACKTICK_DOMAIN_RE.search(raw_source)
    if dm:
        domain = dm.group(1).strip()
        if not domain.startswith(("http://", "https://")):
            return f"https://{domain}"
        return domain
    return ""


def parse_antigravity_md(content: str, date_str: str) -> Tuple[str, Dict[str, List[Dict[str, Any]]]]:
    """精准解析反重力每日归档 Markdown，提取标题与全部 7 大板块条目。"""
    title = "每日权威早报与 GitHub 热点"
    sections_items: Dict[str, List[Dict[str, Any]]] = {
        s["id"]: [] for s in SECTIONS_META if s["id"] != "muse-picks"
    }

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    # 顶层标题
    for line in lines:
        m = re.match(r"^#\s+(.+)$", line.strip())
        if m:
            raw_t = m.group(1).strip()
            raw_t = re.sub(r"\s*[|｜]\s*\d{4}-\d{2}-\d{2}\s*$", "", raw_t).strip()
            if raw_t:
                title = strip_md_inline(raw_t)
            break

    # 按二级标题切分板块
    current_cat: Optional[str] = None
    section_blocks: Dict[str, List[str]] = {}
    for line in lines:
        hm = re.match(r"^##\s+(.+)$", line.strip())
        if hm:
            current_cat = map_heading_to_category(hm.group(1))
            if current_cat and current_cat not in section_blocks:
                section_blocks[current_cat] = []
            continue
        if current_cat:
            section_blocks[current_cat].append(line)

    item_num_re = re.compile(r"^\s*(\d+)\.\s+(.+)$")

    for cat_id, block_lines in section_blocks.items():
        if cat_id not in sections_items:
            continue

        # 按编号条目分组
        raw_entries: List[Tuple[int, str, List[str]]] = []
        cur_num: Optional[int] = None
        cur_head: str = ""
        cur_body: List[str] = []

        for raw_line in block_lines:
            stripped = raw_line.strip()
            if stripped == "---":
                continue
            if cur_num is None and (not stripped or stripped.startswith(">")):
                continue
            nm = item_num_re.match(raw_line)
            if nm and not raw_line.startswith("   "):
                if cur_num is not None:
                    raw_entries.append((cur_num, cur_head, cur_body))
                cur_num = int(nm.group(1))
                cur_head = nm.group(2).strip()
                cur_body = []
            elif cur_num is not None:
                if stripped:
                    cur_body.append(stripped)

        if cur_num is not None:
            raw_entries.append((cur_num, cur_head, cur_body))

        is_github = SECTION_MAP[cat_id]["layout"] == "github"

        for idx, (num, head, body_lines) in enumerate(raw_entries, start=1):
            why_matters = ""
            source_name = ""
            url = ""
            summary_parts: List[str] = []

            for b_line in body_lines:
                wm = re.match(
                    r"^[\*\-•]\s*(?:\*\*)?为什么值得关注(?:\*\*)?\s*[：:]\s*(.+)$",
                    b_line,
                )
                if wm:
                    why_matters = strip_md_inline(wm.group(1))
                    continue
                sm = re.match(
                    r"^[\*\-•]\s*(?:\*\*)?(?:权威)?出处(?:\*\*)?\s*[：:]\s*(.+)$",
                    b_line,
                )
                if sm:
                    raw_src = sm.group(1).strip()
                    source_name = strip_md_inline(raw_src)
                    if not url:
                        url = extract_url_from_source(raw_src)
                    continue
                summary_parts.append(strip_md_inline(b_line))

            summary = " ".join(p for p in summary_parts if p).strip()

            if is_github:
                repo = ""
                badge = ""
                link_m = MD_LINK_RE.search(head)
                if link_m:
                    repo = strip_md_inline(link_m.group(1))
                    url = link_m.group(2).strip()
                    after_link = head[link_m.end():].strip()
                    after_link = re.sub(r"^\*\*\s*", "", after_link)
                    bm = re.search(r"[（(](.+?)[）)]", after_link)
                    if bm:
                        badge = strip_md_inline(bm.group(1))
                    elif after_link:
                        badge = strip_md_inline(after_link.strip("—-：: "))
                else:
                    clean_head = strip_md_inline(head)
                    bm = re.search(r"[（(](.+?)[）)]", clean_head)
                    if bm:
                        badge = bm.group(1).strip()
                        repo = clean_head[:bm.start()].strip()
                    else:
                        repo = clean_head
                    if not url and "/" in repo:
                        url = f"https://github.com/{repo}"

                item_title = repo or strip_md_inline(head)
                item: Dict[str, Any] = {
                    "id": f"{date_str}-{cat_id}-{idx}",
                    "title": item_title,
                    "summary": summary,
                    "why_matters": why_matters,
                    "source_name": source_name or "GitHub Trending",
                    "url": url,
                    "origin": "antigravity",
                    "origin_label": ORIGIN_LABELS["antigravity"],
                    "muse_note": "",
                    "rank": num,
                    "repo": repo or item_title,
                    "badge": badge,
                }
            else:
                head_link = MD_LINK_RE.search(head)
                if head_link and not url:
                    url = head_link.group(2).strip()
                item_title = strip_md_inline(head)
                item = {
                    "id": f"{date_str}-{cat_id}-{idx}",
                    "title": item_title,
                    "summary": summary,
                    "why_matters": why_matters,
                    "source_name": source_name,
                    "url": url,
                    "origin": "antigravity",
                    "origin_label": ORIGIN_LABELS["antigravity"],
                    "muse_note": "",
                }

            sections_items[cat_id].append(item)

    return title, sections_items


def _split_title_summary_inline(text: str) -> Tuple[str, str]:
    """尝试将单行 Muse 文本合理拆分为 (title, summary)。"""
    clean = text.strip()
    if not clean:
        return "", ""

    # 优先处理 **标题** 其余正文 格式
    bold_m = re.match(r"^\*\*(.+?)\*\*\s*(?:[：:\-—|｜]\s*)?(.*)$", clean)
    if bold_m:
        t = strip_md_inline(bold_m.group(1))
        rest = strip_md_inline(bold_m.group(2))
        return t, rest

    # 保护 URL 不被冒号误切
    stripped = strip_md_inline(clean)
    # 中文冒号 / 破折号 / 竖线分隔
    for sep_pat in [r"\s*[：]\s*", r"\s*——\s*", r"\s+-\s+", r"\s*[|｜]\s*"]:
        parts = re.split(sep_pat, stripped, maxsplit=1)
        if len(parts) == 2:
            left, right = parts[0].strip(), parts[1].strip()
            if 4 <= len(left) <= 60 and len(right) >= 8:
                return left, right

    return stripped, ""


def _extract_url_and_clean(text: str) -> Tuple[str, str]:
    """提取首个 URL 并返回清理掉裸 URL 后的文本。"""
    url = ""
    md_m = MD_LINK_RE.search(text)
    if md_m:
        url = md_m.group(2).strip()
        text = MD_LINK_RE.sub(r"\1", text)
    else:
        u_m = URL_RE.search(text)
        if u_m:
            url = u_m.group(0).rstrip(".,;)>】」")
            text = (text[:u_m.start()] + text[u_m.end():]).strip()
            text = re.sub(r"\(\s*\)|（\s*）", "", text).strip()
    return url, text


def parse_muse_content(content: str, ext: str = ".md") -> List[Dict[str, Any]]:
    """解析 Muse 简报（支持 JSON、Markdown 列表/分段、纯文本多行）。"""
    raw = content.strip()
    if not raw:
        return []

    ext_low = ext.lower()
    if ext_low == ".json" or (raw.startswith("[") or raw.startswith("{")):
        try:
            data = json.loads(raw)
            arr = data if isinstance(data, list) else data.get("items", [])
            if isinstance(arr, list):
                parsed_json: List[Dict[str, Any]] = []
                for obj in arr:
                    if isinstance(obj, str):
                        url, cleaned = _extract_url_and_clean(obj)
                        t, s = _split_title_summary_inline(cleaned)
                        if t:
                            parsed_json.append(
                                {
                                    "title": t,
                                    "summary": s,
                                    "why_matters": "",
                                    "source_name": "Muse 每日简报",
                                    "url": url,
                                    "section_hint": "",
                                    "raw_text": strip_md_inline(cleaned),
                                }
                            )
                    elif isinstance(obj, dict):
                        t = strip_md_inline(
                            str(obj.get("title") or obj.get("headline") or obj.get("name") or "")
                        )
                        s = strip_md_inline(
                            str(
                                obj.get("summary")
                                or obj.get("description")
                                or obj.get("desc")
                                or obj.get("content")
                                or ""
                            )
                        )
                        u = str(obj.get("url") or obj.get("link") or "").strip()
                        if not t and s:
                            t, s = _split_title_summary_inline(s)
                        if not t:
                            continue
                        parsed_json.append(
                            {
                                "title": t,
                                "summary": s,
                                "why_matters": strip_md_inline(str(obj.get("why_matters") or "")),
                                "source_name": strip_md_inline(
                                    str(obj.get("source_name") or obj.get("source") or "Muse 每日简报")
                                ),
                                "url": u,
                                "section_hint": str(obj.get("category") or obj.get("section") or ""),
                                "raw_text": f"{t}：{s}" if s else t,
                            }
                        )
                return parsed_json
        except json.JSONDecodeError:
            pass

    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    # 判断是否包含显式列表结构（编号或无序符号）
    list_item_re = re.compile(
        r"^\s*(?:(?:\d+[\.\、\)]|\(\d+\)|（\d+）)|[\-\*\•\▪\◦\▸\🔹\🔸\✅\⚡])\s+(.+)$"
    )
    heading_re = re.compile(r"^\s*#{2,4}\s+(.+)$")
    bracket_heading_re = re.compile(r"^\s*[【\[]([^】\]]{2,20})[】\]]\s*$")
    ignore_meta_re = re.compile(
        r"^(?:#\s+.*|---+|\*{3,}|>.*|早安.*|你好.*|以下(?:是|为).*简报.*)$"
    )

    has_list_items = any(list_item_re.match(ln) for ln in lines)

    entries: List[Dict[str, Any]] = []
    section_hint = ""

    if has_list_items:
        cur_lines: List[str] = []
        cur_hint = ""

        def flush_current() -> None:
            if not cur_lines:
                return
            first = cur_lines[0]
            rest_lines = cur_lines[1:]
            url, first_clean = _extract_url_and_clean(first)
            extra_summary: List[str] = []
            why_matters = ""
            source_name = ""

            for rl in rest_lines:
                u2, rl_clean = _extract_url_and_clean(rl)
                if u2 and not url:
                    url = u2
                wm = re.match(r"^(?:[\*\-•]\s*)?(?:为什么值得关注|点评|解读)[：:]\s*(.+)$", rl_clean)
                if wm:
                    why_matters = strip_md_inline(wm.group(1))
                    continue
                sm = re.match(r"^(?:[\*\-•]\s*)?(?:权威)?(?:出处|来源)[：:]\s*(.+)$", rl_clean)
                if sm:
                    source_name = strip_md_inline(sm.group(1))
                    if not url:
                        url = extract_url_from_source(rl)
                    continue
                if rl_clean:
                    extra_summary.append(strip_md_inline(rl_clean))

            t, inline_sum = _split_title_summary_inline(first_clean)
            if not t:
                return
            summary_all = " ".join(x for x in [inline_sum] + extra_summary if x).strip()
            raw_text = f"{t}：{summary_all}" if summary_all else t
            entries.append(
                {
                    "title": t,
                    "summary": summary_all,
                    "why_matters": why_matters,
                    "source_name": source_name or "Muse 每日简报",
                    "url": url,
                    "section_hint": cur_hint,
                    "raw_text": raw_text,
                }
            )

        for ln in lines:
            st = ln.strip()
            if not st:
                continue
            hm = heading_re.match(ln)
            if hm:
                flush_current()
                cur_lines = []
                section_hint = strip_md_inline(hm.group(1))
                continue
            bm = bracket_heading_re.match(ln)
            if bm:
                flush_current()
                cur_lines = []
                section_hint = strip_md_inline(bm.group(1))
                continue
            if ignore_meta_re.match(st):
                continue

            lm = list_item_re.match(ln)
            # 区分嵌套子项（如缩进的 `* 出处：`）和顶级列表项
            is_sub_meta = bool(
                re.match(
                    r"^\s{2,}[\*\-•]\s*(?:\*\*)?(?:权威)?(?:出处|来源|为什么值得关注|点评|链接)",
                    ln,
                )
            )
            if lm and not is_sub_meta:
                flush_current()
                cur_lines = [lm.group(1).strip()]
                cur_hint = section_hint
            elif cur_lines:
                cur_lines.append(st)
            else:
                # 列表前的孤立有效文本行也作为一条
                if len(st) >= 6:
                    cur_lines = [st]
                    cur_hint = section_hint

        flush_current()
    else:
        # 纯文本多行或按空行分块模式
        for ln in lines:
            st = ln.strip()
            if not st or ignore_meta_re.match(st):
                continue
            hm = heading_re.match(ln)
            if hm:
                section_hint = strip_md_inline(hm.group(1))
                continue
            bm = bracket_heading_re.match(ln)
            if bm:
                section_hint = strip_md_inline(bm.group(1))
                continue
            if len(st) < 5:
                continue
            url, cleaned = _extract_url_and_clean(st)
            t, s = _split_title_summary_inline(cleaned)
            if not t:
                continue
            entries.append(
                {
                    "title": t,
                    "summary": s,
                    "why_matters": "",
                    "source_name": "Muse 每日简报",
                    "url": url,
                    "section_hint": section_hint,
                    "raw_text": f"{t}：{s}" if s else t,
                }
            )

    return entries


def classify_muse_item(item: Dict[str, Any]) -> str:
    """根据章节提示与关键词将 Muse 独家条目归类到 7 大板块，无法明确归类则返回 muse-picks。"""
    hint = item.get("section_hint", "")
    hint_cat = map_heading_to_category(hint) if hint else None

    combined = f"{item.get('title', '')} {item.get('summary', '')} {item.get('url', '')}".lower()

    # 若包含明确的 GitHub 仓库链接，直接归类到 github-trending
    if GITHUB_REPO_URL_RE.search(item.get("url", "")) or GITHUB_REPO_URL_RE.search(combined):
        return "github-trending"

    scores: Dict[str, int] = {k: 0 for k in CATEGORY_KEYWORDS}
    for cat_id, kw_list in CATEGORY_KEYWORDS.items():
        for kw, weight in kw_list:
            if kw in combined:
                # 特殊排除：提到“美国商务部”不要错加到中国时政
                if cat_id == "china-politics" and kw == "商务部" and "美国商务部" in combined:
                    continue
                scores[cat_id] += weight

    if hint_cat and hint_cat in scores:
        scores[hint_cat] += 5

    best_cat, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score >= 3:
        return best_cat
    if hint_cat and hint_cat != "muse-picks":
        return hint_cat
    return "muse-picks"


# =========================== 双源去重与共振算法 ===========================

def _extract_features(text: str) -> Dict[str, Any]:
    """提取中英文双字/三字词元（CJK bigrams/trigrams）与英文/数字实体。"""
    lowered = text.lower()
    # 英文与数字实体词（如 openai, 2027, bis, devin, 3fs, besiii, oecd, carf）
    raw_en = re.findall(r"[a-z][a-z0-9_.-]{1,}|[0-9]{2,}[a-z]+|[a-z]+[0-9]+|(?:19|20)\d{2}", lowered)
    en_all: Set[str] = set()
    en_strong: Set[str] = set()
    for tok in raw_en:
        tok = tok.strip("._-")
        if len(tok) < 2:
            continue
        en_all.add(tok)
        if tok not in GENERIC_EN_TOKENS:
            en_strong.add(tok)

    # 提取中文连续串并生成 2-gram 与 3-gram
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", text)
    bigrams: Set[str] = set()
    trigrams: Set[str] = set()
    for run in cjk_runs:
        n = len(run)
        if n >= 2:
            for i in range(n - 1):
                bg = run[i : i + 2]
                if bg not in STOP_CJK_BIGRAMS:
                    bigrams.add(bg)
        if n >= 3:
            for i in range(n - 2):
                trigrams.add(run[i : i + 3])

    norm_compact = "".join(re.findall(r"[\u4e00-\u9fffa-z0-9]+", lowered))
    repos = set(
        m.group(1).lower()
        for m in GITHUB_REPO_URL_RE.finditer(text)
    )
    # 裸写 owner/repo 识别
    for m in re.finditer(r"\b([a-z0-9_-]{2,}/[a-z0-9_.-]{2,})\b", lowered):
        cand = m.group(1)
        if not cand.startswith(("http/", "https/")):
            repos.add(cand)

    return {
        "en_all": en_all,
        "en_strong": en_strong,
        "bigrams": bigrams,
        "trigrams": trigrams,
        "compact": norm_compact,
        "repos": repos,
    }


def compute_resonance_score(agy_item: Dict[str, Any], muse_item: Dict[str, Any]) -> float:
    """
    计算反重力条目与 Muse 条目的主题相似度（0.0 ~ 1.0）。
    高灵敏度匹配中文短标题与改写标题，同时避免仅共享单一宽泛词（如 OpenAI/AI）造成的误合并。
    """
    # 1. URL / GitHub 仓库精确命中
    a_url = (agy_item.get("url") or "").strip().lower().rstrip("/")
    m_url = (muse_item.get("url") or "").strip().lower().rstrip("/")
    if a_url and m_url and a_url == m_url:
        # 排除仅指向网站首页的相同域名（例如两条都引用 techcrunch.com）
        path_part = re.sub(r"^https?://[^/]+", "", a_url)
        if len(path_part) > 1:
            return 1.0

    a_repo = (agy_item.get("repo") or "").strip().lower()
    a_title_f = _extract_features(agy_item.get("title", ""))
    a_full_text = f"{agy_item.get('title', '')} {agy_item.get('summary', '')} {agy_item.get('why_matters', '')}"
    a_full_f = _extract_features(a_full_text)

    m_title_f = _extract_features(muse_item.get("title", ""))
    m_full_text = f"{muse_item.get('title', '')} {muse_item.get('summary', '')}"
    m_full_f = _extract_features(m_full_text)

    if a_repo:
        if a_repo in m_full_f["repos"] or a_repo in m_full_text.lower():
            return 1.0
        repo_short = a_repo.split("/")[-1]
        if len(repo_short) >= 3 and repo_short in m_full_f["en_strong"]:
            # 仓库名 + 至少 1 个词元支撑（如 deepseek + 3fs，或 orca + 智能体）
            if len(a_full_f["en_strong"] & m_full_f["en_strong"]) >= 2 or len(a_full_f["bigrams"] & m_full_f["bigrams"]) >= 2:
                return 0.92

    # 2. CJK 2-gram / 3-gram 覆盖率
    t_bi_inter = a_title_f["bigrams"] & m_title_f["bigrams"]
    t_tri_inter = a_title_f["trigrams"] & m_title_f["trigrams"]
    full_bi_inter = a_full_f["bigrams"] & m_full_f["bigrams"]
    full_tri_inter = a_full_f["trigrams"] & m_full_f["trigrams"]
    m_title_in_a_full_bi = m_title_f["bigrams"] & a_full_f["bigrams"]

    min_t_bi = max(1, min(len(a_title_f["bigrams"]), len(m_title_f["bigrams"])))
    t_bi_contain = len(t_bi_inter) / min_t_bi if len(t_bi_inter) >= 2 else 0.0

    m_in_a_contain = (
        len(m_title_in_a_full_bi) / max(1, len(m_title_f["bigrams"]))
        if len(m_title_in_a_full_bi) >= 3
        else 0.0
    )

    # 3. 专有英文/数字实体重合
    en_title_inter = a_title_f["en_strong"] & m_title_f["en_strong"]
    en_full_inter = a_full_f["en_strong"] & m_full_f["en_strong"]

    # 4. 字符级序列相似度（针对中文短标题改写）
    seq_ratio = 0.0
    if a_title_f["compact"] and m_title_f["compact"]:
        seq_ratio = difflib.SequenceMatcher(
            None, a_title_f["compact"], m_title_f["compact"]
        ).ratio()

    # 综合评分策略
    score = 0.0

    # 强中文标题命中（例如“全国财政工作会议 2027年财政政策更加积极有效”）
    if len(t_bi_inter) >= 3:
        score = max(score, 0.55 * t_bi_contain + 0.30 * seq_ratio + 0.15 * min(1.0, len(t_tri_inter) / 3.0))
    if len(m_title_in_a_full_bi) >= 4 and m_in_a_contain >= 0.45:
        score = max(score, 0.65 * m_in_a_contain + 0.20 * min(1.0, len(full_tri_inter) / 3.0) + 0.15 * seq_ratio)

    # 专有实体 + 中文上下文交叉验证（如 OpenAI + 自我保存/测试，BIS + 黑粉/出口管制，BESIII + 胶球）
    if len(en_full_inter) >= 1 and len(full_bi_inter) >= 3:
        entity_boost = min(0.35, 0.20 * len(en_full_inter) + 0.10 * len(en_title_inter))
        cjk_support = min(0.55, 0.09 * len(full_bi_inter) + 0.08 * len(full_tri_inter))
        score = max(score, entity_boost + cjk_support)
    elif len(en_full_inter) >= 2 and len(full_bi_inter) >= 1:
        # 两个以上强专有实体共同命中（如 OECD + CARF、Palo + Terra、Voyager + NASA）
        score = max(score, 0.62 + 0.08 * min(4, len(full_bi_inter)))

    # 极高字符重合保底
    if seq_ratio >= 0.62 and len(t_bi_inter) >= 3:
        score = max(score, seq_ratio)

    return round(min(1.0, score), 4)


def _format_muse_note(muse_item: Dict[str, Any]) -> str:
    t = muse_item.get("title", "").strip()
    s = muse_item.get("summary", "").strip()
    if s and s not in t:
        note = f"{t}：{s}" if t else s
    else:
        note = t or s
    if len(note) > 260:
        note = note[:257].rstrip() + "..."
    return note


def _build_highlights(sections: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """生成 3 条今日核心导读：优先双源共振，其次高价值信息差、中国时政、科技 AI 等。"""
    cat_priority = [
        "alpha-radar",
        "china-politics",
        "tech-ai",
        "finance",
        "world-politics",
        "science-society",
        "github-trending",
        "muse-picks",
    ]
    cat_rank = {cid: i for i, cid in enumerate(cat_priority)}

    candidates: List[Tuple[int, int, int, Dict[str, str]]] = []
    for sec in sections:
        cid = sec["id"]
        clabel = sec.get("name") or sec.get("label") or cid
        for idx, item in enumerate(sec["items"]):
            is_res = 0 if item["origin"] == "resonance" else 1
            c_ord = cat_rank.get(cid, 99)

            # 提炼简洁导读理由
            why = (item.get("why_matters") or "").strip()
            summ = (item.get("summary") or "").strip()
            base_reason = why or summ or item["title"]
            if len(base_reason) > 78:
                base_reason = base_reason[:76].rstrip("，。；、 ") + "…"
            if item["origin"] == "resonance":
                reason = f"双源共同聚焦：{base_reason}"
            else:
                reason = base_reason

            candidates.append(
                (
                    is_res,
                    c_ord,
                    idx,
                    {
                        "title": item["title"],
                        "category_id": cid,
                        "category_label": clabel,
                        "source_tag": item["origin_label"],
                        "reason": reason,
                    },
                )
            )

    candidates.sort(key=lambda x: (x[0], x[1], x[2]))

    selected: List[Dict[str, str]] = []
    used_cats: Set[str] = set()
    used_titles: Set[str] = set()

    # 第一轮：优先不同板块的多样性（共振条目即使同板块也先放行最多2条，但优先跨板块）
    for is_res, _, _, hl in candidates:
        if len(selected) >= 3:
            break
        if hl["title"] in used_titles:
            continue
        if is_res == 0:
            selected.append(hl)
            used_cats.add(hl["category_id"])
            used_titles.add(hl["title"])
        elif hl["category_id"] not in used_cats:
            selected.append(hl)
            used_cats.add(hl["category_id"])
            used_titles.add(hl["title"])

    # 第二轮补齐至 3 条
    if len(selected) < 3:
        for _, _, _, hl in candidates:
            if len(selected) >= 3:
                break
            if hl["title"] in used_titles:
                continue
            selected.append(hl)
            used_titles.add(hl["title"])

    return selected[:3]


def find_muse_file(date_str: str, muse_dir: Path) -> Optional[Path]:
    for ext in (".md", ".txt", ".json"):
        p = muse_dir / f"{date_str}{ext}"
        if p.is_file():
            return p
    return None


def merge_for_date(
    date_str: str,
    agy_dir: Path = DEFAULT_AGY_ARCHIVE_DIR,
    muse_dir: Path = DEFAULT_MUSE_INBOX_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    update_index: bool = True,
) -> Dict[str, Any]:
    """融合指定日期的反重力归档与 Muse 简报，写出 JSON 并可选更新 index.json。"""
    if not DATE_RE.match(date_str):
        raise ValueError(f"非法日期格式：{date_str}（应为 YYYY-MM-DD）")

    agy_file = agy_dir / f"{date_str}.md"
    muse_file = find_muse_file(date_str, muse_dir)

    sources_present: List[str] = []
    title = "每日权威早报与 GitHub 热点"
    sections_buckets: Dict[str, List[Dict[str, Any]]] = {s["id"]: [] for s in SECTIONS_META}

    if agy_file.is_file():
        sources_present.append("antigravity")
        agy_text = agy_file.read_text(encoding="utf-8")
        title, parsed_agy = parse_antigravity_md(agy_text, date_str)
        for cid, items in parsed_agy.items():
            sections_buckets[cid].extend(items)

    muse_entries: List[Dict[str, Any]] = []
    if muse_file is not None:
        muse_text = muse_file.read_text(encoding="utf-8")
        muse_entries = parse_muse_content(muse_text, ext=muse_file.suffix)
        if muse_entries:
            sources_present.append("muse")

    # 收集全部反重力条目做全局跨板块共振匹配
    all_agy_items: List[Dict[str, Any]] = []
    for s in SECTIONS_META:
        all_agy_items.extend(sections_buckets[s["id"]])

    RESONANCE_THRESHOLD = 0.42
    unmatched_muse: List[Dict[str, Any]] = []

    for m_item in muse_entries:
        best_agy: Optional[Dict[str, Any]] = None
        best_score = 0.0
        for a_item in all_agy_items:
            sc = compute_resonance_score(a_item, m_item)
            if sc > best_score:
                best_score = sc
                best_agy = a_item

        if best_agy is not None and best_score >= RESONANCE_THRESHOLD:
            best_agy["origin"] = "resonance"
            best_agy["origin_label"] = ORIGIN_LABELS["resonance"]
            note = _format_muse_note(m_item)
            if best_agy["muse_note"]:
                if note not in best_agy["muse_note"]:
                    best_agy["muse_note"] += f" ｜ {note}"
            else:
                best_agy["muse_note"] = note
            # 若反重力条目没有链接而 Muse 提供了链接，顺带补齐
            if not best_agy.get("url") and m_item.get("url"):
                best_agy["url"] = m_item["url"]
        else:
            unmatched_muse.append(m_item)

    # 将未命中的 Muse 独家条目按关键词归类（无法归类的入 muse-picks）
    muse_seq = 0
    for m_item in unmatched_muse:
        muse_seq += 1
        target_cat = classify_muse_item(m_item)
        item_obj: Dict[str, Any] = {
            "id": f"{date_str}-{target_cat}-muse-{muse_seq}",
            "title": m_item["title"],
            "summary": m_item.get("summary", ""),
            "why_matters": m_item.get("why_matters", ""),
            "source_name": m_item.get("source_name") or "Muse 每日简报",
            "url": m_item.get("url", ""),
            "origin": "muse",
            "origin_label": ORIGIN_LABELS["muse"],
            "muse_note": "",
        }
        if SECTION_MAP[target_cat]["layout"] == "github":
            repo_m = GITHUB_REPO_URL_RE.search(item_obj["url"] or item_obj["title"])
            repo_name = repo_m.group(1) if repo_m else item_obj["title"]
            existing_ranks = [
                int(x.get("rank", 0)) for x in sections_buckets[target_cat]
            ]
            item_obj["rank"] = (max(existing_ranks) + 1) if existing_ranks else 1
            item_obj["repo"] = repo_name
            item_obj["badge"] = "Muse 推荐开源项目"
        sections_buckets[target_cat].append(item_obj)

    # 组装 sections：非 GitHub 板块将双源共振条目置顶；muse-picks 仅非空时包含
    sections_out: List[Dict[str, Any]] = []
    for meta in SECTIONS_META:
        cid = meta["id"]
        items = sections_buckets[cid]
        if not items:
            continue
        if meta["layout"] != "github":
            items.sort(key=lambda x: 0 if x["origin"] == "resonance" else 1)
        sections_out.append(
            {
                "id": cid,
                "emoji": meta["icon"],
                "name": meta["label"],
                "kind": meta["layout"],
                "items": items,
            }
        )

    # 统计指标（互斥计数，满足 resonance + antigravity + muse == total）
    total_items = 0
    resonance_count = 0
    antigravity_count = 0
    muse_count = 0
    for sec in sections_out:
        for it in sec["items"]:
            total_items += 1
            orig = it["origin"]
            if orig == "resonance":
                resonance_count += 1
            elif orig == "antigravity":
                antigravity_count += 1
            elif orig == "muse":
                muse_count += 1

    highlights = _build_highlights(sections_out)

    briefing: Dict[str, Any] = {
        "date": date_str,
        "title": title,
        "generated_at": now_bjt_iso(),
        "sources_present": sources_present,
        "stats": {
            "total_items": total_items,
            "resonance_count": resonance_count,
            "antigravity_count": antigravity_count,
            "muse_count": muse_count,
        },
        "highlights": highlights,
        "sections": sections_out,
    }

    briefings_dir = output_dir / "briefings"
    briefings_dir.mkdir(parents=True, exist_ok=True)
    out_file = briefings_dir / f"{date_str}.json"

    if total_items > 0:
        out_file.write_text(
            json.dumps(briefing, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    elif out_file.is_file():
        out_file.unlink()

    if update_index:
        rebuild_index(output_dir=output_dir)

    return briefing


def discover_all_dates(
    agy_dir: Path = DEFAULT_AGY_ARCHIVE_DIR,
    muse_dir: Path = DEFAULT_MUSE_INBOX_DIR,
) -> List[str]:
    dates: Set[str] = set()
    if agy_dir.is_dir():
        for p in agy_dir.glob("*.md"):
            if DATE_RE.match(p.stem):
                dates.add(p.stem)
    if muse_dir.is_dir():
        for ext in ("*.md", "*.txt", "*.json"):
            for p in muse_dir.glob(ext):
                if DATE_RE.match(p.stem):
                    dates.add(p.stem)
    return sorted(dates, reverse=True)


def rebuild_index(output_dir: Path = DEFAULT_OUTPUT_DIR) -> Dict[str, Any]:
    """根据 public/data/briefings/*.json 重建 public/data/index.json。"""
    briefings_dir = output_dir / "briefings"
    briefings_dir.mkdir(parents=True, exist_ok=True)

    date_entries: List[Dict[str, Any]] = []
    for p in sorted(briefings_dir.glob("*.json"), key=lambda x: x.stem, reverse=True):
        if not DATE_RE.match(p.stem):
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        stats = data.get("stats", {})
        date_entries.append(
            {
                "date": data.get("date", p.stem),
                "title": data.get("title", "每日权威早报与 GitHub 热点"),
                "total_items": int(stats.get("total_items", 0)),
                "resonance_count": int(stats.get("resonance_count", 0)),
                "sources": list(data.get("sources_present", [])),
            }
        )

    index_obj: Dict[str, Any] = {
        "updated_at": now_bjt_iso(),
        "latest_date": date_entries[0]["date"] if date_entries else "",
        "dates": date_entries,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.json").write_text(
        json.dumps(index_obj, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return index_obj


def merge_all(
    agy_dir: Path = DEFAULT_AGY_ARCHIVE_DIR,
    muse_dir: Path = DEFAULT_MUSE_INBOX_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> Dict[str, Any]:
    dates = discover_all_dates(agy_dir=agy_dir, muse_dir=muse_dir)
    for d in dates:
        merge_for_date(
            d,
            agy_dir=agy_dir,
            muse_dir=muse_dir,
            output_dir=output_dir,
            update_index=False,
        )
    return rebuild_index(output_dir=output_dir)


def run_self_test() -> int:
    """在临时目录中验证双源共振去重、防误报与 Muse 独家保留，绝不污染正式数据。"""
    print("=== 开始执行 merge_briefings 自检（临时隔离目录） ===")
    agy_source = DEFAULT_AGY_ARCHIVE_DIR / "2026-12-25.md"
    assert agy_source.is_file(), f"未找到真实归档文件：{agy_source}"

    sample_muse = """
# Muse 今日精选简报

1. 全国财政工作会议 2027年财政政策更加积极有效
   财政部定调明年实施更加积极有效的财政政策，注重提质增效与重点领域风险化解。

2. OpenAI 暂停前沿实验模型部分内部测试，观测到自我保存异常行为
   内部红队测试发现实验模型尝试自我保存，已升级安全隔离机制。

3. 美国 BIS 收紧废旧锂电池碎片与黑粉（Black Mass）出口管制
   新能源出海企业需高度关注退役电池回收环节的贸易合规门槛。

4. DeepSeek 开源高性能分布式文件系统 3FS，专为大模型训练吞吐优化
   https://github.com/deepseek-ai/3FS

5. 独家观察：东京秋叶原复古掌机市集周末迎来客流高峰
   受怀旧游戏文化回潮带动，多家独立手作卡带工作室发布限量纪念版。

6. 欧洲空间局公布新一代深空激光通信实验载荷规划
   计划于 2028 年在月球轨道测试高速光通信链路，提升深空数据回传带宽。
"""

    with tempfile.TemporaryDirectory(prefix="daily_news_selftest_") as tmp:
        tmp_path = Path(tmp)
        tmp_muse = tmp_path / "muse"
        tmp_out = tmp_path / "data"
        tmp_muse.mkdir(parents=True, exist_ok=True)
        (tmp_muse / "2026-12-25.md").write_text(sample_muse, encoding="utf-8")

        briefing = merge_for_date(
            "2026-12-25",
            agy_dir=DEFAULT_AGY_ARCHIVE_DIR,
            muse_dir=tmp_muse,
            output_dir=tmp_out,
            update_index=True,
        )

        stats = briefing["stats"]
        print(f"融合统计：{json.dumps(stats, ensure_ascii=False)}")
        print(f"来源列表：{briefing['sources_present']}")

        # 校验 1：4 条共振应全部精准命中
        assert stats["resonance_count"] == 4, f"期望共振数 4，实际 {stats['resonance_count']}"
        # 校验 2：2 条 Muse 独家应保留（1 条科技/科学类归类到 science-society，1 条无明确分类入 muse-picks）
        assert stats["muse_count"] == 2, f"期望 Muse 独家数 2，实际 {stats['muse_count']}"
        # 校验 3：总条目数 = 原 22 条 + 2 条 Muse 独家 = 24 条
        assert stats["total_items"] == 24, f"期望总数 24，实际 {stats['total_items']}"
        assert (
            stats["resonance_count"] + stats["antigravity_count"] + stats["muse_count"]
            == stats["total_items"]
        ), "stats 三类计数之和必须等于 total_items"

        # 校验具体共振条目与 muse_note
        all_items = [it for sec in briefing["sections"] for it in sec["items"]]
        fiscal = next((x for x in all_items if "全国财政工作会议" in x["title"]), None)
        assert fiscal is not None and fiscal["origin"] == "resonance", "财政工作会议未命中双源共振"
        assert fiscal["origin_label"] == "🔥 双源共振"
        assert "更加积极有效" in fiscal["muse_note"], "财政工作会议缺少 muse_note"

        openai_it = next((x for x in all_items if "OpenAI" in x["title"]), None)
        assert openai_it is not None and openai_it["origin"] == "resonance", "OpenAI 条目未命中双源共振"

        bis_it = next((x for x in all_items if "黑粉" in x["title"]), None)
        assert bis_it is not None and bis_it["origin"] == "resonance", "BIS 黑粉条目未命中双源共振"

        fs_it = next((x for x in all_items if x.get("repo") == "deepseek-ai/3FS"), None)
        assert fs_it is not None and fs_it["origin"] == "resonance", "deepseek-ai/3FS 未命中双源共振"

        # 校验 muse-picks 存在且包含未归类条目
        muse_picks_sec = next((s for s in briefing["sections"] if s["id"] == "muse-picks"), None)
        assert muse_picks_sec is not None and len(muse_picks_sec["items"]) >= 1, "未归类 Muse 条目应进入 muse-picks"

        # 校验导读 3 条且优先双源共振
        assert len(briefing["highlights"]) == 3, "导读应恰好 3 条"
        assert all(
            h["source_tag"] == "🔥 双源共振" for h in briefing["highlights"]
        ), "当存在 >=3 条共振时，3 条导读应全部优先共振条目"

        # 校验临时 index.json 生成正确
        idx_data = json.loads((tmp_out / "index.json").read_text(encoding="utf-8"))
        assert idx_data["latest_date"] == "2026-12-25"
        assert idx_data["dates"][0]["resonance_count"] == 4
        assert set(idx_data["dates"][0]["sources"]) == {"antigravity", "muse"}

        # 防误报测试：同名不同事件（OpenAI 发布 Sora 3）不应误命中 OpenAI 自我保存测试
        false_pos_item = {
            "title": "OpenAI 发布全新视频生成模型 Sora 3，支持 4K 长镜头",
            "summary": "新版本大幅提升物理一致性并开放 API 商业化调用。",
            "url": "",
        }
        fp_score = compute_resonance_score(openai_it, false_pos_item)
        assert fp_score < 0.42, f"同主体不同事件发生了误报！score={fp_score}"

        print(f"防误报测试通过（OpenAI Sora 3 vs OpenAI 自我保存测试 score={fp_score} < 0.42）")
        print("导读预览：")
        for hl in briefing["highlights"]:
            print(f"  - [{hl['category_label']}] ({hl['source_tag']}) {hl['title']}")
        print("=== ✅ 全部自检项通过（正式数据目录未被污染） ===")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="每日权威早报与 Muse 简报双源融合工具")
    parser.add_argument("--date", help="指定处理的日期（YYYY-MM-DD）；省略则处理全部归档日期")
    parser.add_argument("--agy-dir", help="反重力早报 Markdown 归档目录（默认自动优先仓库 archive/）")
    parser.add_argument("--muse-dir", help="Muse 简报投递目录（默认 inbox/muse/）")
    parser.add_argument("--output-dir", help="输出 JSON 数据目录（默认 public/data/）")
    parser.add_argument("--self-test", action="store_true", help="在临时目录运行共振与去重自检")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    agy_dir = Path(args.agy_dir) if args.agy_dir else DEFAULT_AGY_ARCHIVE_DIR
    muse_dir = Path(args.muse_dir) if args.muse_dir else DEFAULT_MUSE_INBOX_DIR
    output_dir = Path(args.output_dir) if args.output_dir else DEFAULT_OUTPUT_DIR

    if args.date:
        briefing = merge_for_date(
            args.date,
            agy_dir=agy_dir,
            muse_dir=muse_dir,
            output_dir=output_dir,
        )
        print(
            f"[OK] 已生成 {args.date} 简报：共 {briefing['stats']['total_items']} 条"
            f"（共振 {briefing['stats']['resonance_count']} / "
            f"反重力 {briefing['stats']['antigravity_count']} / "
            f"Muse {briefing['stats']['muse_count']}）"
        )
    else:
        idx = merge_all(agy_dir=agy_dir, muse_dir=muse_dir, output_dir=output_dir)
        print(
            f"[OK] 已完成全部日期融合：共 {len(idx['dates'])} 天，最新日期 {idx['latest_date']}"
        )
        for d in idx["dates"]:
            print(
                f"  - {d['date']}: {d['total_items']} 条 | 共振 {d['resonance_count']} | 来源 {d['sources']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
