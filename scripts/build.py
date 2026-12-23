#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a self-contained offline HTML reader from intensive-reading JSON.

Usage:
  python3 build.py data/article.json --out dist/article.html
  python3 build.py data/a.json data/b.json --out dist/collection.html
  python3 build.py data/article.json --validate-only
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from reader_data import compile_files, Problems, print_problems

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = SKILL_DIR / "assets" / "template"


def json_for_script(value) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    # Prevent a literal </script> from closing the data block, and escape the
    # two JavaScript line separators that are legal JSON but awkward in HTML.
    text = text.replace("</", "<\\/")
    text = text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return text


def load_dict_payload(include_dict: bool) -> dict:
    if not include_dict:
        return {}
    dict_path = SKILL_DIR / "dict" / "dict_base.json"
    if not dict_path.exists():
        return {}
    return json.loads(dict_path.read_text(encoding="utf-8"))


def render(payload: dict, title: str, dict_payload: dict | None = None) -> str:
    template = (TEMPLATE_DIR / "reader.html").read_text(encoding="utf-8")
    css = (TEMPLATE_DIR / "reader.css").read_text(encoding="utf-8")
    js = (TEMPLATE_DIR / "reader.js").read_text(encoding="utf-8")
    html = template.replace("{{DOC_TITLE}}", title)
    html = html.replace("{{APP_CSS}}", css)
    html = html.replace("{{APP_JS}}", js)
    html = html.replace("{{ARTICLE_JSON}}", json_for_script(payload))
    html = html.replace("{{DICT_JSON}}", json_for_script(dict_payload or {}))
    if "{{" in html:
        raise RuntimeError("模板中仍有未替换的占位符")
    return html


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an offline English intensive-reading HTML.")
    parser.add_argument("sources", nargs="+", help="一个或多个 source JSON 文件")
    parser.add_argument("--out", help="输出 HTML 路径")
    parser.add_argument("--title", default="", help="页面总标题（合集时使用）")
    parser.add_argument("--validate-only", action="store_true", help="只校验并编译，不生成 HTML")
    parser.add_argument("--pretty", action="store_true", help="输出带缩进的 JSON（调试用）")
    parser.add_argument("--no-dict", action="store_true", help="不内嵌离线 7,000 词词库（减小文件体积）")
    args = parser.parse_args()

    paths = []
    for s in args.sources:
        p = Path(s).expanduser()
        if not p.exists():
            print(f"ERROR 文件不存在：{p}", file=sys.stderr)
            return 2
        paths.append(p)

    problems = Problems()
    articles, problems = compile_files(paths, problems)
    print_problems(problems)
    if problems.errors:
        print(f"\n校验失败：{len(problems.errors)} 个错误，未生成 HTML。", file=sys.stderr)
        return 1
    if not articles:
        print("没有可用文章。", file=sys.stderr)
        return 1

    total_words = sum(a.get("wordCount", 0) for a in articles)
    total_sentences = sum(a.get("sentenceCount", 0) for a in articles)
    total_phrases = sum(len(a.get("occurrences", {})) for a in articles)
    total_vocab = sum(len(a.get("vocab", {})) for a in articles)
    print(f"校验通过：{len(articles)} 篇文章，{total_words} 词，{total_sentences} 句，"
          f"{total_phrases} 个短语实例，{total_vocab} 个词条。")
    if problems.warnings:
        print(f"警告：{len(problems.warnings)} 条（不阻止构建，请人工复核）。")

    if args.validate_only:
        for a in articles:
            print(f"  - {a['id']}: {a['wordCount']} words / {a['sentenceCount']} sentences / "
                  f"{len(a['occurrences'])} phrase occurrences / {len(a['vocab'])} vocab entries")
        return 0

    if not args.out:
        print("ERROR 需要 --out 指定输出文件（或使用 --validate-only）。", file=sys.stderr)
        return 2

    title = args.title or (articles[0]["title"] + (f" 等 {len(articles)} 篇" if len(articles) > 1 else ""))
    title = title + " · 英语精读"
    built_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    payload = {
        "schemaVersion": 1,
        "generator": "english-intensive-reading-skill",
        "builtAt": built_at,
        "articles": articles,
    }
    if args.pretty:
        payload["articles"] = articles
    dict_payload = load_dict_payload(not args.no_dict)
    html = render(payload, title, dict_payload)

    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    size = out.stat().st_size
    print(f"已生成：{out}（{size / 1024:.1f} KB）")
    print(f"篇目：{'、'.join(a['title'] for a in articles)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
