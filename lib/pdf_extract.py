"""
lib/pdf_extract.py — PDF 文本抽取（PyMuPDF）
=============================================
功能：从文本型 PDF 抽取原文段落，用于补充 4 个字段：
  1. 情节（plot）
  2. 人物（characters）
  3. 金句（quotes） — 最准
  4. 创作背景（author's note / preface / 后记）

限制：
  - 只支持文本型 PDF（扫描版抽不出，会返回 ok=False）
  - 不做 OCR
  - 长 PDF 自动取前 N 页 + 后 N 页（中间可能太长）

输出：dict { ok, total_pages, sampled_pages, sections: {plot, characters, quotes, context} }
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

try:
    import fitz  # PyMuPDF
except ImportError:
    print("[pdf] PyMuPDF 未装，pip install pymupdf", file=sys.stderr)
    sys.exit(1)


def extract_text_from_pages(doc, page_indices: List[int]) -> str:
    """从指定页码抽文本，跨页用换行连接。"""
    parts = []
    for i in page_indices:
        if 0 <= i < len(doc):
            try:
                page = doc[i]
                parts.append(page.get_text("text"))
            except Exception as e:
                print(f"[pdf] 第 {i+1} 页抽取失败: {e}", file=sys.stderr)
    return "\n".join(parts)


def detect_sections(text: str) -> Dict[str, str]:
    """
    粗分章节：找"序"/"前言"/"目录"/"第 X 章"/"后记"等标题边界。
    简化为：找 4 类段落，截前 1000 字。
    """
    sections = {
        "context": "",   # 创作背景（序/前言/后记）
        "plot": "",      # 情节
        "characters": "",# 人物描写
        "quotes": "",    # 金句（"..." 引号包裹的句子）
    }
    if not text:
        return sections

    # 引号金句抽取
    quote_patterns = [
        r'"([^"]{8,80})"',          # 半角双引号
        r'"([^"]{8,80})"',          # 全角双引号
        r'「([^」]{8,80})」',        # 日式直角引号
    ]
    quotes: List[str] = []
    for p in quote_patterns:
        quotes.extend(re.findall(p, text))
    # 去重保序
    seen = set()
    dedup = []
    for q in quotes:
        q = q.strip()
        if q and q not in seen:
            seen.add(q)
            dedup.append(q)
    sections["quotes"] = "\n".join(f"「{q}」" for q in dedup[:30])

    # 创作背景（前 800 字 + 末 1500 字）
    head = text[:800]
    tail = text[-1500:] if len(text) > 1500 else ""
    sections["context"] = (head + "\n\n[...]\n\n" + tail).strip()

    # 情节（中部 2000 字）
    if len(text) > 4000:
        mid_start = max(800, len(text) // 2 - 1000)
        mid_end = min(len(text) - 1500, len(text) // 2 + 1000)
        sections["plot"] = text[mid_start:mid_end]
    else:
        sections["plot"] = text[800:2800] if len(text) > 2800 else text

    # 人物（搜名字+动词段落，简化：找含"说""想""看"的句子）
    char_lines = [line.strip() for line in text.split("\n")
                  if 20 < len(line.strip()) < 120
                  and any(kw in line for kw in ["说", "想", "看", "问", "答", "走", "笑", "哭", "told", "said", "asked", "thought"])]
    sections["characters"] = "\n".join(char_lines[:40])

    return sections


def extract_pdf(pdf_path: str, head_pages: int = 5, tail_pages: int = 3) -> Dict:
    """
    主入口：抽 PDF 文本并粗分 4 字段。
    """
    p = Path(pdf_path)
    if not p.exists():
        return {"ok": False, "reason": "file_not_found", "path": str(p)}

    try:
        doc = fitz.open(str(p))
    except Exception as e:
        return {"ok": False, "reason": f"open_failed: {e}", "path": str(p)}

    total = len(doc)
    if total == 0:
        doc.close()
        return {"ok": False, "reason": "empty_pdf", "path": str(p)}

    # 抽样：前 N 页 + 后 N 页
    page_indices = list(range(min(head_pages, total)))
    if total > head_pages + tail_pages:
        page_indices += list(range(total - tail_pages, total))
    else:
        page_indices += list(range(head_pages, total))
    page_indices = sorted(set(page_indices))

    full_text = extract_text_from_pages(doc, page_indices)
    doc.close()

    if not full_text.strip():
        return {"ok": False, "reason": "no_text_extracted (likely scanned PDF)", "path": str(p),
                "total_pages": total, "sampled_pages": len(page_indices)}

    sections = detect_sections(full_text)
    return {
        "ok": True,
        "path": str(p),
        "total_pages": total,
        "sampled_pages": len(page_indices),
        "text_total_len": len(full_text),
        "sections": sections,
    }


def main():
    ap = argparse.ArgumentParser(description="book-report PDF extract")
    ap.add_argument("pdf", help="PDF 文件路径")
    ap.add_argument("--head", type=int, default=5, help="取前 N 页")
    ap.add_argument("--tail", type=int, default=3, help="取后 N 页")
    ap.add_argument("--out", default=None, help="输出 JSON 路径")
    args = ap.parse_args()

    result = extract_pdf(args.pdf, args.head, args.tail)
    out_json = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(out_json, encoding="utf-8")
        print(f"[pdf] 写入 {args.out} ({len(out_json)} 字节)  "
              f"pages={result.get('total_pages', '?')}  text_len={result.get('text_total_len', '?')}")
    else:
        print(out_json)


if __name__ == "__main__":
    main()
