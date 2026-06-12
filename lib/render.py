"""
lib/render.py — 模板渲染
========================
输入：9 字段 dict（来自 llm_extract.py 的归一化输出）
输出：
  - HTML 报告（templates/report.html.j2）
  - 弹药库（templates/chat-kit.md.j2）

支持 --data <json> <output_html> <output_chat> 三件套调用。
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Dict, List

try:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
except ImportError:
    print("[render] jinja2 未装，pip install jinja2", file=sys.stderr)
    sys.exit(1)


SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = SKILL_DIR / "templates"


def _slugify(s: str) -> str:
    """书名/章节做 id 锚点用。"""
    s = re.sub(r"\s+", "-", s.strip())
    s = re.sub(r"[^\w一-鿿-]", "", s)
    return s[:50] or "section"


def render_mermaid(relationships: List) -> str:
    """
    把 relationships 列表（每条形如 {"from": "A", "to": "B", "label": "...", "type": "strong|normal|dashed"})
    转成 Mermaid flowchart 代码。
    """
    if not relationships:
        return "flowchart LR\n    Empty([无关系数据])"
    # 收集所有节点 + 起 id
    nodes = {}  # 名字 -> mermaid id
    counter = 0
    for r in relationships:
        for k in ("from", "to"):
            name = r.get(k, "")
            if name and name not in nodes:
                nodes[name] = f"N{counter}"
                counter += 1
    lines = ["flowchart LR"]
    # classDef
    lines.append("    classDef main fill:#fde8e3,stroke:#c0392b,stroke-width:3px,color:#222")
    lines.append("    classDef mentor fill:#fef9e7,stroke:#f39c12,stroke-width:2px,color:#222")
    lines.append("    classDef other fill:#eef5fa,stroke:#5dade2,stroke-width:2px,color:#222")
    lines.append("    classDef dark fill:#ececec,stroke:#7f8c8d,stroke-width:2px,color:#222")
    # 节点
    for name, nid in nodes.items():
        # 简易分类：主角=main，导师=mentor，负面/反派=dark，其他=other
        if "王" in name and "小王" not in name:
            cls = "other"  # 国王是大人类
        elif name in ("小王子", "玫瑰"):
            cls = "main"
        elif name in ("狐狸",):
            cls = "mentor"
        elif name in ("蛇",):
            cls = "dark"
        elif "王" in name and "小王" not in name:
            cls = "other"
        else:
            cls = "other"
        lines.append(f'    {nid}(["{name}"]):::{cls}')
    # 关系
    arrow_map = {
        "strong": "===",
        "normal": "---",
        "dashed": "-.->",
    }
    for r in relationships:
        f = nodes.get(r.get("from", ""))
        t = nodes.get(r.get("to", ""))
        if not f or not t:
            continue
        arrow = arrow_map.get(r.get("type", "normal"), "---")
        label = r.get("label", "").strip()
        if label:
            lines.append(f'    {f} {arrow}|{label}| {t}')
        else:
            lines.append(f'    {f} {arrow} {t}')
    return "\n".join(lines)


def render_html(data: Dict, mermaid: str, sources_status: Dict = None) -> str:
    """渲染 HTML 报告。"""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    env.filters["slugify"] = _slugify
    tmpl = env.get_template("report.html.j2")
    return tmpl.render(
        data=data,
        mermaid=mermaid,
        sources_status=sources_status or {},
        today=date.today().isoformat(),
    )


def render_chat(data: Dict) -> str:
    """渲染弹药库 markdown。"""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape([]),
    )
    env.filters["slugify"] = _slugify
    env.filters["truncate_100"] = lambda s: (s[:100] + "…") if s and len(s) > 100 else (s or "（待填）")
    tmpl = env.get_template("chat-kit.md.j2")
    return tmpl.render(
        data=data,
        today=date.today().isoformat(),
    )


def main():
    ap = argparse.ArgumentParser(description="book-report render — 渲染 HTML + 弹药库")
    ap.add_argument("data_json", help="9 字段 JSON（来自 llm_extract.py）")
    ap.add_argument("out_html", help="输出 HTML 路径")
    ap.add_argument("out_chat", help="输出 markdown 路径")
    ap.add_argument("--sources-json", default=None, help="fetch.py 输出的 sources JSON（可选）")
    args = ap.parse_args()

    data = json.loads(Path(args.data_json).read_text(encoding="utf-8"))
    sources_status = {}
    if args.sources_json:
        try:
            sources = json.loads(Path(args.sources_json).read_text(encoding="utf-8"))
            sources_status = sources.get("sources_status", {})
        except (json.JSONDecodeError, FileNotFoundError):
            pass

    mermaid = render_mermaid(data.get("relationships", []))
    html = render_html(data, mermaid, sources_status)
    chat = render_chat(data)

    Path(args.out_html).write_text(html, encoding="utf-8")
    Path(args.out_chat).write_text(chat, encoding="utf-8")
    print(f"[render] HTML 写入 {args.out_html} ({len(html)} 字符)")
    print(f"[render] 弹药库写入 {args.out_chat} ({len(chat)} 字符)")


if __name__ == "__main__":
    main()
