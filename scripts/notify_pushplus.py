#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
云端 PushPlus 微信轻提醒脚本（纯 Python 标准库）：
读取当日融合后的 public/data/briefings/<YYYY-MM-DD>.json，
向个人微信推送「统计概览 + Top 3 核心导读 + 手机 PWA App 直达链接」。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

BJT = timezone(timedelta(hours=8))
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def today_bjt() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d")


def format_notification(briefing: Dict[str, Any], pwa_url: str) -> tuple[str, str]:
    date_str = briefing.get("date") or today_bjt()
    stats = briefing.get("stats") or {}
    total = stats.get("total_items", 0)
    res_cnt = stats.get("resonance_count", 0)
    agy_cnt = stats.get("antigravity_count", 0)
    muse_cnt = stats.get("muse_count", 0)
    highlights = briefing.get("highlights") or []

    title = f"反重力×Muse 联合早报 | {date_str}"
    if res_cnt > 0:
        title += f"（🔥{res_cnt}共振）"

    lines = [
        f"## 🗞️ 每日情报早报 · {date_str}",
        "",
        f"> 今日共 **{total}** 条 ｜ 🔥 双源共振 **{res_cnt}** ｜ 🛰️ 反重力 **{agy_cnt}** ｜ 🌟 Muse **{muse_cnt}**",
        "",
    ]

    if pwa_url:
        lines.append(f"### 👉 [点击打开今日早报 App 完整版]({pwa_url})")
        lines.append("")

    exec_brief = str(briefing.get("executive_brief") or "").strip()
    if exec_brief:
        lines.append("### 🤖 AI 总编今日综述")
        lines.append("")
        lines.append(exec_brief)
        lines.append("")

    if highlights:
        lines.append("### ✨ 今日核心导读 Top 3")
        lines.append("")
        for idx, hl in enumerate(highlights[:3], 1):
            cat = hl.get("category_label") or ""
            tag = hl.get("source_tag") or ""
            htitle = hl.get("title") or ""
            reason = hl.get("reason") or ""
            lines.append(f"{idx}. **[{cat}] {htitle}**（{tag}）")
            if reason:
                lines.append(f"   {reason}")
            lines.append("")

    if pwa_url:
        lines.append("---")
        lines.append(f"📱 手机直达地址：{pwa_url}")

    return title[:100], "\n".join(lines).strip()


def send_pushplus(token: str, title: str, content: str) -> Dict[str, Any]:
    payload = {
        "token": token.strip(),
        "title": title,
        "content": content,
        "template": "markdown",
        "channel": "wechat",
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        "https://www.pushplus.plus/send",
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def main() -> int:
    parser = argparse.ArgumentParser(description="推送每日早报轻提醒至 PushPlus")
    parser.add_argument("--date", default="", help="目标日期 YYYY-MM-DD（默认读取 index.json 最新日期）")
    parser.add_argument(
        "--data-dir",
        default=str(PROJECT_ROOT / "public" / "data"),
        help="早报 JSON 数据目录（默认 public/data）",
    )
    parser.add_argument("--pwa-url", default=os.environ.get("PWA_URL", "").strip(), help="线上 PWA 网址")
    parser.add_argument("--dry-run", action="store_true", help="仅打印推送正文，不发送真实请求")
    args = parser.parse_args()

    token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    data_dir = Path(args.data_dir)

    date_str = args.date.strip()
    if not date_str:
        idx_path = data_dir / "index.json"
        if idx_path.is_file():
            idx = json.loads(idx_path.read_text(encoding="utf-8"))
            date_str = str(idx.get("latest_date") or "").strip()
    if not date_str:
        date_str = today_bjt()

    briefing_path = data_dir / "briefings" / f"{date_str}.json"
    if not briefing_path.is_file():
        print(f"[WARN] 找不到早报 JSON：{briefing_path}，跳过推送。", flush=True)
        return 0

    briefing = json.loads(briefing_path.read_text(encoding="utf-8"))
    title, content = format_notification(briefing, args.pwa_url)

    if args.dry_run:
        print(f"=== DRY RUN TITLE ===\n{title}\n=== DRY RUN BODY ===\n{content}", flush=True)
        return 0

    if not token:
        print("[INFO] 未配置 PUSHPLUS_TOKEN Secret，跳过微信轻提醒（PWA 网页已正常发布）。", flush=True)
        return 0

    try:
        res = send_pushplus(token, title, content)
    except Exception as exc:
        print(f"[WARN] PushPlus 推送异常（不影响 PWA 发布）: {exc}", flush=True)
        return 0

    if res.get("code") == 200:
        print(f"[OK] PushPlus 微信提醒发送成功: {res.get('msg')} | data={res.get('data')}", flush=True)
    else:
        print(f"[WARN] PushPlus 返回非 200: {json.dumps(res, ensure_ascii=False)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
