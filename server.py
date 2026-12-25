#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日权威早报与 GitHub 热点 PWA 本地服务（纯 Python 标准库）

功能：
- 静态托管 public/ 目录，确保 .json/.js/.css/.png 等 MIME 类型准确，并对 /data/* 禁用缓存；
- GET  /api/health       -> 健康检查；
- POST /api/ingest/muse  -> 接收 Muse 简报文本或 JSON，写入 inbox/muse/<date>.md 并即时融合重建 JSON；
- POST /api/clear-muse   -> 清除指定日期的 Muse 投递文件并重建 JSON。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import parse_qs, urlparse

# 强制标准输出使用 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parent
PUBLIC_DIR = PROJECT_ROOT / "public"
MUSE_INBOX_DIR = PROJECT_ROOT / "inbox" / "muse"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import merge_briefings  # noqa: E402

BJT = timezone(timedelta(hours=8))
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2MB


def now_bjt_iso() -> str:
    return datetime.now(BJT).replace(microsecond=0).isoformat()


def default_date_str() -> str:
    """优先取当前 index.json 的 latest_date，否则取北京时间今天。"""
    idx_file = PUBLIC_DIR / "data" / "index.json"
    if idx_file.is_file():
        try:
            data = json.loads(idx_file.read_text(encoding="utf-8"))
            latest = str(data.get("latest_date") or "").strip()
            if DATE_RE.match(latest):
                return latest
        except Exception:
            pass
    return datetime.now(BJT).strftime("%Y-%m-%d")


class DailyNewsHandler(SimpleHTTPRequestHandler):
    # 显式覆盖常见 Web MIME 类型，避免 Windows 注册表误判 .js / .json
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".html": "text/html; charset=utf-8",
        ".htm": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".mjs": "application/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".webmanifest": "application/manifest+json; charset=utf-8",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".txt": "text/plain; charset=utf-8",
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(PUBLIC_DIR), **kwargs)

    def end_headers(self) -> None:
        parsed = urlparse(self.path)
        req_path = parsed.path or "/"
        if req_path.startswith("/data/") or req_path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        elif req_path == "/sw.js":
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> Tuple[bytes, int]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return b"", HTTPStatus.BAD_REQUEST
        if length < 0 or length > MAX_BODY_BYTES:
            return b"", HTTPStatus.REQUEST_ENTITY_TOO_LARGE
        if length == 0:
            return b"", HTTPStatus.OK
        return self.rfile.read(length), HTTPStatus.OK

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._send_json(HTTPStatus.OK, {"ok": True, "time": now_bjt_iso()})
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/ingest/muse":
            self._handle_ingest_muse(parsed.query)
            return
        if parsed.path == "/api/clear-muse":
            self._handle_clear_muse(parsed.query)
            return
        self._send_json(
            HTTPStatus.NOT_FOUND,
            {"ok": False, "error": f"未知接口路径：{parsed.path}"},
        )

    def _handle_ingest_muse(self, query_str: str) -> None:
        raw_bytes, status = self._read_body()
        if status != HTTPStatus.OK:
            self._send_json(status, {"ok": False, "error": "请求体大小超出限制或格式非法"})
            return

        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "请求体必须是 UTF-8 编码"})
            return

        qs = parse_qs(query_str)
        query_date = (qs.get("date") or [""])[0].strip()

        date_str = query_date or default_date_str()
        muse_text = ""

        ctype = (self.headers.get("Content-Type") or "").lower()
        stripped = raw_text.strip()
        if "application/json" in ctype or stripped.startswith("{"):
            try:
                payload = json.loads(stripped) if stripped else {}
                if isinstance(payload, dict):
                    if payload.get("date"):
                        date_str = str(payload["date"]).strip()
                    muse_text = str(payload.get("text") or payload.get("content") or "")
                else:
                    muse_text = raw_text
            except json.JSONDecodeError:
                if "application/json" in ctype:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON 解析失败"})
                    return
                muse_text = raw_text
        else:
            muse_text = raw_text

        if not DATE_RE.match(date_str):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": f"日期格式无效：{date_str}，应为 YYYY-MM-DD"},
            )
            return

        if not muse_text.strip():
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": "Muse 简报内容不能为空"},
            )
            return

        try:
            MUSE_INBOX_DIR.mkdir(parents=True, exist_ok=True)
            # 若存在同日旧的 .txt / .json，清理掉以免与新写入的 .md 混淆
            for old_ext in (".txt", ".json"):
                old_file = MUSE_INBOX_DIR / f"{date_str}{old_ext}"
                if old_file.is_file():
                    old_file.unlink()
            target_md = MUSE_INBOX_DIR / f"{date_str}.md"
            target_md.write_text(muse_text.strip() + "\n", encoding="utf-8")

            briefing = merge_briefings.merge_for_date(date_str)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "date": date_str,
                    "stats": briefing["stats"],
                    "briefing": briefing,
                },
            )
        except Exception as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": f"融合失败：{exc}"},
            )

    def _handle_clear_muse(self, query_str: str) -> None:
        raw_bytes, status = self._read_body()
        if status != HTTPStatus.OK:
            self._send_json(status, {"ok": False, "error": "请求体大小超出限制或格式非法"})
            return

        qs = parse_qs(query_str)
        date_str = (qs.get("date") or [""])[0].strip()

        if raw_bytes:
            try:
                payload = json.loads(raw_bytes.decode("utf-8"))
                if isinstance(payload, dict) and payload.get("date"):
                    date_str = str(payload["date"]).strip()
            except Exception:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON 解析失败"})
                return

        if not date_str:
            date_str = default_date_str()

        if not DATE_RE.match(date_str):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": f"日期格式无效：{date_str}，应为 YYYY-MM-DD"},
            )
            return

        try:
            for ext in (".md", ".txt", ".json"):
                f = MUSE_INBOX_DIR / f"{date_str}{ext}"
                if f.is_file():
                    f.unlink()

            briefing = merge_briefings.merge_for_date(date_str)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "date": date_str,
                    "briefing": briefing,
                },
            )
        except Exception as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": f"清除失败：{exc}"},
            )

    def log_message(self, format: str, *args: Any) -> None:
        ts = datetime.now(BJT).strftime("%H:%M:%S")
        sys.stderr.write(f"[{ts}] {self.address_string()} - {format % args}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="每日权威早报与 GitHub 热点 PWA 本地服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    args = parser.parse_args()

    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    MUSE_INBOX_DIR.mkdir(parents=True, exist_ok=True)

    server = ThreadingHTTPServer((args.host, args.port), DailyNewsHandler)
    print(f"[DailyNews] 服务已启动：http://{args.host}:{args.port}/")
    print(f"[DailyNews] 静态目录：{PUBLIC_DIR}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[DailyNews] 正在停止服务...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
