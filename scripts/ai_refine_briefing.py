#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 总编二次精编整合引擎（纯 Python 标准库 + 可选 google-genai）：
在规则融合（merge_briefings.py）产出 public/data/briefings/<date>.json 之后运行，
通过“结构化编辑补丁”模式完成：
1. 语义级双源去重与共振升级（🔥 双源共振）；
2. 错分板块自动纠偏与轻度水文过滤（默认最多删 3 条，严禁删共振与 GitHub 项目）；
3. 去机翻腔统一编辑部简体中文文风（严格锁定原始 URL / 仓库名 / 出处不被篡改）；
4. 重写 Top 3 核心导读理由与「🤖 AI 总编今日综述」（executive_brief）。

三层 AI 引擎自动路由：
- 优先 1：GEMINI_API_KEY（官方 google-genai>=3.5.0 Interactions API）
- 优先 2：AI_API_KEY + AI_BASE_URL / AI_MODEL（兼容 DeepSeek / 通义 / 智谱 / OpenAI）
- 优先 3：GITHUB_TOKEN（GitHub Actions 内置免费 GitHub Models，需 permissions: models: read）
若所有通道均不可用或调用失败，则安全保留规则融合结果并退出 0，绝不中断发布。
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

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

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import merge_briefings as mb  # noqa: E402

BJT = timezone(timedelta(hours=8))
GITHUB_MODELS_ENDPOINT = "https://models.github.ai/inference/chat/completions"

ALLOWED_RECLASSIFY_SECTIONS: Set[str] = {
    "china-politics",
    "world-politics",
    "tech-ai",
    "finance",
    "science-society",
    "alpha-radar",
    "muse-picks",
}


def today_bjt() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d")


def now_bjt_iso() -> str:
    return datetime.now(BJT).replace(microsecond=0).isoformat()


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("AI 返回为空")
    # 去掉可能的 Markdown 代码块包裹
    fence_m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S | re.I)
    if fence_m:
        text = fence_m.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("AI 返回的顶层 JSON 不是对象")
    return parsed


def build_editorial_prompt(briefing: Dict[str, Any], max_drops: int) -> Tuple[str, str]:
    compact_items: List[Dict[str, str]] = []
    for sec in briefing.get("sections") or []:
        sec_id = str(sec.get("id") or "")
        for it in sec.get("items") or []:
            compact_items.append(
                {
                    "id": str(it.get("id") or ""),
                    "section": sec_id,
                    "origin": str(it.get("origin") or "antigravity"),
                    "title": str(it.get("title") or "")[:110],
                    "summary": str(it.get("summary") or "")[:130],
                    "source": str(it.get("source_name") or "")[:50],
                }
            )

    system_msg = (
        "你是一位资深中文科技与宏观情报总编辑。你的职责是对「反重力 × Muse」规则合并后的每日早报做二次语义精编。"
        "你必须严格只输出合法 JSON 对象，禁止输出任何多余解释或 Markdown 围栏，禁止编造不存在的 id 或事实。"
    )

    user_msg = f"""日期：{briefing.get('date', '')}
现有条目精简清单（共 {len(compact_items)} 条）：
{json.dumps(compact_items, ensure_ascii=False)}

请通读全部条目，输出一个紧凑、严格的 JSON 编辑补丁（所有输出文本必须为自然干练的简体中文）：
{{
  "executive_brief": "2-3 句跨板块今日宏观总编综述（120-200字，串联今日最重要的政策、国际、科技与开源脉络，不要流水账）",
  "semantic_merges": [
    {{
      "keep_id": "保留条目的原id（优先保留信息更全或 antigravity 条目）",
      "drop_id": "语义高度重合、报道同一核心事件的另一条原id",
      "merged_title": "整合后的精炼简体中文标题",
      "merged_summary": "融合双源关键信息后的地道中文摘要（70-150字）",
      "muse_note": "另一信源提供的补充视角或细节（一句话）",
      "why_matters": "可选：一句话点明为何值得关注（没有则留空串）"
    }}
  ],
  "reclassify": [
    {{
      "id": "分类明显放错板块的非 GitHub 条目id",
      "target_section": "china-politics|world-politics|tech-ai|finance|science-society|alpha-radar|muse-picks"
    }}
  ],
  "polish": [
    {{
      "id": "标题或摘要存在机翻腔、生硬直译、繁体残留或残缺的条目id（只挑确实需要润色的，最多12条）",
      "title": "润色后的地道简体中文标题（若为 github-trending 条目，title 保持原仓库名不要改）",
      "summary": "润色后的地道精炼简体中文摘要",
      "why_matters": "可选：若为重要政策/科技/信息差条目可补充一句话洞察，否则留空串"
    }}
  ],
  "drop_ids": [
    "明显与情报早报无关的轻娱乐/菜谱/八卦/无意义水文id（严禁删除双源共振条目、严肃新闻和 GitHub 项目；最多 {max_drops} 条，没有可返回空数组）"
  ],
  "highlights": [
    {{
      "item_id": "今日最值得关注的 3 条存活条目id（优先双源共振、高价值信息差、重大政策与科技突破，不能引用被 drop_id/drop_ids 删除的 id）",
      "reason": "一句话总编导读理由（35-75字，直接点出关键影响而非机械复述标题）"
    }}
  ]
}}

严格约束：
1. 只能引用上面清单中真实存在的 `id`，绝不编造新 `id`；
2. 仅当两条确实是同一事件时才放入 `semantic_merges`，绝不把同主体不同事件强行合并；
3. `polish` 只处理存在机翻腔/语病/需要补充洞察的条目，已很流畅的中文条目不必重复列出，以节省输出长度；
4. 所有输出严格简体中文，仅保留 GitHub 仓库名与必要英文专有名词（如 OpenAI、BIS、OECD 等）。"""

    return system_msg, user_msg


def call_gemini(system_msg: str, user_msg: str) -> Tuple[Dict[str, Any], str]:
    from google import genai

    model = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
    client = genai.Client()
    full_prompt = f"{system_msg}\n\n{user_msg}"
    interaction = client.interactions.create(
        model=model,
        input=full_prompt,
    )
    patch = extract_json_object(interaction.output_text or "")
    return patch, f"Gemini ({model})"


def call_openai_compatible(
    endpoint: str,
    api_key: str,
    model: str,
    system_msg: str,
    user_msg: str,
    timeout: int = 60,
) -> Dict[str, Any]:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.2,
        "max_tokens": 3000,
        "response_format": {"type": "json_object"},
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    parsed = json.loads(raw)
    choices = parsed.get("choices") or []
    if not choices:
        raise RuntimeError(f"模型返回无 choices: {raw[:240]}")
    content = (choices[0].get("message") or {}).get("content") or ""
    return extract_json_object(content)


def request_ai_editorial_patch(
    briefing: Dict[str, Any],
    max_drops: int = 3,
) -> Tuple[Optional[Dict[str, Any]], str]:
    system_msg, user_msg = build_editorial_prompt(briefing, max_drops=max_drops)

    # 优先 1：GEMINI_API_KEY
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            print("[AI] 使用 Gemini Interactions API 执行总编二次精编...", flush=True)
            return call_gemini(system_msg, user_msg)
        except Exception as exc:
            print(f"[AI WARN] Gemini 精编调用失败，尝试下一通道: {exc}", flush=True)

    # 优先 2：自定义 OpenAI 兼容 API（如 DeepSeek / 通义 / 智谱 / OpenAI）
    custom_key = os.environ.get("AI_API_KEY", "").strip()
    if custom_key:
        base_url = (os.environ.get("AI_BASE_URL", "").strip() or "https://api.openai.com/v1").rstrip("/")
        endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        model = os.environ.get("AI_MODEL", "").strip() or "deepseek-chat"
        try:
            print(f"[AI] 使用自定义 AI 接口 ({model}) 执行总编二次精编...", flush=True)
            patch = call_openai_compatible(endpoint, custom_key, model, system_msg, user_msg)
            return patch, f"Custom AI ({model})"
        except Exception as exc:
            print(f"[AI WARN] 自定义 AI 通道失败，尝试下一通道: {exc}", flush=True)

    # 优先 3：GitHub Actions 内置免费 GitHub Models
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if gh_token:
        primary_model = os.environ.get("GITHUB_MODELS_MODEL", "").strip() or "openai/gpt-4.1-mini"
        candidates = [primary_model]
        if "openai/gpt-4o-mini" not in candidates:
            candidates.append("openai/gpt-4o-mini")
        for gh_model in candidates:
            try:
                print(f"[AI] 使用免费 GitHub Models ({gh_model}) 执行总编二次精编...", flush=True)
                patch = call_openai_compatible(
                    GITHUB_MODELS_ENDPOINT,
                    gh_token,
                    gh_model,
                    system_msg,
                    user_msg,
                )
                return patch, f"GitHub Models ({gh_model})"
            except urllib.error.HTTPError as exc:
                err_body = ""
                try:
                    err_body = exc.read().decode("utf-8", errors="replace")[:260]
                except Exception:
                    pass
                print(f"[AI WARN] GitHub Models ({gh_model}) HTTP {exc.code}: {err_body}", flush=True)
            except Exception as exc:
                print(f"[AI WARN] GitHub Models ({gh_model}) 调用失败: {exc}", flush=True)

    return None, ""


def apply_editorial_patch(
    briefing: Dict[str, Any],
    patch: Dict[str, Any],
    max_drops: int = 3,
    model_label: str = "",
) -> Dict[str, Any]:
    """将 AI 编辑补丁安全、确定性地应用到早报 JSON（严格保护 URL / 仓库名 / 计数一致性）。"""
    result = copy.deepcopy(briefing)

    # 构建索引：id -> (section_id, item_dict)
    item_loc: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    sections_buckets: Dict[str, List[Dict[str, Any]]] = {s["id"]: [] for s in mb.SECTIONS_META}

    for sec in result.get("sections") or []:
        cid = str(sec.get("id") or "")
        if cid not in sections_buckets:
            sections_buckets[cid] = []
        for it in sec.get("items") or []:
            iid = str(it.get("id") or "")
            if not iid:
                continue
            sections_buckets[cid].append(it)
            item_loc[iid] = (cid, it)

    removed_ids: Set[str] = set()
    merges_applied = 0
    drops_applied = 0
    polishes_applied = 0
    reclass_applied = 0

    # 1. 语义级双源合并
    for mg in patch.get("semantic_merges") or []:
        if not isinstance(mg, dict):
            continue
        keep_id = str(mg.get("keep_id") or "").strip()
        drop_id = str(mg.get("drop_id") or "").strip()
        if not keep_id or not drop_id or keep_id == drop_id:
            continue
        if keep_id not in item_loc or drop_id not in item_loc:
            continue
        if keep_id in removed_ids or drop_id in removed_ids:
            continue

        keep_sec, keep_item = item_loc[keep_id]
        drop_sec, drop_item = item_loc[drop_id]

        # 防止把两个不同的 GitHub 仓库误合并
        if (
            keep_item.get("repo")
            and drop_item.get("repo")
            and str(keep_item["repo"]).lower() != str(drop_item["repo"]).lower()
        ):
            continue

        keep_origin = str(keep_item.get("origin") or "antigravity")
        drop_origin = str(drop_item.get("origin") or "antigravity")
        origins_pair = {keep_origin, drop_origin}
        if "resonance" in origins_pair or origins_pair == {"antigravity", "muse"}:
            keep_item["origin"] = "resonance"
            keep_item["origin_label"] = mb.ORIGIN_LABELS["resonance"]

        merged_title = str(mg.get("merged_title") or "").strip()
        if merged_title and keep_sec != "github-trending":
            keep_item["title"] = merged_title
        merged_summary = str(mg.get("merged_summary") or "").strip()
        if merged_summary:
            keep_item["summary"] = merged_summary
        muse_note = str(mg.get("muse_note") or "").strip()
        if muse_note:
            prev_note = str(keep_item.get("muse_note") or "").strip()
            keep_item["muse_note"] = f"{prev_note} ｜ {muse_note}" if prev_note and muse_note not in prev_note else muse_note
        elif drop_origin == "muse" and not keep_item.get("muse_note"):
            keep_item["muse_note"] = str(drop_item.get("title") or "")
        why = str(mg.get("why_matters") or "").strip()
        if why and not keep_item.get("why_matters"):
            keep_item["why_matters"] = why

        # 仅当 keep 没有链接时，继承 drop 的已验证原始链接
        if not keep_item.get("url") and drop_item.get("url"):
            keep_item["url"] = drop_item["url"]

        removed_ids.add(drop_id)
        merges_applied += 1

    # 2. 轻度水文过滤（严格受限于 max_drops，绝不删除共振或 GitHub 条目）
    for raw_did in patch.get("drop_ids") or []:
        if drops_applied >= max_drops:
            break
        did = str(raw_did or "").strip()
        if not did or did not in item_loc or did in removed_ids:
            continue
        dsec, ditem = item_loc[did]
        if dsec == "github-trending" or ditem.get("origin") == "resonance":
            continue
        removed_ids.add(did)
        drops_applied += 1

    # 3. 润色文风（严禁修改 url / repo / rank / source_name / id）
    for pl in patch.get("polish") or []:
        if not isinstance(pl, dict):
            continue
        pid = str(pl.get("id") or "").strip()
        if not pid or pid not in item_loc or pid in removed_ids:
            continue
        psec, pitem = item_loc[pid]
        changed = False
        new_title = str(pl.get("title") or "").strip()
        if new_title and psec != "github-trending":
            pitem["title"] = new_title
            changed = True
        new_summary = str(pl.get("summary") or "").strip()
        if new_summary:
            pitem["summary"] = new_summary
            changed = True
        new_why = str(pl.get("why_matters") or "").strip()
        if new_why:
            pitem["why_matters"] = new_why
            changed = True
        if changed:
            polishes_applied += 1

    # 4. 错分板块纠偏（不移动 GitHub 仓库项）
    moved_map: Dict[str, str] = {}
    for rc in patch.get("reclassify") or []:
        if not isinstance(rc, dict):
            continue
        rid = str(rc.get("id") or "").strip()
        target_sec = str(rc.get("target_section") or "").strip()
        if not rid or rid not in item_loc or rid in removed_ids:
            continue
        if target_sec not in ALLOWED_RECLASSIFY_SECTIONS:
            continue
        cur_sec, _ = item_loc[rid]
        if cur_sec == "github-trending" or cur_sec == target_sec:
            continue
        moved_map[rid] = target_sec
        reclass_applied += 1

    # 重新组装 sections
    new_buckets: Dict[str, List[Dict[str, Any]]] = {s["id"]: [] for s in mb.SECTIONS_META}
    for sec in mb.SECTIONS_META:
        cid = sec["id"]
        for it in sections_buckets.get(cid) or []:
            iid = str(it.get("id") or "")
            if iid in removed_ids:
                continue
            dest = moved_map.get(iid, cid)
            new_buckets.setdefault(dest, []).append(it)

    sections_out: List[Dict[str, Any]] = []
    surviving_lookup: Dict[str, Tuple[Dict[str, Any], Dict[str, Any]]] = {}
    for meta in mb.SECTIONS_META:
        cid = meta["id"]
        items = new_buckets.get(cid) or []
        if not items:
            continue
        if meta["layout"] != "github":
            items.sort(key=lambda x: 0 if x.get("origin") == "resonance" else 1)
        sec_obj = {
            "id": cid,
            "emoji": meta["icon"],
            "name": meta["label"],
            "kind": meta["layout"],
            "items": items,
        }
        sections_out.append(sec_obj)
        for it in items:
            surviving_lookup[str(it["id"])] = (sec_obj, it)

    # 5. 重算 stats & sources_present
    total_items = 0
    resonance_count = 0
    antigravity_count = 0
    muse_count = 0
    for sec in sections_out:
        for it in sec["items"]:
            total_items += 1
            orig = it.get("origin")
            if orig == "resonance":
                resonance_count += 1
            elif orig == "muse":
                muse_count += 1
            else:
                antigravity_count += 1

    sources_present: List[str] = []
    if antigravity_count > 0 or resonance_count > 0:
        sources_present.append("antigravity")
    if muse_count > 0 or resonance_count > 0:
        sources_present.append("muse")

    # 6. 重建 Top 3 核心导读（仅允许引用真实存活条目）
    new_highlights: List[Dict[str, str]] = []
    used_hl_ids: Set[str] = set()
    for hl in patch.get("highlights") or []:
        if not isinstance(hl, dict) or len(new_highlights) >= 3:
            continue
        hid = str(hl.get("item_id") or "").strip()
        if not hid or hid not in surviving_lookup or hid in used_hl_ids:
            continue
        sec_obj, it = surviving_lookup[hid]
        reason = str(hl.get("reason") or "").strip()
        if not reason:
            reason = str(it.get("why_matters") or it.get("summary") or it.get("title") or "")[:78]
        new_highlights.append(
            {
                "title": str(it["title"]),
                "category_id": str(sec_obj["id"]),
                "category_label": str(sec_obj["name"]),
                "source_tag": str(it.get("origin_label") or mb.ORIGIN_LABELS.get(str(it.get("origin")), "🛰️ 反重力精选")),
                "reason": reason,
            }
        )
        used_hl_ids.add(hid)

    if len(new_highlights) < 3:
        fallback_hls = mb._build_highlights(
            [
                {
                    "id": s["id"],
                    "label": s["name"],
                    "name": s["name"],
                    "items": s["items"],
                }
                for s in sections_out
            ]
        )
        existing_titles = {h["title"] for h in new_highlights}
        for fhl in fallback_hls:
            if len(new_highlights) >= 3:
                break
            if fhl["title"] not in existing_titles:
                new_highlights.append(fhl)
                existing_titles.add(fhl["title"])

    exec_brief = re.sub(r"\s+", " ", str(patch.get("executive_brief") or "").strip())
    if len(exec_brief) > 350:
        exec_brief = exec_brief[:348].rstrip("，。；、 ") + "…"

    result["generated_at"] = now_bjt_iso()
    result["sources_present"] = sources_present
    result["stats"] = {
        "total_items": total_items,
        "resonance_count": resonance_count,
        "antigravity_count": antigravity_count,
        "muse_count": muse_count,
    }
    result["highlights"] = new_highlights[:3]
    result["sections"] = sections_out
    if exec_brief:
        result["executive_brief"] = exec_brief
    if model_label:
        result["ai_refined_by"] = model_label
    result["ai_refine_stats"] = {
        "semantic_merges": merges_applied,
        "reclassified": reclass_applied,
        "polished": polishes_applied,
        "dropped": drops_applied,
    }
    return result


def run_self_test() -> int:
    print("=== 开始执行 ai_refine_briefing 自检（临时隔离目录） ===", flush=True)
    sample_briefing = {
        "date": "2026-12-26",
        "title": "每日权威早报与 GitHub 热点",
        "generated_at": "2026-12-26T08:25:00+08:00",
        "sources_present": ["antigravity", "muse"],
        "stats": {"total_items": 6, "resonance_count": 0, "antigravity_count": 4, "muse_count": 2},
        "highlights": [],
        "sections": [
            {
                "id": "china-politics",
                "emoji": "🇨🇳",
                "name": "中国时政",
                "kind": "news",
                "items": [
                    {
                        "id": "ag-1",
                        "title": "中国证监会与央行等将谋划出台更多增量政策",
                        "summary": "证监会与央行、国资委、金融监管总局交流稳市机制。",
                        "why_matters": "",
                        "source_name": "中国新闻网",
                        "url": "https://www.chinanews.com.cn/example1",
                        "origin": "antigravity",
                        "origin_label": "🛰️ 反重力精选",
                        "muse_note": "",
                    },
                    {
                        "id": "ag-wrong-cat",
                        "title": "日本黄瓜价格飞涨创纪录",
                        "summary": "日本超市单根黄瓜售价超过300日元。",
                        "why_matters": "",
                        "source_name": "中国新闻网",
                        "url": "https://www.chinanews.com.cn/example2",
                        "origin": "antigravity",
                        "origin_label": "🛰️ 反重力精选",
                        "muse_note": "",
                    },
                ],
            },
            {
                "id": "tech-ai",
                "emoji": "🤖",
                "name": "科技与 AI",
                "kind": "news",
                "items": [
                    {
                        "id": "ag-fluff-1",
                        "title": "我尝试了 300 美元内格罗尼酒谱",
                        "summary": "一份网红鸡尾酒配方测评。",
                        "why_matters": "",
                        "source_name": "The Verge",
                        "url": "https://theverge.com/fluff",
                        "origin": "antigravity",
                        "origin_label": "🛰️ 反重力精选",
                        "muse_note": "",
                    },
                    {
                        "id": "muse-1",
                        "title": "多部门协同稳资本市场，酝酿新一轮增量工具",
                        "summary": "Muse 观察：金融四部门密集联动，释放稳预期强信号。",
                        "why_matters": "",
                        "source_name": "Muse 每日简报",
                        "url": "",
                        "origin": "muse",
                        "origin_label": "🌟 Muse 推荐",
                        "muse_note": "",
                    },
                    {
                        "id": "muse-2",
                        "title": "Maven Pet 跟踪您的狗的生命体征",
                        "summary": "一款宠物 AI 项圈产品发布。",
                        "why_matters": "",
                        "source_name": "Muse 每日简报",
                        "url": "https://example.com/pet",
                        "origin": "muse",
                        "origin_label": "🌟 Muse 推荐",
                        "muse_note": "",
                    },
                ],
            },
            {
                "id": "github-trending",
                "emoji": "🔥",
                "name": "GitHub 热门项目",
                "kind": "github",
                "items": [
                    {
                        "id": "gh-1",
                        "rank": 1,
                        "repo": "alibaba/open-code-review",
                        "title": "alibaba/open-code-review",
                        "badge": "Go｜今日 +455 Stars",
                        "summary": "混合架构代码审查工具。",
                        "url": "https://github.com/alibaba/open-code-review",
                        "source_name": "GitHub Trending",
                        "origin": "antigravity",
                        "origin_label": "🛰️ 反重力精选",
                        "muse_note": "",
                    }
                ],
            },
        ],
    }

    fake_patch = {
        "executive_brief": "今日国内金融监管四部门协同释放资本市场稳市增量信号；开源社区持续聚焦高性价比 AI 代码审查工程化工具。",
        "semantic_merges": [
            {
                "keep_id": "ag-1",
                "drop_id": "muse-1",
                "merged_title": "金融四部门密集联动，谋划资本市场新一轮稳市增量政策",
                "merged_summary": "证监会主席带队赴央行、国资委与金融监管总局交流稳市机制与投融资改革，双源共同指向后续增量工具落地。",
                "muse_note": "Muse 指出四部门密集协同释放强烈稳预期信号。",
                "why_matters": "直接关系跨年资本市场流动性与制度预期。",
            },
            {
                "keep_id": "non-existent-id",
                "drop_id": "gh-1",
                "merged_title": "幻觉合并测试",
            },
        ],
        "reclassify": [
            {"id": "ag-wrong-cat", "target_section": "world-politics"},
        ],
        "polish": [
            {
                "id": "muse-2",
                "title": "宠物健康监测 AI 项圈 Maven Pet 发布",
                "summary": "通过传感器持续追踪宠物生命体征并由 AI 生成健康异常预警。",
                "why_matters": "",
            },
            {
                "id": "gh-1",
                "title": "试图篡改仓库名（必须被忽略）",
                "summary": "阿里开源的混合架构代码审查工具，结合规则流水线与大模型代理提升审查精度。",
            },
        ],
        "drop_ids": ["ag-fluff-1", "ag-1", "gh-1", "ghost-id"],
        "highlights": [
            {"item_id": "ag-1", "reason": "双源共振焦点：四部门协同稳市释放明确政策托底信号。"},
            {"item_id": "gh-1", "reason": "工程化落地的低 Token 消耗代码审查方案持续登榜。"},
            {"item_id": "ag-fluff-1", "reason": "已删除条目不应进入导读"},
        ],
    }

    with tempfile.TemporaryDirectory(prefix="ai_refine_test_") as td:
        tmp_data = Path(td)
        (tmp_data / "briefings").mkdir(parents=True, exist_ok=True)
        out = apply_editorial_patch(sample_briefing, fake_patch, max_drops=3, model_label="TestModel")
        (tmp_data / "briefings" / "2026-12-26.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        idx = mb.rebuild_index(output_dir=tmp_data)

        assert out["stats"] == {
            "total_items": 4,
            "resonance_count": 1,
            "antigravity_count": 2,
            "muse_count": 1,
        }, f"stats 不符: {out['stats']}"
        assert out["executive_brief"].startswith("今日国内金融监管"), "缺少 executive_brief"
        assert out["ai_refined_by"] == "TestModel"

        all_items = {it["id"]: (s["id"], it) for s in out["sections"] for it in s["items"]}
        assert "ag-fluff-1" not in all_items, "水文未被过滤"
        assert "muse-1" not in all_items, "语义重复项未被合并移除"
        assert all_items["ag-1"][1]["origin"] == "resonance", "语义合并未升级为双源共振"
        assert all_items["ag-1"][1]["url"] == "https://www.chinanews.com.cn/example1", "原 URL 不应被改动"
        assert all_items["ag-wrong-cat"][0] == "world-politics", "错分板块未正确纠偏"
        assert all_items["gh-1"][1]["title"] == "alibaba/open-code-review", "GitHub 仓库名被意外篡改"
        assert all_items["gh-1"][1]["url"] == "https://github.com/alibaba/open-code-review", "GitHub URL 被篡改"
        assert len(out["highlights"]) == 3, f"导读应补足为 3 条，实际 {len(out['highlights'])}"
        assert out["highlights"][0]["source_tag"] == "🔥 双源共振"
        assert idx["dates"][0]["resonance_count"] == 1

    print("=== ✅ ai_refine_briefing 全部自检通过（正式目录未受污染） ===", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 总编二次精编整合工具")
    parser.add_argument("--date", default="", help="目标日期 YYYY-MM-DD（默认取 index.json 最新日期）")
    parser.add_argument(
        "--data-dir",
        default=str(PROJECT_ROOT / "public" / "data"),
        help="早报 JSON 数据目录（默认 public/data）",
    )
    parser.add_argument("--max-drops", type=int, default=3, help="单日允许 AI 过滤的最大水文条数（默认 3）")
    parser.add_argument("--self-test", action="store_true", help="在隔离临时目录运行编辑补丁单元测试")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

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
        print(f"[WARN] 未找到待精编早报文件：{briefing_path}，跳过。", flush=True)
        return 0

    briefing = json.loads(briefing_path.read_text(encoding="utf-8"))
    if (briefing.get("stats") or {}).get("total_items", 0) == 0:
        print(f"[INFO] {date_str} 早报为空，跳过 AI 二次精编。", flush=True)
        return 0

    patch, model_label = request_ai_editorial_patch(briefing, max_drops=max(0, args.max_drops))
    if not patch:
        print("[WARN] 未检测到可用 AI 通道或调用均失败，安全保留规则融合结果。", flush=True)
        return 0

    refined = apply_editorial_patch(
        briefing,
        patch,
        max_drops=max(0, args.max_drops),
        model_label=model_label,
    )
    briefing_path.write_text(json.dumps(refined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    mb.rebuild_index(output_dir=data_dir)

    st = refined["stats"]
    rf = refined.get("ai_refine_stats") or {}
    print(
        f"[OK] AI 总编二次精编完成 ({model_label})："
        f"共 {st['total_items']} 条（🔥共振 {st['resonance_count']} / 🛰️反重力 {st['antigravity_count']} / 🌟Muse {st['muse_count']}）| "
        f"语义合并 {rf.get('semantic_merges', 0)}、纠偏 {rf.get('reclassified', 0)}、润色 {rf.get('polished', 0)}、去噪 {rf.get('dropped', 0)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
