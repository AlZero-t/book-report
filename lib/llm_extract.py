"""
lib/llm_extract.py — LLM 抽取层（schema + 校验）
=================================================
【重要】本文件不直接调 LLM API。
LLM 抽取必须由主对话的 LLM 现场完成（"骨架版"在主对话里抽，"完整版"也是）。

本文件的作用：
  1. 定义 9 字段的 JSON schema（book_title, summary, theme, characters,
     relationships, awards, author, other_works, quotes）
  2. 定义 9 字段的可信度标注规则（哪些字段哪些细节必须标"未原文核对"）
  3. 提供 validate_and_normalize() 校验 LLM 输出，补默认字段

主对话 LLM 工作流：
  1. 调 fetch.py 抓数据（或拿训练知识）
  2. 调 pdf_extract.py 抽 PDF（如提供 --pdf）
  3. 【人类在主对话里】自己抽 9 字段为 dict
  4. 调 render.py 渲染

为什么不写 LLM API 调用代码：
  - 不知道用户用哪个 provider（openrouter/anthropic/minimax/...）
  - 不知道 API key 在哪
  - 把抽取权交给主对话 LLM 是更灵活的选择（用户可以"半人工"）
"""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
from typing import Dict, List, Any

# 9 字段 schema
SCHEMA = {
    "book_title":   {"type": "str",   "required": True,  "max_len": 200},
    "summary":      {"type": "str",   "required": True,  "max_len": 1500},
    "theme":        {"type": "list",  "required": True,  "item_max_len": 200, "min_items": 1},
    "characters":   {"type": "list",  "required": True,  "item_max_len": 200, "min_items": 1},
    "relationships": {"type": "list", "required": False, "item_max_len": 300},
    "awards":       {"type": "list",  "required": False, "item_max_len": 200},
    "author":       {"type": "dict",  "required": True,  "keys": ["name", "bio"]},
    "other_works":  {"type": "list",  "required": False, "item_max_len": 200},
    "quotes":       {"type": "list",  "required": False, "item_max_len": 300},
    "_meta":        {"type": "dict",  "required": False, "keys": ["data_source", "confidence", "warns"]},
}

# 9 字段 → 数据源（zh 模式）
SOURCE_MAP_ZH = {
    "book_title":   "维基/百度",
    "summary":      "维基/百度",
    "theme":        "维基正文（LLM 抽）",
    "characters":   "维基/百度",
    "relationships":"维基/百度星图",
    "awards":       "维基/百度",
    "author":       "维基",
    "other_works":  "维基/百度",
    "quotes":       "读者笔记/书评（标未原文核对）",
}
SOURCE_MAP_EN = {
    "book_title":   "维基/Goodreads",
    "summary":      "维基 lead",
    "theme":        "维基正文（LLM 抽）",
    "characters":   "维基",
    "relationships":"维基",
    "awards":       "维基",
    "author":       "维基",
    "other_works":  "维基",
    "quotes":       "Goodreads 书评（标未原文核对）",
}

# 「不展示」原则：训练知识写的具体数字默认标"未原文核对"
def apply_unverified_rules(data: Dict, source_lang: str = "zh") -> Dict:
    """
    把所有 LLM 训练知识写的具体数字（年份/销量/集数等）默认加"未原文核对"后缀。
    不修改 data，只返回增强版（添加 _meta.warns）。
    """
    warns = []
    text_fields = ["summary", "author"]
    for k in text_fields:
        v = data.get(k, "")
        if isinstance(v, str) and re.search(r"\b(19|20)\d{2}\b", v):
            if "未原文核对" not in v and "训练记忆" not in v:
                warns.append(f"{k} 含具体年份，建议核对外源")

    # quotes 必加未原文核对
    quotes = data.get("quotes", [])
    if quotes and not all("未原文核对" in q or "训练记忆" in q for q in quotes):
        warns.append("quotes 至少 1 句未标'未原文核对'，建议全部标注")

    # awards / other_works 的具体数字
    for k in ("awards", "other_works"):
        for item in data.get(k, []):
            if isinstance(item, str) and re.search(r"\b(19|20)\d{2}\b", item):
                if "未原文核对" not in item and "训练记忆" not in item:
                    warns.append(f"{k} 含具体年份未标注")

    if not data.get("_meta"):
        data["_meta"] = {}
    data["_meta"]["warns"] = warns
    data["_meta"]["data_source"] = "LLM 训练知识" if not data.get("_meta", {}).get("data_source") else data["_meta"]["data_source"]
    return data


def validate(data: Dict) -> List[str]:
    """校验 schema，返回错误列表（空列表 = 通过）。"""
    errs = []
    for k, spec in SCHEMA.items():
        if k.startswith("_"):
            continue
        v = data.get(k)
        if spec["required"] and not v:
            errs.append(f"missing required: {k}")
        # 类型粗检
        if v is not None:
            t = spec["type"]
            if t == "str" and not isinstance(v, str):
                errs.append(f"{k} 期望 str, got {type(v).__name__}")
            elif t == "list" and not isinstance(v, list):
                errs.append(f"{k} 期望 list, got {type(v).__name__}")
            elif t == "dict" and not isinstance(v, dict):
                errs.append(f"{k} 期望 dict, got {type(v).__name__}")
    return errs


def normalize(data: Dict) -> Dict:
    """补默认字段，确保每个字段都不是 None。"""
    defaults = {
        "book_title":   "",
        "summary":      "",
        "theme":        [],
        "characters":   [],
        "relationships":[],
        "awards":       [],
        "author":       {"name": "", "bio": ""},
        "other_works":  [],
        "quotes":       [],
        "_meta":        {"data_source": "LLM 训练知识", "confidence": "low", "warns": []},
    }
    for k, default in defaults.items():
        if data.get(k) is None:
            data[k] = default
    return data


def main():
    ap = argparse.ArgumentParser(description="book-report llm extract — schema 校验 + 归一化")
    ap.add_argument("input", help="LLM 输出的 JSON 文件路径（9 字段 dict）")
    ap.add_argument("--lang", choices=["zh", "en"], default="zh")
    ap.add_argument("--out", default=None, help="归一化后 JSON 输出路径")
    args = ap.parse_args()

    p = Path(args.input)
    if not p.exists():
        print(f"[llm] 文件不存在: {p}", file=sys.stderr if (sys := __import__('sys')) else None)
        return 1
    raw = p.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"[llm] JSON 解析失败: {e}", file=sys.stderr)
        return 1

    data = normalize(data)
    data = apply_unverified_rules(data, args.lang)
    errs = validate(data)
    if errs:
        print(f"[llm] 校验失败:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    out_json = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(out_json, encoding="utf-8")
        print(f"[llm] 写入 {args.out} ({len(out_json)} 字节)  "
              f"warns={len(data['_meta']['warns'])}")
    else:
        print(out_json)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
