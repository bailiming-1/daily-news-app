#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
接收 GitHub Actions repository_dispatch (Muse HTTP POST) 载荷，
安全落盘至 inbox/muse/<YYYY-MM-DD>.md，并将 date / has_muse 写入 GITHUB_OUTPUT。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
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
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def today_bjt() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d")


def write_github_output(kv: Dict[str, str]) -> None:
    out_path = os.environ.get("GITHUB_OUTPUT", "").strip()
    if not out_path:
        return
    with open(out_path, "a", encoding="utf-8") as fh:
        for k, v in kv.items():
            fh.write(f"{k}={v}\n")


def extract_text(payload: Dict[str, Any]) -> str:
    for key in ("text", "content", "markdown", "briefing", "body"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, list) and val:
            return json.dumps(val, ensure_ascii=False, indent=2)

    b64_val = payload.get("content_base64") or payload.get("text_base64")
    if isinstance(b64_val, str) and b64_val.strip():
        try:
            decoded = base64.b64decode(b64_val.strip()).decode("utf-8", errors="replace").strip()
            if decoded:
                return decoded
        except Exception as exc:
            print(f"[WARN] content_base64 解码失败: {exc}", flush=True)

    items = payload.get("items")
    if isinstance(items, list) and items:
        return json.dumps(items, ensure_ascii=False, indent=2)

    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="保存 Muse repository_dispatch 载荷到 inbox/muse/")
    parser.add_argument(
        "--inbox-dir",
        default=str(PROJECT_ROOT / "inbox" / "muse"),
        help="Muse 简报落盘目录（默认 inbox/muse）",
    )
    parser.add_argument(
        "--payload-env",
        default="MUSE_PAYLOAD_JSON",
        help="包含 JSON 载荷的环境变量名",
    )
    args = parser.parse_args()

    raw = os.environ.get(args.payload_env, "").strip()
    payload: Dict[str, Any] = {}
    if raw and raw != "null":
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                payload = parsed
            elif isinstance(parsed, str) and parsed.strip():
                payload = {"text": parsed.strip()}
        except json.JSONDecodeError:
            # 若传入的本身就是纯文本，直接视作正文
            payload = {"text": raw}

    date_str = str(payload.get("date") or "").strip()
    if not DATE_RE.match(date_str):
        date_str = today_bjt()

    text = extract_text(payload)
    has_muse = bool(text)

    if has_muse:
        inbox_dir = Path(args.inbox_dir)
        inbox_dir.mkdir(parents=True, exist_ok=True)
        target = inbox_dir / f"{date_str}.md"
        target.write_text(text + "\n", encoding="utf-8")
        print(f"[OK] 已保存 Muse 推送简报至 {target}（{len(text)} 字符）", flush=True)
    else:
        print(f"[INFO] 未检测到 Muse 载荷正文（date={date_str}），将使用仓库现有文件或定时模式继续。", flush=True)

    write_github_output({"date": date_str, "has_muse": "true" if has_muse else "false"})
    print(f"DATE={date_str} HAS_MUSE={str(has_muse).lower()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
