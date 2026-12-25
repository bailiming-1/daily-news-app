Muse 每日简报投递说明
====================

1. 投递目录
   请将 Muse 每日简报文件放入本目录：
   C:\Users\888\.gemini\antigravity\scratch\daily-news-app\inbox\muse\

2. 文件命名规范
   以北京时间日期命名，推荐 .md（同时兼容 .txt 与 .json）：
   - 例如：2026-12-25.md
   - 或：  2026-12-25.txt / 2026-12-25.json

3. 支持的内容格式
   - 编号列表（1. ... / 2. ...）或无序列表（- ... / * ... / • ...）
   - Markdown 二级/三级标题分段（## 科技与 AI / ### 财经 等）
   - 纯文本多行（每行一条新闻，可用中文冒号“：”分隔标题与摘要）
   - JSON 数组或 {"items": [{"title": "...", "summary": "...", "url": "..."}]}

4. 如何触发融合
   - 方式 A（推荐）：直接在网页端点击「投递 Muse 简报」，粘贴内容并提交，系统将自动保存并即时完成双源共振融合。
   - 方式 B（命令行）：手动保存文件后，在项目根目录运行：
       python scripts/merge_briefings.py
     或仅更新指定日期：
       python scripts/merge_briefings.py --date 2026-12-25
