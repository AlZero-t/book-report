"""
lib/fetch.py — 多源抓取（zh / en）
=====================================
数据源：
  zh: 维基百科(zh) + 百度百科(可选) + 知乎(可选，反爬严)
  en: 维基百科(en) + Goodreads + 豆瓣英文区(可选)

输出：dict { "wiki": "html/text", "goodreads": "html/text", "baidu": "...", "zhihu": "...", "sources_status": {...} }

设计原则：
  - 任何一个源失败不影响其他源
  - 不静默重试（超过 2 次就放弃）
  - 返回 sources_status 字段，render 层负责加 ⚠️ 横幅
"""
from __future__ import annotations
import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Dict, Optional
import requests

# 通用 HTTP 头（让 Wikipedia / Goodreads 至少不立刻 403）
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def _http_get(url: str, timeout: int = 15) -> Optional[str]:
    """单次 GET，失败返回 None。"""
    try:
        r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout, allow_redirects=True)
        r.raise_for_status()
        # 检测是否是 HTML
        ct = r.headers.get("content-type", "")
        if "html" not in ct and "json" not in ct:
            return None
        return r.text
    except (requests.RequestException, requests.Timeout) as e:
        print(f"[fetch] GET {url} FAILED: {e}", file=sys.stderr)
        return None


def _strip_html(html: str) -> str:
    """极简 HTML → 文本（去掉标签、合并空白）。"""
    text = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ============= 维基百科 =============
def fetch_wikipedia(title: str, lang: str = "en") -> Dict:
    """
    拉维基百科页面（html + 纯文本）。
    失败/消歧义/不存在 返回 { "ok": False, "reason": "..." }
    """
    base = f"https://{lang}.wikipedia.org/wiki/"
    # 名字里空格转下划线
    slug = title.replace(" ", "_")
    url = base + slug

    html = _http_get(url, timeout=15)
    if not html:
        return {"ok": False, "reason": "http_failed", "url": url, "title": title, "lang": lang}

    text = _strip_html(html)
    # 消歧义页检测
    if "可能指：" in text or "may refer to" in text or "可以指：" in text or "消歧义" in text[:500]:
        return {"ok": False, "reason": "disambiguation", "url": url, "title": title, "lang": lang}
    # 不存在检测
    if "维基百科目前还没有与该条目相关的页面" in text or "Wikipedia does not have an article" in text:
        return {"ok": False, "reason": "not_found", "url": url, "title": title, "lang": lang}
    # 太短（可能是 stub 或抓不全）
    if len(text) < 300:
        return {"ok": False, "reason": "too_short", "url": url, "title": title, "lang": lang,
                "text_len": len(text)}

    return {
        "ok": True,
        "url": url,
        "title": title,
        "lang": lang,
        "html": html,
        "text": text,
        "text_len": len(text),
    }


# ============= 百度百科 =============
def fetch_baidu(title: str) -> Dict:
    """百度百科（m.baike.baidu.com 移动版）。反爬严，期望经常失败。"""
    slug = requests.utils.quote(title)
    url = f"https://m.baike.baidu.com/item/{slug}"
    html = _http_get(url, timeout=12)
    if not html:
        return {"ok": False, "reason": "http_failed", "url": url}
    text = _strip_html(html)
    if len(text) < 200:
        return {"ok": False, "reason": "too_short", "url": url, "text_len": len(text)}
    return {"ok": True, "url": url, "html": html, "text": text, "text_len": len(text)}


# ============= 知乎 =============
def fetch_zhihu(title: str) -> Dict:
    """知乎搜索结果页（不抓具体回答）。反爬严，期望经常 403。"""
    slug = requests.utils.quote(f"{title} 书评")
    url = f"https://www.zhihu.com/search?type=content&q={slug}"
    html = _http_get(url, timeout=12)
    if not html:
        return {"ok": False, "reason": "http_failed", "url": url}
    if "登录" in html[:1500] and "sign" in html.lower():
        return {"ok": False, "reason": "login_required", "url": url}
    text = _strip_html(html)
    if len(text) < 200:
        return {"ok": False, "reason": "too_short", "url": url, "text_len": len(text)}
    return {"ok": True, "url": url, "html": html, "text": text, "text_len": len(text)}


# ============= Goodreads =============
def fetch_goodreads(title: str) -> Dict:
    """Goodreads 搜索结果（取第一本匹配）。"""
    slug = requests.utils.quote(title)
    url = f"https://www.goodreads.com/search?q={slug}"
    html = _http_get(url, timeout=15)
    if not html:
        return {"ok": False, "reason": "http_failed", "url": url}
    if len(html) < 1000:
        return {"ok": False, "reason": "too_short", "url": url, "text_len": len(html)}
    text = _strip_html(html)
    # 抓 rating 数字（粗匹配）
    avg_rating = None
    rating_count = None
    m = re.search(r"avg rating[^0-9]*([0-9.]+)", text)
    if m:
        try:
            avg_rating = float(m.group(1))
        except ValueError:
            pass
    return {"ok": True, "url": url, "html": html, "text": text,
            "avg_rating": avg_rating, "rating_count": rating_count}


# ============= 主入口 =============
def fetch_all(title: str, author: Optional[str] = None, lang: str = "zh") -> Dict:
    """
    一站式抓取。返回 dict 含每个源的状态 + 数据。
    """
    title_full = f"{title} {author}".strip() if author else title
    sources: Dict = {"title": title, "author": author, "lang": lang, "sources_status": {}}

    # 维基（中英文都试一次）
    if lang == "en":
        sources["wiki_en"] = fetch_wikipedia(title_full, "en")
    else:
        sources["wiki_zh"] = fetch_wikipedia(title_full, "zh")

    # 百度（仅 zh）
    if lang == "zh":
        sources["baidu"] = fetch_baidu(title_full)

    # 知乎（仅 zh，反爬严，期望失败）
    if lang == "zh":
        sources["zhihu"] = fetch_zhihu(title_full)

    # Goodreads（仅 en）
    if lang == "en":
        sources["goodreads"] = fetch_goodreads(title_full)

    # 汇总状态
    for k, v in sources.items():
        if isinstance(v, dict) and "ok" in v:
            sources["sources_status"][k] = "OK" if v["ok"] else f"FAIL({v.get('reason', '?')})"
    return sources


def main():
    ap = argparse.ArgumentParser(description="book-report fetch — 三源抓取")
    ap.add_argument("title", help="书名")
    ap.add_argument("--author", default=None, help="作者（可选）")
    ap.add_argument("--lang", choices=["zh", "en"], default="zh")
    ap.add_argument("--out", default=None, help="输出 JSON 路径")
    args = ap.parse_args()

    data = fetch_all(args.title, args.author, args.lang)
    out_json = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(out_json, encoding="utf-8")
        print(f"[fetch] 写入 {args.out} ({len(out_json)} 字节)")
    else:
        print(out_json)


if __name__ == "__main__":
    main()
