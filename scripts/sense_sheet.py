#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export a compact disambiguation sheet covering body, stems, and options.

Supports three modes:
1. `--prefill` : Deterministic, zero-token pre-pass that marks `context: true`
   on single-sense words, closed-class function words, and words uniquely locked
   by verb/noun inflections + translation hit (while NEVER blindly defaulting
   genuinely ambiguous multi-sense words to senses[0]).
2. Default     : Export a compact table (`lemma | loc | en | zh | candidates`)
   for multi-sense words (use `--only-unset` right after `--prefill` to review
   only the remaining ambiguous words).
3. `--apply`   : Apply an explicit `{lemma: sense_id}` JSON mapping back to the
   article JSON and print a checklist of non-first senses for 熟词生义 review.

Usage:
  python3 scripts/sense_sheet.py data/articles/reading-d.json --prefill
  python3 scripts/sense_sheet.py data/articles/reading-d.json --only-unset -o work/senses_d.txt
  python3 scripts/sense_sheet.py data/articles/reading-d.json --apply work/senses_d_map.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKILL_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_SCRIPTS))
from reader_data import TOKEN_RE, form_map, Problems, resolve_vocab_token  # noqa: E402

VERB_LABELS = {"过去式", "过去分词", "现在分词", "第三人称单数", "过去式/过去分词"}
NOUN_LABELS = {"复数"}
ADJ_LABELS = {"比较级", "最高级"}

FUNCTION_PREFERRED_POS = {
    "a": "art.", "an": "art.", "the": "art.",
    "i": "pron.", "me": "pron.", "my": "pron.", "we": "pron.", "us": "pron.", "our": "pron.",
    "you": "pron.", "your": "pron.", "he": "pron.", "him": "pron.", "his": "pron.",
    "she": "pron.", "her": "pron.", "it": "pron.", "its": "pron.",
    "they": "pron.", "them": "pron.", "their": "pron.",
    "this": "pron.", "that": "pron.", "these": "pron.", "those": "pron.",
    "who": "pron.", "whom": "pron.", "whose": "pron.", "which": "pron.", "what": "pron.",
    "and": "conj.", "or": "conj.", "but": "conj.", "if": "conj.", "because": "conj.",
    "while": "conj.", "although": "conj.", "though": "conj.", "unless": "conj.", "until": "conj.",
    "of": "prep.", "to": "prep.", "in": "prep.", "on": "prep.", "at": "prep.", "for": "prep.",
    "with": "prep.", "by": "prep.", "from": "prep.", "into": "prep.", "about": "prep.",
    "through": "prep.", "without": "prep.", "among": "prep.", "between": "prep.", "during": "prep.",
    "am": "v.", "is": "v.", "are": "v.", "was": "v.", "were": "v.", "be": "v.",
    "can": "modal v.", "could": "modal v.", "may": "modal v.", "might": "modal v.",
    "will": "modal v.", "would": "modal v.", "shall": "modal v.", "should": "modal v.", "must": "modal v.",
    "not": "adv.", "no": "adj.",
}

ZH_SPLIT_RE = re.compile(r"[；;，,、。/（）()\[\]…\s·：:]+")


def flatten_senses(entry: dict) -> list[tuple[str, dict]]:
    out = []
    for p in entry.get("pos") or []:
        pos = p.get("pos") or ""
        for s in p.get("senses") or []:
            out.append((pos, s))
    return out


def zh_terms(zh: str) -> list[str]:
    cleaned = re.sub(r"[（(][^）)]*[）)]", " ", zh or "")
    out = []
    for piece in ZH_SPLIT_RE.split(cleaned):
        piece = piece.strip("的了地得着过使把被让给向从到在为")
        if len(piece) >= 2 and re.fullmatch(r"[\u4e00-\u9fff]+", piece):
            out.append(piece)
    return out


def iter_contexts(data: dict):
    """Yield (loc, en_text, zh_text) across body sentences, stems, and options."""
    for s in data.get("sentences") or []:
        yield s.get("id", "s?"), s.get("text", ""), s.get("translation", "")
    for q in data.get("questions") or []:
        num = q.get("number", "?")
        if q.get("stem"):
            yield f"Q{num}.stem", q.get("stem", ""), q.get("stemTranslation", "")
        for opt in q.get("options") or []:
            yield f"Q{num}.{opt.get('id', '?')}", opt.get("text", ""), opt.get("translation", "")
    for gap_key in ("sevenChooseFive", "gaps"):
        blk = data.get(gap_key) or {}
        for opt in blk.get("options") or []:
            yield f"{gap_key}.{opt.get('id', '?')}", opt.get("text", ""), opt.get("translation", "")


def build_first_occ_map(data: dict) -> dict[str, tuple[str, str, str]]:
    vocab = data.get("vocab") or {}
    forms = form_map(vocab, Problems(), data.get("id", "art"))
    occ: dict[str, tuple[str, str, str]] = {}
    for loc, en, zh in iter_contexts(data):
        for m in TOKEN_RE.finditer(en or ""):
            vid, _ = resolve_vocab_token(m.group(0).lower(), vocab, forms)
            if vid and vid not in occ:
                occ[vid] = (loc, en, zh)
    return occ


def set_context_sense(entry: dict, target_id: str) -> None:
    for p in entry.get("pos") or []:
        for s in p.get("senses") or []:
            if s.get("id") == target_id:
                s["context"] = True
            else:
                s.pop("context", None)


def prefill_unambiguous(article_path: Path) -> None:
    """Deterministically set context: true ONLY when unambiguous; clear ambiguous defaults."""
    data = json.loads(article_path.read_text(encoding="utf-8"))
    vocab = data.get("vocab") or {}
    occ = build_first_occ_map(data)
    filled = 0
    left_unset = 0

    for lemma, entry in vocab.items():
        senses = flatten_senses(entry)
        if not senses:
            continue
        # 1. Single sense -> always unambiguous
        if len(senses) == 1:
            set_context_sense(entry, senses[0][1]["id"])
            filled += 1
            continue

        # 2. Closed-class function word -> preferred POS first sense
        if lemma in FUNCTION_PREFERRED_POS:
            pref = FUNCTION_PREFERRED_POS[lemma]
            cand = [s for pos, s in senses if pos == pref]
            if cand:
                set_context_sense(entry, cand[0]["id"])
                filled += 1
                continue

        # 3. Restrict candidate pool by inflection labels if exclusively verb/noun/adj
        infls = entry.get("inflections") or []
        labels = {i.get("label") for i in infls}
        pool = senses
        if labels and labels.issubset(VERB_LABELS):
            v_pool = [(pos, s) for pos, s in senses if pos in ("v.", "aux.", "modal v.")]
            if v_pool:
                pool = v_pool
        elif labels and labels.issubset(NOUN_LABELS):
            n_pool = [(pos, s) for pos, s in senses if pos == "n."]
            if n_pool:
                pool = n_pool
        elif labels and labels.issubset(ADJ_LABELS):
            a_pool = [(pos, s) for pos, s in senses if pos in ("adj.", "adv.")]
            if a_pool:
                pool = a_pool

        if len(pool) == 1:
            set_context_sense(entry, pool[0][1]["id"])
            filled += 1
            continue

        # 4. If exactly one sense in pool matches the sentence/stem/option translation verbatim
        if lemma in occ:
            _, _, zh = occ[lemma]
            if zh:
                hits = [s for _, s in pool if any(t in zh for t in zh_terms(s.get("zh", "")))]
                if len(hits) == 1:
                    set_context_sense(entry, hits[0]["id"])
                    filled += 1
                    continue

        # Otherwise leave existing explicit context if already set, or count as unset
        if any(s.get("context") for _, s in senses):
            pass
        else:
            left_unset += 1

    article_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"预填完成 {article_path.name}：自动锁定 {filled} 个无歧义词条，剩余 {left_unset} 个多义词待人工选义。")


def export_sheet(article_path: Path, only_unset: bool = False) -> str:
    data = json.loads(article_path.read_text(encoding="utf-8"))
    vocab = data.get("vocab") or {}
    occ = build_first_occ_map(data)

    lines = [
        f"# {data.get('id', article_path.stem)} — 多义词选义表（覆盖正文 + 题干 + 选项）",
        "# 格式：lemma | 位置 | 英文原句 | 中文译文 | 候选义项 [*表示当前context]",
        "# 回填 JSON：{\"film\": \"film-n-2\", \"initiate\": \"initiate-v-1\"}",
        "",
    ]
    count = 0
    for lemma, entry in sorted(vocab.items()):
        senses = flatten_senses(entry)
        if len(senses) < 2:
            continue
        if only_unset and any(s.get("context") for _, s in senses):
            continue
        loc, en, zh = occ.get(lemma, ("?", "", ""))
        opts = " | ".join(
            f"{'*' if s.get('context') else ''}{s['id']}({pos}):{s.get('zh', '')}"
            for pos, s in senses
        )
        lines.append(f"{lemma} | {loc} | {en.replace(chr(10), ' ')} | {zh.replace(chr(10), ' ')} | {opts}")
        count += 1

    lines.insert(3, f"# 共 {count} 个多义词")
    return "\n".join(lines)


def apply_mapping(article_path: Path, map_path: Path) -> None:
    data = json.loads(article_path.read_text(encoding="utf-8"))
    mapping = json.loads(map_path.read_text(encoding="utf-8"))
    vocab = data.get("vocab") or {}
    applied = 0
    non_first = []

    for lemma, target_id in mapping.items():
        entry = vocab.get(lemma)
        if not entry:
            print(f"WARN  词条不存在：{lemma}", file=sys.stderr)
            continue
        senses = flatten_senses(entry)
        ids = {s["id"] for _, s in senses}
        if target_id not in ids:
            print(f"ERROR 义项 ID 不存在：{lemma} -> {target_id}", file=sys.stderr)
            continue
        for pos_idx, p in enumerate(entry.get("pos") or []):
            for s_idx, s in enumerate(p.get("senses") or []):
                if s["id"] == target_id:
                    s["context"] = True
                    if (pos_idx, s_idx) != (0, 0) and not s.get("special"):
                        non_first.append(f"{lemma} ({target_id}: {s.get('zh', '')})")
                else:
                    s.pop("context", None)
        applied += 1

    article_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已更新 {article_path}：显式回填 {applied} 个词条的本文义。")
    if non_first:
        print("提示：以下词条选中了非首义项且未标 special（可判断是否补熟词生义对比）：")
        for item in non_first:
            print(f"  - {item}")


def main() -> int:
    ap = argparse.ArgumentParser(description="多义词无歧义预填、紧凑选义表导出与显式回填工具。")
    ap.add_argument("article", type=Path, help="article source JSON")
    ap.add_argument("--prefill", action="store_true", help="自动锁定单义词、功能词及无歧义词条")
    ap.add_argument("--only-unset", action="store_true", help="只导出尚未标 context 的多义词")
    ap.add_argument("-o", "--out", type=Path, help="导出选义表到文件（默认 stdout）")
    ap.add_argument("--apply", type=Path, help="回填 {lemma: sense_id} 映射 JSON")
    args = ap.parse_args()

    if not args.article.exists():
        print(f"ERROR 文件不存在：{args.article}", file=sys.stderr)
        return 2

    if args.prefill:
        prefill_unambiguous(args.article)
        if not args.out and not args.apply and not args.only_unset:
            return 0

    if args.apply:
        if not args.apply.exists():
            print(f"ERROR 映射文件不存在：{args.apply}", file=sys.stderr)
            return 2
        apply_mapping(args.article, args.apply)
        return 0

    sheet = export_sheet(args.article, only_unset=args.only_unset)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(sheet, encoding="utf-8")
        print(f"已写入 {args.out}")
    else:
        print(sheet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
