#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate intensive-reading source JSON without building HTML.

v4 adds four deterministic zero-token quality gates on top of reader_data.py:
1. Translation × context-sense cross-check across body, stems, AND options.
2. Inflection × context-POS conflict check (e.g. verb past-tense inflection
   on a noun/adj/int context sense like `initiate -> n. 新加入组织的人`).
3. Function-word & bizarre-POS check (e.g. `a -> abbr.`, `my -> int.`).
4. Vocab hygiene check (stray option letters `b/c/d`, possessive lemmas `X's`).

Usage:
  python3 validate.py data/article.json
  python3 validate.py data/*.json
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from reader_data import (
    compile_files,
    Problems,
    print_problems,
    TOKEN_RE,
    form_map,
    resolve_vocab_token,
)

ZH_SPLIT_RE = re.compile(r"[；;，,、。/（）()\[\]…\s·：:]+")
ZH_STOP_GLOSSES = {
    "人们", "事物", "事情", "东西", "地方", "时间", "方法", "方式",
    "自己", "他们", "我们", "你们", "这个", "那个", "这样", "那样",
    "可以", "能够", "可能", "应该", "需要", "开始", "成为", "进行",
    "表示", "认为", "发现", "提供", "使用", "工作", "生活", "问题",
    "结果", "部分", "方面", "情况", "意义", "意思", "关系", "影响",
    "注意", "比较", "非常", "完全", "一样", "不同", "主要", "重要",
    "普通", "一般", "通常", "经常", "有时", "已经", "正在", "将要",
    "虽然", "但是", "然而", "因此", "所以", "因为", "如果", "而且",
    "其他", "所有", "许多", "一些", "每个", "各种", "之间", "关于",
    "通过", "对于", "根据", "包括", "属于", "发生", "出现", "带来",
    "造成", "保持", "产生", "显示", "说明", "证明", "解释", "讨论",
}

VERB_LABELS = {"过去式", "过去分词", "现在分词", "第三人称单数", "过去式/过去分词"}
NOUN_LABELS = {"复数"}
ADJ_LABELS = {"比较级", "最高级"}

FUNCTION_VALID_POS = {
    "a": {"art."}, "an": {"art."}, "the": {"art."},
    "i": {"pron."}, "me": {"pron."}, "my": {"pron.", "det."},
    "we": {"pron."}, "us": {"pron."}, "our": {"pron.", "det."},
    "you": {"pron."}, "your": {"pron.", "det."},
    "he": {"pron."}, "him": {"pron."}, "his": {"pron.", "det."},
    "she": {"pron."}, "her": {"pron.", "det."},
    "it": {"pron."}, "its": {"pron.", "det."},
    "they": {"pron."}, "them": {"pron."}, "their": {"pron.", "det."},
    "and": {"conj."}, "or": {"conj."}, "but": {"conj.", "prep.", "adv."},
    "of": {"prep."}, "to": {"prep.", "inf.", "adv."}, "in": {"prep.", "adv."},
    "on": {"prep.", "adv."}, "at": {"prep."}, "for": {"prep.", "conj."},
    "with": {"prep."}, "by": {"prep.", "adv."}, "from": {"prep."},
    "into": {"prep."}, "without": {"prep."}, "among": {"prep."}, "between": {"prep."},
    "am": {"v.", "aux."}, "is": {"v.", "aux."}, "are": {"v.", "aux."},
    "was": {"v.", "aux."}, "were": {"v.", "aux."}, "be": {"v.", "aux."},
    "not": {"adv."}, "no": {"adv.", "adj.", "det."},
}
ALLOWED_ABBR = {"mit", "ai", "dr", "mr", "mrs", "ms", "st", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sept", "sep", "oct", "nov", "dec", "tv", "uk", "us", "usa", "un", "eu", "phd", "ceo", "diy", "vr", "ar", "gps", "dna", "pm", "am", "etc", "eg", "ie", "vs"}


def zh_core_terms(zh: str) -> list[str]:
    if not zh:
        return []
    cleaned = re.sub(r"[（(][^）)]*[）)]", " ", zh)
    terms = []
    for piece in ZH_SPLIT_RE.split(cleaned):
        piece = piece.strip("的了地得着过使把被让给向从到在为")
        if len(piece) >= 2 and re.fullmatch(r"[\u4e00-\u9fff]+", piece):
            if piece not in ZH_STOP_GLOSSES and piece not in terms:
                terms.append(piece)
    return terms


def iter_all_contexts(article: dict):
    """Yield (loc, en, zh) across body sentences, stems, options, and gap options."""
    for s in article.get("sentences") or []:
        yield s.get("id", "s?"), s.get("text", ""), s.get("translation", "")
    for q in article.get("questions") or []:
        num = q.get("number", "?")
        if q.get("stem"):
            yield f"Q{num}.stem", q.get("stem", ""), q.get("stemTranslation", "")
        for opt in q.get("options") or []:
            yield f"Q{num}.{opt.get('id', '?')}", opt.get("text", ""), opt.get("translation", "")
    for gap_key in ("sevenChooseFive", "gaps"):
        blk = article.get(gap_key) or {}
        for opt in blk.get("options") or []:
            yield f"{gap_key}.{opt.get('id', '?')}", opt.get("text", ""), opt.get("translation", "")


def run_v4_semantic_checks(article: dict, problems: Problems) -> None:
    art_id = article.get("id", "?")
    vocab = article.get("vocab") or {}
    forms = form_map(vocab, Problems(), art_id)
    override_lemmas = {
        ov.get("surface", "").lower() for ov in (article.get("senseOverrides") or [])
    }

    # --- Gate 2, 3, 4: per-vocab-entry checks ---
    for lemma, entry in vocab.items():
        w = f"{art_id}.vocab.{lemma}"
        # Gate 4a: stray option letters
        if lemma in {"b", "c", "d", "e", "f", "g"}:
            problems.error(w, "疑似试题选项标号混入词表，请删除该词条")
            continue
        # Gate 4b: possessive as separate lemma
        if lemma.endswith("'s") or lemma.endswith("’s"):
            problems.error(w, "所有格不应单独建词条，请归入基词（reader_data 已自动支持所有格回退）")

        pos_list = entry.get("pos") or []
        all_senses = []
        chosen = None
        for pi, pb in enumerate(pos_list):
            p_name = pb.get("pos") or ""
            for si, s in enumerate(pb.get("senses") or []):
                all_senses.append((pi == 0 and si == 0, p_name, s))
                if s.get("context") and chosen is None:
                    chosen = (pi == 0 and si == 0, p_name, s)
        if not chosen:
            continue
        _, ctx_pos, ctx_sense = chosen

        # Gate 3: function-word & bizarre-POS check
        if lemma in FUNCTION_VALID_POS and ctx_pos not in FUNCTION_VALID_POS[lemma]:
            problems.error(
                w,
                f"高频功能词本文义词性异常：标为 {ctx_pos} '{ctx_sense.get('zh')}'，"
                f"应为 {'/'.join(sorted(FUNCTION_VALID_POS[lemma]))}",
            )
        elif ctx_pos == "abbr." and lemma not in ALLOWED_ABBR:
            problems.error(w, f"普通词本文义被误标为缩写 abbr. '{ctx_sense.get('zh')}'")
        elif ctx_pos == "int." and lemma in {"my", "come", "goodness", "well", "why", "now", "say", "look"}:
            problems.error(w, f"本文义被误标为感叹词 int. '{ctx_sense.get('zh')}'，请改选常规词性")

        # Gate 2: inflection × context-POS conflict check
        # Only fires if the lemma has NO senseOverrides and its inflections are exclusively verb/noun/adj
        infls = entry.get("inflections") or []
        labels = {i.get("label") for i in infls if i.get("label")}
        if labels and lemma not in override_lemmas:
            has_v_pos = any(p == "v." for _, p, _ in all_senses)
            has_n_pos = any(p == "n." for _, p, _ in all_senses)
            has_a_pos = any(p in ("adj.", "adv.") for _, p, _ in all_senses)
            if labels.issubset(VERB_LABELS) and has_v_pos and ctx_pos not in ("v.", "aux.", "modal v."):
                forms_str = "/".join(i["form"] for i in infls)
                problems.error(
                    w,
                    f"屈折形式 [{forms_str}] 为动词变化，但本文义却标在 {ctx_pos} '{ctx_sense.get('zh')}' 上（请改选 v. 义项或补 senseOverrides）",
                )
            elif labels.issubset(NOUN_LABELS) and has_n_pos and ctx_pos != "n.":
                forms_str = "/".join(i["form"] for i in infls)
                problems.error(
                    w,
                    f"屈折形式 [{forms_str}] 为名词复数，但本文义却标在 {ctx_pos} '{ctx_sense.get('zh')}' 上（请改选 n. 义项或补 senseOverrides）",
                )
            elif labels.issubset(ADJ_LABELS) and has_a_pos and ctx_pos not in ("adj.", "adv."):
                forms_str = "/".join(i["form"] for i in infls)
                problems.error(
                    w,
                    f"屈折形式 [{forms_str}] 为比较级/最高级，但本文义却标在 {ctx_pos} '{ctx_sense.get('zh')}' 上",
                )

    # --- Gate 1: Translation × context-sense cross-check across body, stems, and options ---
    checked: set[tuple[str, str]] = set()
    for loc, en, zh in iter_all_contexts(article):
        if not zh:
            continue
        for m in TOKEN_RE.finditer(en or ""):
            lemma, _ = resolve_vocab_token(m.group(0).lower(), vocab, forms)
            if not lemma or (lemma, loc) in checked:
                continue
            checked.add((lemma, loc))

            entry = vocab.get(lemma)
            if not entry:
                continue
            pos_list = entry.get("pos") or []
            all_senses = []
            chosen = None
            for pi, pb in enumerate(pos_list):
                p_name = pb.get("pos") or ""
                for si, s in enumerate(pb.get("senses") or []):
                    item = (pi == 0 and si == 0, p_name, s)
                    all_senses.append(item)
                    if s.get("context") and chosen is None:
                        chosen = item
            if len(all_senses) < 2 or not chosen:
                continue
            is_first, _, chosen_sense = chosen
            if not is_first:
                continue

            first_terms = zh_core_terms(chosen_sense.get("zh") or "")
            if not first_terms or any(t in zh for t in first_terms):
                continue

            alt_hits = []
            for alt_is_first, alt_pos, alt_sense in all_senses:
                if alt_is_first:
                    continue
                alt_terms = zh_core_terms(alt_sense.get("zh") or "")
                if any(t in zh for t in alt_terms):
                    alt_hits.append(f"{alt_sense.get('id')}({alt_pos}:{alt_sense.get('zh')})")

            if alt_hits:
                problems.error(
                    f"{art_id}.vocab.{lemma} ({loc})",
                    f"本文义标为首义项 '{chosen_sense.get('zh')}'，但该处译文未含该义项，"
                    f"反而命中了其他义项 {' / '.join(alt_hits)}（疑为默认兜底错标，请复核）",
                )


def main() -> int:
    parser = argparse.ArgumentParser(description="校验英语精读数据。")
    parser.add_argument("sources", nargs="+")
    parser.add_argument("--no-sense-check", action="store_true", help="跳过 v4 语境与词性交叉校验")
    args = parser.parse_args()

    paths = []
    for s in args.sources:
        p = Path(s).expanduser()
        if not p.exists():
            print(f"ERROR 文件不存在：{p}", file=sys.stderr)
            return 2
        paths.append(p)

    problems = Problems()
    articles, problems = compile_files(paths, problems, strict_quality=True)

    if not args.no_sense_check:
        for a in articles:
            run_v4_semantic_checks(a, problems)

    print_problems(problems)

    if problems.errors:
        print(f"\n失败：{len(problems.errors)} 个错误，{len(problems.warnings)} 条警告。", file=sys.stderr)
        return 1

    print(f"通过：{len(articles)} 篇文章。")
    for a in articles:
        phrase_count = len(a.get("occurrences", {}))
        print(f"  - {a['id']}: {a['wordCount']} 词 / {a['sentenceCount']} 句 / "
              f"{phrase_count} 个短语实例 / {len(a['vocab'])} 个词条 / "
              f"{len(a['segments'])} 个渲染分段")
        missing = [t["text"] for t in a["tokens"] if not t.get("vocab") or not t.get("sense")]
        if missing:
            print(f"    ERROR 未解析单词：{missing[:8]}", file=sys.stderr)
            return 1
        empty = [o["occId"] for o in a["occurrences"].values() if not o.get("tokenIndices")]
        if empty:
            print(f"    ERROR 空短语实例：{empty}", file=sys.stderr)
            return 1
    if problems.warnings:
        print(f"警告：{len(problems.warnings)} 条，请人工复核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
