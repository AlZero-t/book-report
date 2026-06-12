#!/usr/bin/env bash
# agent.sh — book-report skill CLI 入口
# =========================================
# 用法：
#   ./agent.sh book <书名> [--author <作者>] [--lang zh|en] [--pdf <路径>]
#   ./agent.sh html <书名> --data <json>
#   ./agent.sh chat <书名> --data <json>
#   ./agent.sh pdf  <pdf路径>
#
# 三层能力：
#   L1 渲染层（lib/render.py + templates/）— ✅ 已固化
#   L2 抓取层（lib/fetch.py）              — ⚠️ 反爬不稳
#   L3 抽取层（lib/llm_extract.py）         — ❌ 必须主对话 LLM 现场抽
#
# "完整版"工作流：
#   1. ./agent.sh fetch  → 抓数据 JSON
#   2. （主对话 LLM 现场抽 9 字段为 extracted.json）
#   3. ./agent.sh validate → 校验
#   4. ./agent.sh render → 出 HTML + 弹药库
#
# "骨架版"（无 web 源）：直接 LLM 抽 9 字段（走训练知识）→ 走 render

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 输出目录
REPORTS_DIR="$SCRIPT_DIR/reports"
WORK_DIR="$SCRIPT_DIR/.work"
mkdir -p "$REPORTS_DIR" "$WORK_DIR"

# 安全 slug（用于文件名）
slugify() {
  echo "$1" | tr '/\\:*?"<>|' '_' | tr -s ' '
}

# 拼 book 工作文件路径
work_file() {
  local title="$1"
  local slug
  slug=$(slugify "$title" | tr ' ' '-')
  echo "$WORK_DIR/${slug}.json"
}

usage() {
  cat <<'EOF'
book-report CLI v1.1.0

子命令:
  book <书名> [--author 作者] [--lang zh|en] [--pdf 路径]
     一站式：抓数据 → 提示用户 LLM 抽 9 字段 → 渲染。
     主对话里跑会走"完整版"，CLI 单跑只走"骨架版"（无 LLM 抽取）。

  fetch <书名> [--author 作者] [--lang zh|en]
     只抓数据 → 写到 work/<slug>.json

  validate <书名>
     校验 9 字段 JSON 是否符合 schema

  render <书名> [--html 路径] [--chat 路径]
     渲染 HTML + 弹药库（默认写到 reports/）

  pdf <pdf路径> [--out 路径]
     抽 PDF 4 字段

  from-clipboard <书名> [--lang zh|en]
     从 macOS 剪贴板读取 9 字段 JSON（主对话 LLM 抽完直接 Cmd+C）
     自动落盘到 work/<slug>_extracted.json → 自动跑 validate + render。
     解决"主对话抽完 → 要手动保存文件"的痛点。

  from-stdin <书名> [--lang zh|en]
     从 stdin 读 9 字段 JSON（适合 pipe 场景，例如
     `echo '{...}' | ./agent.sh from-stdin "The Little Prince"`）。
     同 from-clipboard，落盘 + validate + render 一步到位。

  示例:
  ./agent.sh book "The Little Prince" --author "Saint-Exupéry" --lang en
  ./agent.sh book "小王子"
  ./agent.sh book "三体" --pdf /path/to/santi.pdf
  ./agent.sh from-clipboard "The Little Prince" --lang en
  cat /tmp/lp_extracted.json | ./agent.sh from-stdin "The Little Prince"
EOF
}

cmd_book() {
  local title="${1:?需要书名}"
  shift
  local author=""
  local lang="zh"
  local pdf=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --author) author="$2"; shift 2;;
      --lang)   lang="$2"; shift 2;;
      --pdf)    pdf="$2"; shift 2;;
      *) echo "未知参数: $1"; exit 1;;
    esac
  done

  local slug wfile
  slug=$(slugify "$title" | tr ' ' '-')
  wfile="$WORK_DIR/${slug}.json"

  echo "=== book-report: $title (lang=$lang) ==="
  echo ""

  # 1) 抓数据
  echo "[1/4] 抓数据..."
  if [[ -n "$pdf" ]]; then
    echo "      PDF: $pdf"
    python3 lib/pdf_extract.py "$pdf" --out "$WORK_DIR/${slug}_pdf.json" || true
  fi
  python3 lib/fetch.py "$title" --author "$author" --lang "$lang" --out "$wfile"

  # 2) 提示用户 LLM 抽 9 字段
  echo ""
  echo "[2/4] LLM 抽取 9 字段（这一步必须在主对话里完成）"
  echo "      抓到的数据在: $wfile"
  echo "      请主对话 LLM 读完该 JSON 后输出 9 字段 dict 到: ${wfile%.json}_extracted.json"
  echo "      9 字段: book_title / summary / theme / characters / relationships / awards / author / other_works / quotes"
  echo ""
  echo "      骨架版（无 LLM 抽取）: ${wfile%.json}_extracted.json 不存在时，render 会失败并提示。"
  echo ""

  if [[ ! -f "${wfile%.json}_extracted.json" ]]; then
    echo "⚠️  未找到 ${wfile%.json}_extracted.json"
    echo "    请在主对话里让 LLM 抽 9 字段并写入该文件，然后重跑："
    echo "    ./agent.sh render '$title'"
    exit 2
  fi

  # 3) 校验
  echo "[3/4] 校验..."
  python3 lib/llm_extract.py "${wfile%.json}_extracted.json" --lang "$lang" \
    --out "${wfile%.json}_normalized.json"

  # 4) 渲染
  echo "[4/4] 渲染..."
  local html_out="$REPORTS_DIR/${slug}-$(date +%Y-%m-%d).html"
  local chat_out="$REPORTS_DIR/chat-弹药库-${slug}-v1.md"
  python3 lib/render.py "${wfile%.json}_normalized.json" "$html_out" "$chat_out" \
    --sources-json "$wfile"

  echo ""
  echo "✅ 完成："
  echo "   HTML 报告: $html_out"
  echo "   弹药库:    $chat_out"
}

cmd_fetch() {
  local title="${1:?需要书名}"
  shift
  local author=""
  local lang="zh"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --author) author="$2"; shift 2;;
      --lang)   lang="$2"; shift 2;;
      *) echo "未知参数: $1"; exit 1;;
    esac
  done
  local slug wfile
  slug=$(slugify "$title" | tr ' ' '-')
  wfile="$WORK_DIR/${slug}.json"
  python3 lib/fetch.py "$title" --author "$author" --lang "$lang" --out "$wfile"
}

cmd_validate() {
  local title="${1:?需要书名}"
  shift
  local lang="zh"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --lang) lang="$2"; shift 2;;
      *) echo "未知参数: $1"; exit 1;;
    esac
  done
  local slug wfile
  slug=$(slugify "$title" | tr ' ' '-')
  wfile="$WORK_DIR/${slug}_extracted.json"
  if [[ ! -f "$wfile" ]]; then
    echo "❌ $wfile 不存在"
    exit 1
  fi
  python3 lib/llm_extract.py "$wfile" --lang "$lang" --out "$WORK_DIR/${slug}_normalized.json"
}

cmd_render() {
  local title="${1:?需要书名}"
  shift
  local html_out="" chat_out=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --html) html_out="$2"; shift 2;;
      --chat) chat_out="$2"; shift 2;;
      *) echo "未知参数: $1"; exit 1;;
    esac
  done
  local slug
  slug=$(slugify "$title" | tr ' ' '-')
  [[ -z "$html_out" ]] && html_out="$REPORTS_DIR/${slug}-$(date +%Y-%m-%d).html"
  [[ -z "$chat_out" ]] && chat_out="$REPORTS_DIR/chat-弹药库-${slug}-v1.md"
  local wfile="$WORK_DIR/${slug}_normalized.json"
  local sources="$WORK_DIR/${slug}.json"
  if [[ ! -f "$wfile" ]]; then
    echo "❌ $wfile 不存在，请先跑 validate"
    exit 1
  fi
  python3 lib/render.py "$wfile" "$html_out" "$chat_out" --sources-json "$sources"
  echo "✅ HTML 报告: $html_out"
  echo "✅ 弹药库:    $chat_out"
}

cmd_pdf() {
  local pdf="${1:?需要 PDF 路径}"
  shift
  local out=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --out) out="$2"; shift 2;;
      *) echo "未知参数: $1"; exit 1;;
    esac
  done
  [[ -z "$out" ]] && out="$WORK_DIR/$(basename "${pdf%.pdf}").pdf.json"
  python3 lib/pdf_extract.py "$pdf" --out "$out"
}

# 共用：拿到 9 字段 JSON 文本后，落盘 + validate + render
_apply_extracted() {
  local title="$1"
  local lang="$2"
  local json_text="$3"
  local slug
  slug=$(slugify "$title" | tr ' ' '-')
  local extracted="$WORK_DIR/${slug}_extracted.json"

  # 基础校验：必须是合法 JSON
  if ! echo "$json_text" | python3 -c "import json,sys; json.load(sys.stdin)" 2>/dev/null; then
    echo "❌ 剪贴板/stdin 内容不是合法 JSON"
    echo "   提示：主对话 LLM 输出后整段复制（包含 { ... }），不要漏首尾。"
    return 1
  fi
  echo "$json_text" > "$extracted"
  echo "✅ 已落盘 9 字段到: $extracted"

  # validate
  python3 lib/llm_extract.py "$extracted" --lang "$lang" \
    --out "$WORK_DIR/${slug}_normalized.json"

  # render（自动接 sources 数据如果有）
  local html_out="$REPORTS_DIR/${slug}-$(date +%Y-%m-%d).html"
  local chat_out="$REPORTS_DIR/chat-弹药库-${slug}-v1.md"
  local sources="$WORK_DIR/${slug}.json"
  local sources_arg=""
  if [[ -f "$sources" ]]; then
    sources_arg="--sources-json $sources"
  fi
  python3 lib/render.py "$WORK_DIR/${slug}_normalized.json" "$html_out" "$chat_out" $sources_arg
  echo "✅ HTML 报告: $html_out"
  echo "✅ 弹药库:    $chat_out"
}

cmd_from_clipboard() {
  local title="${1:?需要书名}"
  shift
  local lang="zh"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --lang) lang="$2"; shift 2;;
      *) echo "未知参数: $1"; exit 1;;
    esac
  done
  if ! command -v pbpaste >/dev/null 2>&1; then
    echo "❌ pbpaste 不存在（这不是 macOS？）"
    exit 1
  fi
  local text
  text=$(pbpaste)
  if [[ -z "$text" ]]; then
    echo "❌ 剪贴板是空的"
    exit 1
  fi
  _apply_extracted "$title" "$lang" "$text"
}

cmd_from_stdin() {
  local title="${1:?需要书名}"
  shift
  local lang="zh"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --lang) lang="$2"; shift 2;;
      *) echo "未知参数: $1"; exit 1;;
    esac
  done
  local text
  text=$(cat)
  if [[ -z "$text" ]]; then
    echo "❌ stdin 是空的"
    exit 1
  fi
  _apply_extracted "$title" "$lang" "$text"
}

# 主入口
if [[ $# -lt 1 ]]; then
  usage
  exit 1
fi

subcmd="$1"
shift
case "$subcmd" in
  book)             cmd_book "$@";;
  fetch)            cmd_fetch "$@";;
  validate)         cmd_validate "$@";;
  render)           cmd_render "$@";;
  pdf)              cmd_pdf "$@";;
  from-clipboard)   cmd_from_clipboard "$@";;
  from-stdin)       cmd_from_stdin "$@";;
  -h|--help|help) usage;;
  *) echo "未知子命令: $subcmd"; usage; exit 1;;
esac
