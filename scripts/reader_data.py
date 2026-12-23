#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate an intensive-reading source JSON and compile it into runtime data.

The source format uses quoted text for sentences, phrases and sentence
components.  This module resolves every quote to character offsets, so the
author never has to maintain brittle numeric offsets by hand.

Python 3.9, standard library only.
"""

from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

SCHEMA_VERSION = 1
TOKEN_RE = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")
MARKER_RE = re.compile(r"\[\[(\d+)\]\]")
WS_RE = re.compile(r"\s+")

ARTICLE_KINDS = ("reading", "seven-choose-five", "cloze", "bank", "grammar")
SHARED_OPTION_KINDS = ("seven-choose-five", "bank")
GAP_KINDS = ("seven-choose-five", "cloze", "bank", "grammar")
KIND_LABELS = {
    "reading": "阅读",
    "seven-choose-five": "七选五",
    "cloze": "完形填空",
    "bank": "选句填空",
    "grammar": "语法填空",
}

PHRASE_PRIORITY = {
    "idiom": 1,
    "phrasal-verb": 2,
    "collocation": 3,
    "pattern": 4,
    "rhetoric": 5,
    "discourse": 6,
}

REQUIRED_SUMMARY = ("mainIdea", "coreContent", "attitude", "conclusion")

# --- v3 quality gate -------------------------------------------------------
# A small closed list keeps the collocation check predictable: only verbs a
# learner is expected to meet in every paper are required to carry collocations.
HIGH_FREQ_VERBS = {
    "make", "take", "get", "give", "go", "come", "see",
    "look", "find", "keep", "put", "turn", "bring", "hold", "set", "run",
    "play", "work", "help", "show", "move", "live", "believe", "feel",
    "become", "leave", "start", "need", "want", "know", "think", "say",
    "tell", "ask", "try", "use", "call", "change", "grow", "open", "close",
    "break", "build", "carry", "catch", "cause", "choose", "continue",
    "create", "decide", "develop", "die", "drive", "drop", "eat", "expect",
    "fall", "fight", "follow", "forget", "hear", "increase", "join", "learn",
    "lose", "mean", "meet", "offer", "pay", "pick", "provide", "reach",
    "read", "receive", "remember", "return", "rise", "seem", "sell", "send",
    "serve", "spend", "stand", "stay", "stop", "support", "talk",
    "understand", "watch", "win", "write", "allow", "appear", "apply",
    "arrive", "avoid", "compare", "consider", "cover", "deal", "enjoy",
    "enter", "explain", "face", "fail", "fill", "finish", "fit", "happen",
    "improve", "include", "introduce", "lead", "manage", "matter", "notice",
    "pass", "prepare", "prevent", "produce", "protect", "prove", "raise",
    "recognise", "recognize", "reduce", "remain", "replace", "require",
    "share", "solve", "succeed", "suggest", "treat", "wonder",
}

# Dictionary artefacts that must never reach a learner-facing gloss: former
# ECDICT-style domain tags, bare part-of-speech tokens and detached "人名".
DIRTY_ZH_TAG = re.compile(r"\[[^\]]{1,24}\]")
DIRTY_ZH_POS = re.compile(
    r"(?:^|[，,；;、\s/])(?:vt|vi|ad|adv|adj|n|v|prep|conj|pron|num|art|aux)\.(?=[，,；;、\s]|$)"
)
DIRTY_ZH_NAME = re.compile(
    r"(?:^|[，,；;、\s])人名(?=[，,；;、\s]|$)|威妥玛|\(姓\)|（姓）|"
    r"^\s*[（(][美英法德日俄意西荷拉老柬缅韩澳加古印阿波瑞挪丹芬土希中、·\s]{1,16}[）)]\s*[\u4e00-\u9fff·]{1,6}\s*$"
)
BAD_IPA = re.compile(r"əj")

ASCII_LETTER = re.compile(r"[A-Za-z]")


class Problems:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, msg: str) -> None:
        self.errors.append(f"{where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        self.warnings.append(f"{where}: {msg}")

    def extend(self, other: "Problems") -> None:
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)


def as_text(value) -> str:
    return value if isinstance(value, str) else ""


def require(problems: Problems, where: str, obj: dict, keys: list[str]) -> None:
    for key in keys:
        if key not in obj or obj[key] is None or obj[key] == "":
            problems.error(where, f"缺少必填字段 {key}")


def norm_ws(text: str) -> str:
    return WS_RE.sub("", text)


# Typographic variants that may differ between the PDF and the transcription.
# Evidence lookup ignores them so a correct quote is never rejected over a
# curly apostrophe or an en dash.
EVIDENCE_MAP = str.maketrans({
    "’": "'", "‘": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"',
    "–": "-", "—": "-", "−": "-",
})


def evidence_key(text: str) -> str:
    """Normalise a string for evidence lookup: no whitespace, no quote/dash variants."""
    return WS_RE.sub("", as_text(text).translate(EVIDENCE_MAP)).lower()


def evidence_blocks(article: dict) -> list[str]:
    """Every block of printed text an answer may cite: paragraphs, tables."""
    blocks = []
    for p in article.get("paragraphs", []) or []:
        if isinstance(p, dict) and isinstance(p.get("text"), str):
            blocks.append(p["text"])
    for t in article.get("tables", []) or []:
        if not isinstance(t, dict):
            continue
        blocks.extend(x for x in t.get("headers", []) or [] if isinstance(x, str))
        for row in t.get("rows", []) or []:
            blocks.extend(x for x in row if isinstance(x, str))
    return blocks


def locate_evidence(quote: str, blocks: list[str]) -> str:
    """Return the first block containing the quote, or "" when it is not printed."""
    key = evidence_key(quote)
    if not key:
        return ""
    for block in blocks:
        if key in evidence_key(block):
            return block
    return ""


def resolve_vocab_token(low: str, vocab: dict, forms: dict) -> tuple[str | None, str]:
    """Resolve a lowercased token to (vocab_id, form_label), normalizing curly apostrophes and 's."""
    if low in vocab:
        return low, ""
    form = forms.get(low)
    if form:
        return form["vocab"], form["label"]
    norm = low.replace("\u2019", "'")
    if norm != low:
        if norm in vocab:
            return norm, ""
        form = forms.get(norm)
        if form:
            return form["vocab"], form["label"]
    if norm.endswith("'s") and len(norm) > 2:
        base = norm[:-2]
        if base in vocab:
            return base, "所有格"
        form = forms.get(base)
        if form:
            return form["vocab"], "所有格"
    return None, ""


def tokenize(paragraph: str) -> list[dict]:
    return [
        {"text": m.group(0), "start": m.start(), "end": m.end()}
        for m in TOKEN_RE.finditer(paragraph)
    ]


def find_occurrences(text: str, quote: str) -> list[tuple[int, int]]:
    """Every non-overlapping-by-start occurrence, in reading order."""
    out: list[tuple[int, int]] = []
    if not quote:
        return out
    idx = text.find(quote)
    while idx >= 0:
        out.append((idx, idx + len(quote)))
        idx = text.find(quote, idx + 1)
    return out


def has_word_boundary(text: str, start: int, end: int) -> bool:
    """A quoted part may not start or end inside an English word.

    'is' inside 'This' fails, 'you' inside 'your' fails. Punctuation edges are
    always fine, so parts such as '’ll' or '[[48]]' pass.
    """
    if start < 0 or end > len(text) or start >= end:
        return False
    if start > 0 and ASCII_LETTER.match(text[start - 1]) and ASCII_LETTER.match(text[start]):
        return False
    if end < len(text) and ASCII_LETTER.match(text[end]) and ASCII_LETTER.match(text[end - 1]):
        return False
    return True


def resolve_quoted(text: str, quote: str, where: str, problems: Problems, cursor: int = 0,
                   boundary: bool = False) -> tuple[int, int]:
    if not isinstance(quote, str) or not quote:
        problems.error(where, "引用文本必须是非空字符串")
        return (-1, -1)
    occurrences = find_occurrences(text, quote)
    if not occurrences:
        problems.error(where, f"引用文本未在上级文本中找到：{quote!r}")
        return (-1, -1)
    if boundary:
        valid = [o for o in occurrences if has_word_boundary(text, o[0], o[1])]
        after = [o for o in valid if o[0] >= cursor]
        if after:
            return after[0]
        if valid:
            return valid[0]
        # No whole-word occurrence exists. Keep the historical best guess; the
        # quality gate reports the boundary error instead of silently shifting.
    idx = text.find(quote, cursor)
    if idx < 0:
        idx = text.find(quote)
    return idx, idx + len(quote)


def resolve_component_parts(text: str, comp: dict, min_start: int = 0) -> tuple[list[dict], str]:
    """Resolve a component's parts with ordering and whole-word rules.

    Returns (parts, error). ``error`` is empty when the resolution is unique.
    A component whose part text occurs several times is rejected unless its
    ``frag`` pins the intended interval or the surrounding parts leave only one
    possible reading.
    """
    raw_parts = [p for p in (comp.get("parts") or []) if isinstance(p, str) and p]
    if not raw_parts:
        return [], "parts 必须是非空字符串数组"
    frag_range = None
    frag = comp.get("frag")
    if isinstance(frag, str) and frag:
        occs = [o for o in find_occurrences(text, frag) if has_word_boundary(text, o[0], o[1])]
        if occs:
            frag_range = occs[0]

    def solve(first_offset: int) -> list[tuple[int, int]] | None:
        out: list[tuple[int, int]] = []
        cursor = first_offset
        for pi, part in enumerate(raw_parts):
            if pi == 0:
                pos = first_offset
            else:
                cands = [o for o in find_occurrences(text, part)
                         if o[0] >= cursor and has_word_boundary(text, o[0], o[1])]
                if not cands:
                    return None
                pos = cands[0][0]
            if not has_word_boundary(text, pos, pos + len(part)):
                return None
            if frag_range and not (frag_range[0] <= pos and pos + len(part) <= frag_range[1]):
                return None
            out.append((pos, pos + len(part)))
            cursor = pos + len(part)
        return out

    first = raw_parts[0]
    candidates = [o for o in find_occurrences(text, first) if has_word_boundary(text, o[0], o[1])]
    if min_start:
        after_start = [o for o in candidates if o[0] >= min_start]
        if after_start:
            candidates = after_start
    if frag_range:
        inside = [o for o in candidates if frag_range[0] <= o[0] and o[1] <= frag_range[1]]
        if inside:
            candidates = inside
    solutions = []
    for cand in candidates:
        sol = solve(cand[0])
        if sol and sol not in solutions:
            solutions.append(sol)
    if not solutions:
        return [], f"成分 parts 无法按顺序在句中定位：{raw_parts!r}"
    if len(solutions) > 1:
        return [], (
            f"成分 parts 在句中存在多处可选位置，需写 frag 或加长 parts 明确指向：{raw_parts!r}"
        )
    sol = solutions[0]
    return [{"start": st, "end": en, "text": p} for (st, en), p in zip(sol, raw_parts)], ""



def index_senses(vocab: dict) -> dict:
    out = {}
    for pos in vocab.get("pos", []):
        for sense in pos.get("senses", []):
            if sense.get("id"):
                out[sense["id"]] = (pos.get("pos", ""), sense)
    return out


def default_sense(vocab: dict) -> str | None:
    for pos in vocab.get("pos", []):
        for sense in pos.get("senses", []):
            if sense.get("context"):
                return sense.get("id")
    for pos in vocab.get("pos", []):
        if pos.get("senses"):
            return pos["senses"][0].get("id")
    return None


def form_map(vocab_all: dict, problems: Problems, where: str) -> dict:
    out = {}
    for vid, entry in vocab_all.items():
        for inf in entry.get("inflections", []) or []:
            form = as_text(inf.get("form")).lower()
            label = as_text(inf.get("label")) or "屈折形式"
            if not form:
                problems.error(where, f"词条 {vid} 的屈折形式为空")
                continue
            if form in vocab_all:
                problems.error(where, f"屈折形式 {form!r} 与独立词条同名，无法消歧")
                continue
            if form in out and out[form]["vocab"] != vid:
                problems.error(where, f"屈折形式 {form!r} 同时映射到 {out[form]['vocab']} 和 {vid}")
                continue
            out[form] = {"vocab": vid, "label": label}
    return out


def is_modern(article: dict) -> bool:
    """schemaVersion 3: 释义与搭配只给意思，选项/题干带整句翻译，答案不再要求逐项解析。"""
    try:
        return int(article.get("schemaVersion", 1)) >= 3
    except (TypeError, ValueError):
        return False


def validate_vocab(article: dict, problems: Problems, where: str) -> dict:
    modern = is_modern(article)
    vocab = article.get("vocab")
    if not isinstance(vocab, dict) or not vocab:
        problems.error(where, "vocab 必须是非空对象")
        return {}
    all_ids = set()
    for vid, entry in vocab.items():
        w = f"{where}.vocab.{vid}"
        if not isinstance(entry, dict):
            problems.error(w, "词条必须是对象")
            continue
        if vid != vid.lower():
            problems.error(w, "词条键必须使用小写")
        require(problems, w, entry, ["lemma", "pos"])
        if not entry.get("ipa"):
            problems.warn(w, "缺少 IPA 音标（可留空，页面不显示）")
        pos_list = entry.get("pos")
        if not isinstance(pos_list, list) or not pos_list:
            problems.error(w, "pos 必须是非空数组")
            continue
        context_count = 0
        for pi, pos in enumerate(pos_list):
            pw = f"{w}.pos[{pi}]"
            if not isinstance(pos, dict) or not pos.get("pos"):
                problems.error(pw, "缺少词性标签 pos")
                continue
            senses = pos.get("senses")
            if not isinstance(senses, list) or not senses:
                problems.error(pw, "senses 必须是非空数组")
                continue
            for si, sense in enumerate(senses):
                sw = f"{pw}.senses[{si}]"
                required = ["id", "zh"] if modern else ["id", "zh", "en", "enZh"]
                require(problems, sw, sense, required)
                sid = sense.get("id")
                if sid:
                    if sid in all_ids:
                        problems.error(sw, f"义项 id 重复：{sid}")
                    all_ids.add(sid)
                if sense.get("en") and not sense.get("enZh"):
                    problems.error(sw, "提供例句时必须同时提供中文翻译 enZh")
                if sense.get("enZh") and not sense.get("en"):
                    problems.error(sw, "提供中文翻译时必须同时提供例句 en")
                if not modern and not sense.get("en"):
                    problems.error(sw, "每个义项必须提供英文例句")
                if not modern and not sense.get("enZh"):
                    problems.error(sw, "每个义项必须提供例句的中文翻译")
                if sense.get("context"):
                    context_count += 1
        if context_count > 1:
            problems.warn(w, "存在多个 context=true 的义项；运行时默认取第一个，重复语境请用 senseOverrides")
        if modern:
            total_senses = sum(len(pos.get("senses") or []) for pos in pos_list)
            function_pos = {"art.", "prep.", "pron.", "conj.", "det."}
            if total_senses < 2 and not any((pos.get("pos") or "") in function_pos for pos in pos_list):
                problems.warn(w, "只给了本文义；v3 建议再补 1–2 个常见义项（一行释义即可，不必配例句）")
        collocations = entry.get("collocations", []) or []
        if not isinstance(collocations, list):
            problems.error(w, "collocations 必须是数组")
        else:
            for ci, col in enumerate(collocations):
                cw = f"{w}.collocations[{ci}]"
                require(problems, cw, col, ["text", "zh"])
                if col.get("en") and not col.get("enZh"):
                    problems.error(cw, "搭配例句必须同时提供中文翻译 enZh")
    form_map(vocab, problems, where)
    return vocab


def validate_sentence_analysis(sentence: dict, where: str, problems: Problems) -> None:
    require(problems, where, sentence, ["id", "paragraphId", "text", "translation", "skeleton"])
    for key in ("grammar", "layers", "tips", "components"):
        if key in sentence and sentence[key] is not None and not isinstance(sentence[key], list):
            problems.error(f"{where}.{key}", "必须是数组")
    for i, comp in enumerate(sentence.get("components", []) or []):
        cw = f"{where}.components[{i}]"
        require(problems, cw, comp, ["role", "parts"])
        parts = comp.get("parts")
        if not isinstance(parts, list) or not parts:
            problems.error(cw, "parts 必须是非空数组")
    for i, g in enumerate(sentence.get("grammar", []) or []):
        require(problems, f"{where}.grammar[{i}]", g, ["title", "explain"])
    for i, layer in enumerate(sentence.get("layers", []) or []):
        require(problems, f"{where}.layers[{i}]", layer, ["label", "content"])


def validate_answer_provenance(problems: Problems, where: str, q: dict, letters: list[str], blocks: list[str],
                                require_reasons: bool = True, require_analysis: bool = True) -> None:
    """A printed answer must carry a source; legacy data also carries full analysis.

    schemaVersion 3 keeps the source (so an answer never appears from nowhere) and
    drops `why` / `reasons` / `quote`, which the reader no longer shows.
    """
    if not as_text(q.get("answerSource")).strip():
        problems.error(where, "有答案时必须注明 answerSource（原卷答案页或教师确认来源）")
    if not require_analysis:
        quote = q.get("quote")
        if as_text(quote).strip() and not locate_evidence(quote, blocks):
            problems.error(where, f"证据原文未在正文或表格中找到：{as_text(quote)[:60]!r}")
        return
    if not as_text(q.get("why")).strip():
        problems.error(where, "有答案时必须写正确项理由 why")
    reasons = q.get("reasons")
    if require_reasons:
        if not isinstance(reasons, dict):
            problems.error(where, "有答案时必须为每个选项提供 reasons（A–D 逐项辨析）")
        else:
            missing = [letter for letter in letters if not as_text(reasons.get(letter)).strip()]
            extra = [key for key in reasons if key not in letters]
            if missing:
                problems.error(where, f"reasons 缺少选项辨析：{missing}")
            if extra:
                problems.error(where, f"reasons 含不存在的选项：{extra}")
    quote = q.get("quote")
    if not as_text(quote).strip():
        problems.error(where, "有答案时必须给出证据原文 quote")
    elif not locate_evidence(quote, blocks):
        problems.error(where, f"证据原文未在正文或表格中找到：{as_text(quote)[:60]!r}")


def validate_grammar_question(problems: Problems, where: str, q: dict, blocks: list[str],
                              require_analysis: bool = True) -> None:
    hint = as_text(q.get("hint")).strip()
    if not hint:
        problems.warn(where, "该空无提示词（纯填空），hint 留空")
    answer = as_text(q.get("answer")).strip()
    if not answer:
        if q.get("answer") is None and as_text(q.get("answerNote")).strip():
            return
        problems.error(where, "语法填空必须给出 answer（无标答时可设 answer: null 并写明 answerNote）")
        return
    if not as_text(q.get("answerZh")).strip():
        problems.error(where, "语法填空必须写 answerZh（答案在句中的意思）")
    validate_answer_provenance(problems, where, q, [], blocks, require_reasons=False,
                               require_analysis=require_analysis)


def validate_grammar_hints(problems: Problems, where: str, questions: list[dict], paragraphs: list[dict]) -> None:
    text = "\n".join(as_text(p.get("text")) for p in paragraphs)
    for q in questions:
        hint = as_text(q.get("hint")).strip()
        number = q.get("number")
        if not isinstance(number, int):
            continue
        m = re.search(r"\[\[%d\]\]" % number, text)
        if not m:
            continue
        if not hint:
            # A printed bracket after the gap is the prompt word; leaving hint
            # empty would silently drop it, so that is an error. A gap with no
            # bracket at all is a pure fill-in and needs no hint.
            if re.match(r"\s*[(（]\s*[A-Za-z][A-Za-z'-]*\s*[)）]", text[m.end():m.end() + 24]):
                problems.error(f"{where}.q{number}", f"空位 [[{number}]] 后有提示词，必须写 hint")
            continue
        rest = text[m.end():m.end() + len(hint) + 12]
        if not re.match(r"\s*[(（]\s*" + re.escape(hint) + r"\s*[)）]", rest):
            problems.error(f"{where}.q{number}", f"空位 [[{number}]] 后找不到提示词（{hint}），括号内容须与原卷一致")


def validate_gap_block(problems: Problems, where: str, block, kind: str, markers: list[int], blocks: list[str],
                       modern: bool = False) -> None:
    if not isinstance(block, dict):
        if block is not None:
            problems.error(where, "必须是对象")
        else:
            problems.error(where, "缺少挖空数据块")
        return
    label = KIND_LABELS.get(kind, "选句填空")
    options = block.get("options")
    letters = []
    if not isinstance(options, list) or not options:
        problems.error(f"{where}.options", "必须是非空数组")
    else:
        letters = [o.get("id") for o in options if isinstance(o, dict)]
        if letters != [chr(ord("A") + i) for i in range(len(letters))]:
            problems.error(f"{where}.options", "选项 id 必须从 A 连续编号")
        for oi, o in enumerate(options):
            require(problems, f"{where}.options[{oi}]", o, ["id", "text", "translation"])
    blanks = block.get("blanks")
    if not isinstance(blanks, list) or not blanks:
        problems.error(f"{where}.blanks", "必须是非空数组")
        return
    available = block.get("answersAvailable")
    if available is None:
        available = all(b.get("answer") for b in blanks if isinstance(b, dict))
        block["answersAvailable"] = bool(available)
    numbers = []
    for bi, b in enumerate(blanks):
        bw = f"{where}.blanks[{bi}]"
        require(problems, bw, b, ["number"])
        numbers.append(b.get("number"))
        if available and not b.get("answer"):
            problems.error(bw, "answersAvailable=true 时每个空都必须有答案")
        if b.get("answer") and letters and b["answer"] not in letters:
            problems.error(bw, f"答案 {b.get('answer')} 不在选项中")
        if b.get("answer") and available and not as_text(b.get("why")).strip() and not modern:
            problems.error(bw, "有答案时必须写该空的线索说明 why")
        if not available:
            for field in ("answer", "why", "quote"):
                if b.get(field):
                    problems.error(bw, f"答案待核时不能填 {field}")
        if b.get("quote") and not locate_evidence(b["quote"], blocks):
            problems.error(bw, f"线索原文未在正文或表格中找到：{as_text(b.get('quote'))[:60]!r}")
    if len(numbers) != len(set(numbers)):
        problems.error(f"{where}.blanks", "blank number 重复")
    if sorted(numbers) != sorted(markers):
        problems.error(where, f"挖空标记 {sorted(markers)} 与 blanks {sorted(numbers)} 不一致")
    if available:
        used = [b.get("answer") for b in blanks if b.get("answer")]
        if len(used) != len(set(used)):
            problems.error(where, f"{label}每个空只能用一次，答案不得重复")
        if not as_text(block.get("answerSource")).strip():
            problems.error(where, "answersAvailable=true 时必须注明 answerSource")


def validate_option_phrases(problems: Problems, where: str, option: dict) -> None:
    phrases = option.get("phrases")
    if not phrases:
        return
    if not isinstance(phrases, list):
        problems.error(where, "phrases 必须是数组")
        return
    text = as_text(option.get("text"))
    for pi, ph in enumerate(phrases):
        pw = f"{where}.phrases[{pi}]"
        if not isinstance(ph, dict):
            problems.error(pw, "必须是对象")
            continue
        require(problems, pw, ph, ["display", "parts", "meaning"])
        parts = ph.get("parts")
        if not isinstance(parts, list) or not parts:
            problems.error(pw, "parts 必须是非空数组")
            continue
        cursor = 0
        for part in parts:
            if not isinstance(part, str) or not part:
                problems.error(pw, "parts 元素必须是非空字符串")
                continue
            idx = text.find(part, cursor)
            if idx < 0:
                problems.error(pw, f"短语 {part!r} 未在选项文本中找到")
            else:
                cursor = idx + len(part)
        if ph.get("kind") and ph["kind"] not in PHRASE_PRIORITY:
            problems.error(pw, f"未知短语类型：{ph['kind']}")
        if ph.get("examples") and not isinstance(ph["examples"], list):
            problems.error(pw, "examples 必须是数组")


def _quality_issue(problems: Problems, strict: bool, where: str, msg: str) -> None:
    if strict:
        problems.error(where, msg)
    else:
        problems.warn(where, msg)


def validate_quality_gate(article: dict, problems: Problems, strict: bool) -> None:
    """Schema-v3 quality rules.

    ``strict`` is what validate.py uses: every finding is an error that stops
    the gate. build.py runs the same checks as warnings, so a legacy paper can
    still be rebuilt while its content problems are reported.
    """
    w = as_text(article.get("id")) or "article"

    # 1. Every tip is a plain string. Object tips used to reach the browser and
    #    render as [object Object].
    for si, s in enumerate(article.get("sentences") or []):
        tips = s.get("tips")
        if tips is None:
            continue
        if not isinstance(tips, list):
            _quality_issue(problems, strict, f"{w}.sentences[{si}].tips", "tips 必须是字符串数组")
            continue
        for ti, tip in enumerate(tips):
            if not isinstance(tip, str):
                _quality_issue(
                    problems, strict, f"{w}.sentences[{si}].tips[{ti}]",
                    f"tips 元素必须是字符串，收到 {type(tip).__name__}；请只保留提示文字",
                )

    # 2. passage.structure has exactly one shape: title / paragraphs / summary.
    passage = article.get("passage") or {}
    for i, item in enumerate(passage.get("structure") or []):
        iw = f"{w}.passage.structure[{i}]"
        if not isinstance(item, dict):
            continue
        legacy = [k for k in ("paragraphId", "label", "role", "logic") if k in item]
        if legacy:
            _quality_issue(
                problems, strict, iw,
                f"旧版 structure 字段 {legacy} 不得混用；统一为 title / paragraphs / summary",
            )
        if not as_text(item.get("title")).strip():
            _quality_issue(problems, strict, iw, "缺少 title")
        if not isinstance(item.get("paragraphs"), list) or not item.get("paragraphs"):
            _quality_issue(problems, strict, iw, "paragraphs 必须是非空数组")
        if not as_text(item.get("summary")).strip():
            _quality_issue(problems, strict, iw, "缺少 summary")

    # 3. Sentence components: whole-word parts and unique position.
    for si, s in enumerate(article.get("sentences") or []):
        text = as_text(s.get("text"))
        for ci, comp in enumerate(s.get("components") or []):
            if not isinstance(comp, dict):
                continue
            resolved, err = resolve_component_parts(text, comp)
            if err:
                _quality_issue(problems, strict, f"{w}.{s.get('id')}.components[{ci}]", err)

    # 4. Vocabulary pollution, pos/form agreement and IPA anomalies.
    vocab = article.get("vocab") or {}
    for vid, entry in vocab.items():
        if not isinstance(entry, dict):
            continue
        vw = f"{w}.vocab.{vid}"
        ipa = as_text(entry.get("ipa"))
        if ipa and BAD_IPA.search(ipa):
            _quality_issue(problems, strict, vw, f"音标含异常字符 əj（应为 əʊ）：{ipa}")
        for pi, pos in enumerate(entry.get("pos") or []):
            if not isinstance(pos, dict):
                continue
            for si, sense in enumerate(pos.get("senses") or []):
                if not isinstance(sense, dict):
                    continue
                zh = as_text(sense.get("zh"))
                sw = f"{vw}.pos[{pi}].senses[{si}]"
                if DIRTY_ZH_TAG.search(zh):
                    _quality_issue(problems, strict, sw, f"释义残留词典领域标签：{zh}")
                if DIRTY_ZH_POS.search(zh):
                    _quality_issue(problems, strict, sw, f"释义残留裸词性标记：{zh}")
                if DIRTY_ZH_NAME.search(zh):
                    _quality_issue(problems, strict, sw, f"释义残留“人名”标签：{zh}")
        main_pos = as_text(((entry.get("pos") or [{}])[0] or {}).get("pos"))
        for ii, inf in enumerate(entry.get("inflections") or []):
            if not isinstance(inf, dict):
                continue
            label = as_text(inf.get("label"))
            if main_pos.startswith("n") and "第三人称单数" in label:
                _quality_issue(problems, strict, f"{vw}.inflections[{ii}]",
                               f"主词性为 {main_pos or 'n.'}，却标为“{label}”")
            if main_pos in ("v.", "vt.", "vi.") and label.strip() == "复数":
                _quality_issue(problems, strict, f"{vw}.inflections[{ii}]",
                               f"主词性为 {main_pos}，却标为“{label}”")

    # 5. Enrichment checks (warn only so personal-use builds stay fast).
    with_colloc = sum(1 for e in vocab.values() if isinstance(e, dict) and e.get("collocations"))
    if not with_colloc:
        problems.warn(f"{w}.vocab", "全篇 collocations 为空，建议为重点动词补上常用搭配")

    phrases = article.get("phrases") or {}
    if isinstance(phrases, dict) and phrases:
        missing_examples = []
        for pid, ph in phrases.items():
            if not isinstance(ph, dict):
                continue
            examples = ph.get("examples") or []
            if not examples:
                missing_examples.append(pid)
            for ei, ex in enumerate(examples):
                if not isinstance(ex, dict) or not as_text(ex.get("en")).strip() or not as_text(ex.get("zh")).strip():
                    _quality_issue(problems, strict, f"{w}.phrases.{pid}.examples[{ei}]",
                                   "短语例句必须同时有 en 和 zh")
        if missing_examples:
            problems.warn(f"{w}.phrases",
                          f"短语缺少双语例句：{missing_examples[:8]}")

    special_count = 0
    for entry in vocab.values():
        if not isinstance(entry, dict):
            continue
        for pos in entry.get("pos") or []:
            if not isinstance(pos, dict):
                continue
            for sense in pos.get("senses") or []:
                if isinstance(sense, dict) and as_text(sense.get("special")).strip():
                    special_count += 1
    if not special_count:
        # Not every article has a genuine 熟词生义; report it for review instead
        # of forcing authors to invent one.
        problems.warn(f"{w}.vocab", "全篇没有 special（熟词生义）标记；如确有熟词生义请补上")


def validate_article(article: dict, problems: Problems, strict_quality: bool = False) -> None:
    aid = as_text(article.get("id")) or "article"
    w = aid
    modern = is_modern(article)
    require(problems, w, article, ["id", "title", "level", "paragraphs", "sentences", "vocab", "phrases", "passage"])
    kind = article.get("kind", "reading")
    strict = article.get("schemaVersion", 1) >= 2
    if kind not in ARTICLE_KINDS:
        problems.error(w, "kind 必须是 " + " / ".join(ARTICLE_KINDS))

    source = article.get("source")
    if not isinstance(source, dict):
        problems.error(w, "缺少 source 对象（name/license）")
    else:
        require(problems, f"{w}.source", source, ["name", "license"])

    paragraphs = article.get("paragraphs")
    if not isinstance(paragraphs, list) or not paragraphs:
        problems.error(w, "paragraphs 必须是非空数组")
        return
    pids = set()
    for i, p in enumerate(paragraphs):
        pw = f"{w}.paragraphs[{i}]"
        require(problems, pw, p, ["id", "text"])
        if not isinstance(p.get("text"), str) or not p.get("text").strip():
            problems.error(pw, "段落文本为空")
        if p.get("id") in pids:
            problems.error(pw, f"段落 id 重复：{p.get('id')}")
        pids.add(p.get("id"))

    tables = article.get("tables", []) or []
    if not isinstance(tables, list):
        problems.error(w, "tables 必须是数组")
    else:
        for ti, table in enumerate(tables):
            tw = f"{w}.tables[{ti}]"
            require(problems, tw, table, ["afterParagraph", "headers", "rows"])
            if table.get("afterParagraph") not in pids:
                problems.error(tw, f"未知 afterParagraph：{table.get('afterParagraph')}")
            if not isinstance(table.get("headers"), list) or not table.get("headers"):
                problems.error(tw, "headers 必须是非空数组")
            if not isinstance(table.get("rows"), list) or not table.get("rows"):
                problems.error(tw, "rows 必须是非空数组")
            for ri, row in enumerate(table.get("rows", []) or []):
                if not isinstance(row, list) or len(row) != len(table.get("headers", [])):
                    problems.error(f"{tw}.rows[{ri}]", "行单元格数必须与表头一致")

    figures = article.get("figures", []) or []
    if not isinstance(figures, list):
        problems.error(w, "figures 必须是数组")
    else:
        for fi, fig in enumerate(figures):
            fw = f"{w}.figures[{fi}]"
            require(problems, fw, fig, ["afterParagraph", "file", "alt"])
            if fig.get("afterParagraph") not in pids:
                problems.error(fw, f"未知 afterParagraph：{fig.get('afterParagraph')}")
            rel = as_text(fig.get("file"))
            if rel:
                if Path(rel).is_absolute() or ".." in Path(rel).parts:
                    problems.error(fw, "配图路径必须是本篇 JSON 目录下的相对路径，且不能包含 ..")
                if Path(rel).suffix.lower() not in (".png", ".jpg", ".jpeg"):
                    problems.error(fw, "配图只接受 PNG 或 JPEG")

    sentences = article.get("sentences")
    if not isinstance(sentences, list) or not sentences:
        problems.error(w, "sentences 必须是非空数组")
        return
    sids = set()
    for i, s in enumerate(sentences):
        sv = f"{w}.sentences[{i}]"
        validate_sentence_analysis(s, sv, problems)
        if s.get("id") in sids:
            problems.error(sv, f"句子 id 重复：{s.get('id')}")
        sids.add(s.get("id"))
        if s.get("paragraphId") not in pids:
            problems.error(sv, f"未知 paragraphId：{s.get('paragraphId')}")
    vocab = validate_vocab(article, problems, w)

    phrases = article.get("phrases")
    if not isinstance(phrases, dict):
        problems.error(w, "phrases 必须是对象（可为空对象）")
        return
    for pid, ph in phrases.items():
        pw = f"{w}.phrases.{pid}"
        required = ["display", "kind", "contextMeaning", "occurrences"]
        if not modern:
            required = ["display", "kind", "contextMeaning", "structure", "usage", "examples", "occurrences"]
        require(problems, pw, ph, required)
        if ph.get("kind") not in PHRASE_PRIORITY:
            problems.error(pw, f"未知短语类型：{ph.get('kind')}")
        if not isinstance(ph.get("occurrences"), list) or not ph.get("occurrences"):
            problems.error(pw, "occurrences 必须是非空数组")
        for oi, occ in enumerate(ph.get("occurrences", []) or []):
            ow = f"{pw}.occurrences[{oi}]"
            require(problems, ow, occ, ["sentenceId", "parts"])
            if not isinstance(occ.get("parts"), list) or not occ.get("parts"):
                problems.error(ow, "parts 必须是非空数组")
            if occ.get("sentenceId") not in sids:
                problems.error(ow, f"未知 sentenceId：{occ.get('sentenceId')}")

    passage = article.get("passage")
    if not isinstance(passage, dict):
        problems.error(w, "缺少 passage 对象")
    else:
        summary = passage.get("summary")
        if not isinstance(summary, dict):
            problems.error(f"{w}.passage", "缺少 summary")
        else:
            require(problems, f"{w}.passage.summary", summary, list(REQUIRED_SUMMARY))
            limits = {"mainIdea": 60, "coreContent": 45, "attitude": 45, "conclusion": 45}
            for key, limit in limits.items():
                value = as_text(summary.get(key))
                if len(value) > limit:
                    problems.warn(f"{w}.passage.summary.{key}", f"超过 {limit} 字（当前 {len(value)} 字），建议压缩为提示")
        structure = passage.get("structure")
        if not isinstance(structure, list) or not structure:
            problems.error(f"{w}.passage", "structure 必须是非空数组")
        else:
            covered = set()
            for i, item in enumerate(structure):
                iw = f"{w}.passage.structure[{i}]"
                if not isinstance(item, dict):
                    problems.error(iw, "必须是对象")
                    continue
                if item.get("paragraphs"):
                    require(problems, iw, item, ["title", "paragraphs", "summary"])
                    if not isinstance(item["paragraphs"], list) or not item["paragraphs"]:
                        problems.error(iw, "paragraphs 必须是非空数组")
                        continue
                    for pid in item["paragraphs"]:
                        if pid not in pids:
                            problems.error(iw, f"未知 paragraphId：{pid}")
                        else:
                            covered.add(pid)
                elif item.get("paragraphId"):
                    require(problems, iw, item, ["paragraphId", "label", "summary", "role", "logic"])
                    if item["paragraphId"] not in pids:
                        problems.error(iw, f"未知 paragraphId：{item['paragraphId']}")
                    else:
                        covered.add(item["paragraphId"])
                else:
                    problems.error(iw, "必须给出 paragraphId 或 paragraphs")
            missing = pids - covered
            if missing:
                problems.error(f"{w}.passage", f"structure 未覆盖段落：{sorted(missing)}")
        diffs = passage.get("difficulties")
        if not isinstance(diffs, list) or not diffs:
            problems.error(f"{w}.passage", "difficulties 必须是非空数组")
        else:
            for i, d in enumerate(diffs):
                dw = f"{w}.passage.difficulties[{i}]"
                require(problems, dw, d, ["title", "body"])
                if d.get("paragraphId") and d.get("paragraphId") not in pids:
                    problems.error(dw, f"未知 paragraphId：{d.get('paragraphId')}")

    questions = article.get("questions")
    qlist = []
    missing_translation = []
    if questions is not None:
        qw = f"{w}.questions"
        blocks = evidence_blocks(article)
        if not isinstance(questions, list):
            problems.error(qw, "questions 必须是数组")
            questions = []
        nums = set()
        for qi, q in enumerate(questions):
            qiw = f"{qw}[{qi}]"
            if not isinstance(q, dict):
                problems.error(qiw, "题目必须是对象")
                continue
            if not isinstance(q.get("number"), int) or q["number"] < 1:
                problems.error(qiw, "number 必须是从 1 开始的整数")
                continue
            if q["number"] in nums:
                problems.error(qiw, f"题号重复：{q['number']}")
            nums.add(q["number"])
            qlist.append(q)
            if kind == "grammar":
                validate_grammar_question(problems, qiw, q, blocks, require_analysis=not modern)
                continue
            require(problems, qiw, q, ["stem"])
            if kind in SHARED_OPTION_KINDS:
                if q.get("options"):
                    problems.error(qiw, "共享选项题型的选项应放在挖空数据块中，题目里不要重复")
                continue
            opts = q.get("options")
            if not isinstance(opts, list) or len(opts) < 2:
                problems.error(qiw, "options 至少要有两项")
                continue
            letters = [o.get("id") for o in opts if isinstance(o, dict)]
            if letters != [chr(ord("A") + i) for i in range(len(letters))]:
                problems.error(qiw, "选项 id 必须从 A 连续编号")
                continue
            for oi, o in enumerate(opts):
                require(problems, f"{qiw}.options[{oi}]", o, ["id", "text"])
                if not as_text(o.get("translation")).strip():
                    if strict:
                        problems.error(f"{qiw}.options[{oi}]", "选项缺少中文翻译 translation")
                    else:
                        missing_translation.append(f"{q['number']}{o.get('id')}")
                validate_option_phrases(problems, f"{qiw}.options[{oi}]", o)
            if modern and not as_text(q.get("stemTranslation")).strip():
                problems.error(qiw, "题干缺少整句中文翻译 stemTranslation")
            if q.get("stemPhrases"):
                validate_option_phrases(problems, f"{qiw}.stemPhrases", {"text": q.get("stem"), "phrases": q["stemPhrases"]})
            ans = q.get("answer")
            if ans is not None and ans not in letters:
                problems.error(qiw, f"答案 {ans!r} 不在选项中")
            if ans is None and not q.get("answerNote"):
                problems.error(qiw, "无标准答案时必须写明 answerNote（如“原卷未附答案，待核实”）")
            if ans is not None:
                validate_answer_provenance(problems, qiw, q, letters, blocks, require_analysis=not modern)
            else:
                for field, label in (("why", "正确项理由"), ("quote", "证据原文"), ("reasons", "逐项辨析")):
                    if q.get(field):
                        problems.error(qiw, f"答案待核的题不能附带 {label}（{field}），以免把推测当成解析")

    if missing_translation:
        problems.warn(f"{w}.questions", f"{len(missing_translation)} 个选项缺少中文翻译（v1 数据允许，新数据应补全）")

    markers = []
    for p in paragraphs:
        for m in MARKER_RE.finditer(p.get("text", "")):
            markers.append(int(m.group(1)))

    if kind == "reading":
        if markers:
            problems.error(w, "阅读文章正文不应出现 [[n]] 空位标记")
    elif kind in ("cloze", "grammar"):
        qnums = sorted(q["number"] for q in qlist)
        if sorted(markers) != qnums:
            problems.error(w, f"正文空位标记 {sorted(markers)} 与题号 {qnums} 不一致")
        if kind == "grammar":
            validate_grammar_hints(problems, w, qlist, paragraphs)

    if kind in SHARED_OPTION_KINDS:
        key = "sevenChooseFive" if kind == "seven-choose-five" else "gaps"
        validate_gap_block(problems, f"{w}.{key}", article.get(key), kind, markers, evidence_blocks(article), modern)

    validate_quality_gate(article, problems, strict_quality)


def compile_figure(spec: dict, folder: Path, where: str, problems: Problems) -> dict | None:
    rel = as_text(spec.get("file"))
    path = (folder / rel).resolve()
    base = folder.resolve()
    try:
        path.relative_to(base)
    except ValueError:
        problems.error(where, "配图必须放在本篇 JSON 所在目录或其子目录内")
        return None
    if not path.exists():
        problems.error(where, f"配图文件不存在：{rel}")
        return None
    raw = path.read_bytes()
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    else:
        problems.error(where, "配图文件不是有效的 PNG 或 JPEG")
        return None
    return {
        "afterParagraph": spec["afterParagraph"],
        "alt": spec["alt"],
        "caption": spec.get("caption", ""),
        "data": "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii"),
    }


def compile_gaps(article: dict) -> None:
    """Normalise blanks for every gap kind into one runtime shape.

    seven-choose-five keeps its historical `sevenChooseFive` block; bank uses
    `gaps`; cloze and grammar derive blanks from their questions. Each blank
    carries the text to show in restored mode so the reader needs no per-kind
    branching beyond labels.
    """
    kind = article.get("kind", "reading")
    if kind in ("bank", "seven-choose-five"):
        key = "sevenChooseFive" if kind == "seven-choose-five" else "gaps"
        block = article.get(key) or {}
        options = [o for o in block.get("options") or [] if isinstance(o, dict)]
        by_id = {o.get("id"): o for o in options}
        for b in block.get("blanks") or []:
            opt = by_id.get(b.get("answer"))
            b["answerText"] = opt.get("text", "") if opt else ""
        block["answersAvailable"] = bool(block.get("blanks")) and all(b.get("answer") for b in block["blanks"])
        article[key] = block
        return
    if kind in ("cloze", "grammar"):
        questions = article.get("questions") or []
        blanks = []
        for q in questions:
            blank = {
                "number": q["number"],
                "answer": q.get("answer"),
                "why": q.get("why", ""),
                "quote": q.get("quote", ""),
            }
            if kind == "cloze":
                for o in q.get("options") or []:
                    if o.get("id") == q.get("answer"):
                        blank["answerText"] = o.get("text", "")
            else:
                blank["answerText"] = q.get("answer", "")
                blank["answerZh"] = q.get("answerZh", "")
                blank["hint"] = q.get("hint", "")
            blanks.append(blank)
        article["gaps"] = {
            "answersAvailable": bool(blanks) and all(b.get("answer") for b in blanks),
            "answerSource": next((q.get("answerSource", "") for q in questions if q.get("answerSource")), ""),
            "blanks": blanks,
            "options": [],
        }


def attach_evidence(article: dict) -> None:
    """Remember which paragraph prints each answer's evidence, for the 定位原文 button."""
    blocks = [(p["id"], as_text(p.get("text"))) for p in article.get("paragraphs") or []]

    def find(quote: str) -> str:
        key = evidence_key(quote)
        if not key:
            return ""
        for pid, text in blocks:
            if key in evidence_key(text):
                return pid
        return ""

    for q in article.get("questions") or []:
        if q.get("quote"):
            q["evidenceParagraph"] = find(q["quote"])
    block = article.get("sevenChooseFive") or article.get("gaps") or {}
    for b in block.get("blanks") or []:
        if b.get("quote"):
            b["evidenceParagraph"] = find(b["quote"])


def compile_article(article: dict, problems: Problems, folder: Path | None = None,
                    strict_quality: bool = False) -> dict | None:
    before = len(problems.errors)
    validate_article(article, problems, strict_quality)
    if len(problems.errors) > before:
        return None
    aid = article["id"]
    w = aid
    compile_gaps(article)
    attach_evidence(article)
    if folder is not None and article.get("figures"):
        figures = []
        for fi, fig in enumerate(article.get("figures") or []):
            compiled = compile_figure(fig, folder, f"{w}.figures[{fi}]", problems)
            if compiled:
                figures.append(compiled)
        article["figures"] = figures
        if len(problems.errors) > before:
            return None
    paragraphs = article["paragraphs"]
    sentences_src = article["sentences"]
    vocab = article["vocab"]
    phrases_src = article["phrases"]
    forms = form_map(vocab, problems, w)

    # --- locate sentences in paragraphs ---
    sentence_objs = []
    by_para = {p["id"]: [] for p in paragraphs}
    order = {p["id"]: i for i, p in enumerate(paragraphs)}
    last_order = -1
    for s in sentences_src:
        po = order[s["paragraphId"]]
        if po < last_order:
            problems.error(w, f"句子 {s['id']} 的段落顺序倒置")
        last_order = po
        by_para[s["paragraphId"]].append(s)

    for p in paragraphs:
        text = p["text"]
        cursor = 0
        for s in by_para[p["id"]]:
            idx = text.find(s["text"], cursor)
            if idx < 0:
                problems.error(w, f"句子 {s['id']} 未能在段落 {p['id']} 中按顺序定位：{s['text'][:40]!r}")
                continue
            start, end = idx, idx + len(s["text"])
            gap = text[cursor:start]
            if not re.fullmatch(r"(\s|\[\[\d+\]\])*", gap):
                problems.error(w, f"段落 {p['id']} 中句子 {s['id']} 之前有未归属文本：{gap!r}")
            obj = dict(s)
            obj["start"] = start
            obj["end"] = end
            obj["no"] = len(sentence_objs) + 1
            sentence_objs.append(obj)
            cursor = end
        if text[cursor:].strip():
            problems.error(w, f"段落 {p['id']} 末尾有未归属文本：{text[cursor:]!r}")
        joined = "".join(s["text"] for s in by_para[p["id"]])
        if norm_ws(MARKER_RE.sub("", joined)) != norm_ws(MARKER_RE.sub("", text)):
            problems.error(w, f"段落 {p['id']} 的句子拼接与原文不一致（标点、空格或顺序有误）")

    sentence_by_id = {s["id"]: s for s in sentence_objs}

    # --- tokens ---
    tokens = []
    token_by_span = {}
    toks_by_para = {}
    for p in paragraphs:
        toks = tokenize(p["text"])
        toks_by_para[p["id"]] = toks
        for t in toks:
            low = t["text"].lower()
            vid, form_label = resolve_vocab_token(low, vocab, forms)
            if vid is None:
                problems.error(w, f"单词 {t['text']!r}（段落 {p['id']}，位置 {t['start']}）没有词条或屈折形式映射")
                continue
            sent = None
            for s in sentence_objs:
                if s["paragraphId"] == p["id"] and s["start"] <= t["start"] < s["end"]:
                    sent = s
                    break
            if not sent:
                problems.error(w, f"单词 {t['text']!r} 不在任何句子范围内")
                continue
            idx = len(tokens)
            tokens.append({
                "i": idx,
                "text": t["text"],
                "lower": low,
                "vocab": vid,
                "sense": "",
                "sentenceId": sent["id"],
                "paragraphId": p["id"],
                "start": t["start"],
                "end": t["end"],
                "nth": 0,
                "formLabel": form_label,
            })
            token_by_span[(p["id"], t["start"], t["end"])] = idx

    # nth occurrence per sentence/surface
    per_sentence_counts = {}
    for t in tokens:
        key = (t["sentenceId"], t["lower"])
        per_sentence_counts[key] = per_sentence_counts.get(key, 0) + 1
        t["nth"] = per_sentence_counts[key]

    # --- contextual sense + overrides ---
    all_senses = {}
    for vid, v in vocab.items():
        for sid, (pos, sense) in index_senses(v).items():
            all_senses[sid] = vid
    used_overrides = set()
    for oi, ov in enumerate(article.get("senseOverrides", []) or []):
        ow = f"{w}.senseOverrides[{oi}]"
        require(problems, ow, ov, ["sentenceId", "surface", "nth", "sense"])
        sid = ov.get("sentenceId")
        if sid not in sentence_by_id:
            problems.error(ow, f"未知 sentenceId：{sid}")
            continue
        surface = as_text(ov.get("surface")).lower()
        nth = ov.get("nth")
        if not isinstance(nth, int) or nth < 1:
            problems.error(ow, "nth 必须是从 1 开始的整数")
            continue
        target = None
        for t in tokens:
            if t["sentenceId"] == sid and t["lower"] == surface and t["nth"] == nth:
                target = t
                break
        if not target:
            problems.error(ow, f"找不到 {sid} 中第 {nth} 个 {surface!r}")
            continue
        if ov.get("sense") not in all_senses:
            problems.error(ow, f"未知义项 id：{ov.get('sense')}")
            continue
        if all_senses[ov["sense"]] != target["vocab"]:
            problems.error(ow, f"义项 {ov.get('sense')} 不属于词条 {target['vocab']}")
            continue
        target["sense"] = ov["sense"]
        used_overrides.add((sid, surface, nth))
    for t in tokens:
        if not t["sense"]:
            t["sense"] = default_sense(vocab[t["vocab"]]) or ""
        if not t["sense"]:
            problems.error(w, f"词条 {t['vocab']} 没有可用义项")

    # --- sentence components ---
    for s in sentence_objs:
        comps = []
        prev_end = 0
        for ci, comp in enumerate(s.get("components", []) or []):
            cw = f"{w}.{s['id']}.components[{ci}]"
            parts, err = resolve_component_parts(s["text"], comp)
            if err and prev_end:
                # Ambiguous or impossible as written: nudge the search to start
                # after the previous component, which resolves repeated function
                # words such as the second "you" or "him".
                alt, alt_err = resolve_component_parts(s["text"], comp, min_start=prev_end)
                if not alt_err:
                    parts, err = alt, ""
            if err:
                # Lenient build path: still render the component, resolving
                # each part in order with whole-word preference.
                parts = []
                cursor = prev_end
                for pi, part in enumerate(comp.get("parts", []) or []):
                    st, en = resolve_quoted(s["text"], part, f"{cw}.parts[{pi}]", problems,
                                            cursor, boundary=True)
                    if st >= 0:
                        parts.append({"start": st, "end": en, "text": part})
                        cursor = en
            if parts:
                prev_end = max(p["end"] for p in parts)
                c = dict(comp)
                c["parts"] = parts
                c["frag"] = " … ".join(p["text"] for p in parts)
                c["type"] = comp.get("type", "other")
                comps.append(c)
        s["components"] = comps
        s["phrases"] = []

    # --- phrases / occurrences ---
    occurrences = {}
    for pid, ph in phrases_src.items():
        new_occs = []
        for oi, occ in enumerate(ph.get("occurrences", []) or []):
            ow = f"{w}.phrases.{pid}.occurrences[{oi}]"
            s = sentence_by_id.get(occ.get("sentenceId"))
            if not s:
                continue
            cursor = 0
            parts = []
            for pi, part in enumerate(occ.get("parts", []) or []):
                st, en = resolve_quoted(s["text"], part, f"{ow}.parts[{pi}]", problems, cursor)
                if st >= 0:
                    parts.append({"start": st, "end": en, "text": part})
                    cursor = en
            if not parts:
                problems.error(ow, "没有解析出任何部分")
                continue
            parts.sort(key=lambda x: x["start"])
            occid = f"{pid}~{oi + 1}"
            start = parts[0]["start"]
            end = max(p["end"] for p in parts)
            tks = []
            for t in tokens:
                if t["sentenceId"] != s["id"]:
                    continue
                rel_start = t["start"] - s["start"]
                rel_end = t["end"] - s["start"]
                for part in parts:
                    if rel_start >= part["start"] and rel_end <= part["end"]:
                        tks.append(t["i"])
                        break
            if not tks:
                problems.error(ow, "短语未覆盖任何可点击单词")
            stoks = [t for t in tokens if t["sentenceId"] == s["id"]]
            for part in parts:
                for t in stoks:
                    rel_start = t["start"] - s["start"]
                    rel_end = t["end"] - s["start"]
                    if rel_start < part["start"] < rel_end or rel_start < part["end"] < rel_end:
                        problems.error(ow, f"短语部分 {part['text']!r} 的边界落在单词 {t['text']!r} 内部，无法可靠点击")
            enriched = {
                "occId": occid,
                "phraseId": pid,
                "display": ph["display"],
                "kind": ph["kind"],
                "priority": PHRASE_PRIORITY.get(ph["kind"], 99),
                "sentenceId": s["id"],
                "paragraphId": s["paragraphId"],
                "parts": parts,
                "start": start,
                "end": end,
                "tokenIndices": sorted(set(tks)),
            }
            occurrences[occid] = enriched
            new_occs.append(enriched)
        ph["occurrences"] = new_occs

    # --- segments ---
    hint_spans = []
    if article.get("kind") == "grammar":
        for q in article.get("questions") or []:
            number = q.get("number")
            hint = as_text(q.get("hint")).strip()
            if not hint or not isinstance(number, int):
                continue
            for p in paragraphs:
                m = re.search(r"\[\[%d\]\]\s*([(（]\s*%s\s*[)）])" % (number, re.escape(hint)), p["text"])
                if m:
                    hint_spans.append((p["id"], m.start(1), m.end(1)))
                    break
    segments = []
    for p in paragraphs:
        text = p["text"]
        psentences = [s for s in sentence_objs if s["paragraphId"] == p["id"]]
        if not psentences:
            continue
        bounds = {0, len(text)}
        for s in psentences:
            bounds.add(s["start"])
            bounds.add(s["end"])
        ptoks = toks_by_para.get(p["id"], [])
        for t in ptoks:
            bounds.add(t["start"])
            bounds.add(t["end"])
        pocc = [o for o in occurrences.values() if o["paragraphId"] == p["id"]]
        for o in pocc:
            osent = sentence_by_id[o["sentenceId"]]
            for part in o["parts"]:
                bounds.add(osent["start"] + part["start"])
                bounds.add(osent["start"] + part["end"])
        phint = [h for h in hint_spans if h[0] == p["id"]]
        for h in phint:
            bounds.add(h[1])
            bounds.add(h[2])
        points = sorted(b for b in bounds if 0 <= b <= len(text))
        raw_segments = []
        for a, b in zip(points, points[1:]):
            if a == b:
                continue
            sent = psentences[0]
            for s in psentences:
                if s["start"] <= a:
                    sent = s
            word = None
            for ti, t in enumerate(ptoks):
                if t["start"] <= a and b <= t["end"]:
                    word = token_by_span.get((p["id"], t["start"], t["end"]))
                    break
            hits = []
            for o in pocc:
                osent = sentence_by_id[o["sentenceId"]]
                for part in o["parts"]:
                    pa = osent["start"] + part["start"]
                    pb = osent["start"] + part["end"]
                    if pa <= a and b <= pb:
                        hits.append(o)
                        break
            hits.sort(key=lambda o: ((o["end"] - o["start"]), o["priority"]))
            ph_ids = [o["occId"] for o in hits]
            pc = ""
            if hits:
                kind = phrases_src[hits[0]["phraseId"]]["kind"]
                pc = {
                    "idiom": "phrasal",
                    "phrasal-verb": "phrasal",
                    "collocation": "collocation",
                    "pattern": "pattern",
                    "rhetoric": "rhetoric",
                    "discourse": "discourse",
                }.get(kind, "")
                # expose the primary phrase first; the click handler re-prioritises
            seg_obj = {
                "p": p["id"],
                "s": sent["id"],
                "a": a,
                "b": b,
                "w": word,
                "ph": ph_ids,
                "pc": pc,
            }
            if any(h[1] <= a and b <= h[2] for h in phint):
                seg_obj["hint"] = True
            raw_segments.append(seg_obj)
        # merge adjacent identical attribute segments (excluding word spans)
        merged = []
        for seg in raw_segments:
            if merged:
                prev = merged[-1]
                same = (
                    prev["p"] == seg["p"] and prev["s"] == seg["s"] and
                    prev["w"] == seg["w"] and prev["w"] is None and
                    prev["ph"] == seg["ph"] and prev["pc"] == seg["pc"] and
                    bool(prev.get("hint")) == bool(seg.get("hint")) and
                    prev["b"] == seg["a"]
                )
                if same:
                    prev["b"] = seg["b"]
                    continue
            merged.append(seg)
        segments.extend(merged)
        covered = "".join(text[s["a"]:s["b"]] for s in merged)
        if covered != text:
            problems.error(w, f"段落 {p['id']} 的分段未完整覆盖原文")

    # --- runtime integrity checks ---
    seen_words = [seg["w"] for seg in segments if seg["w"] is not None]
    if len(seen_words) != len(tokens) or sorted(seen_words) != list(range(len(tokens))):
        problems.error(w, "分段中的单词覆盖不完整（每个单词必须且只能出现在一个分段中）")
    for seg in segments:
        if seg["a"] >= seg["b"]:
            problems.error(w, f"存在空分段：{seg}")
    for occid, o in occurrences.items():
        p = phrases_src.get(o["phraseId"])
        if p and not any(x["occId"] == occid for x in p.get("occurrences", [])):
            problems.error(w, f"短语实例未回挂到词条：{occid}")

    # --- item tokens: stems and options are clickable exactly like body words ---
    item_tokens = []
    strict = article.get("schemaVersion", 1) >= 2
    modern = is_modern(article)
    missing_option_words = []

    def add_inline_tokens(text, where, scope, question_number=None, option_id=None, require_vocab=True):
        toks = []
        for t in tokenize(as_text(text)):
            low = t["text"].lower()
            vid, form_label = resolve_vocab_token(low, vocab, forms)
            if vid is None:
                if require_vocab and strict:
                    label = "选项单词" if scope == "option" else "题干单词"
                    problems.error(where, f"{label} {t['text']!r} 没有词条或屈折形式映射，无法点击")
                elif not require_vocab:
                    pass
                else:
                    missing_option_words.append(t["text"])
                continue
            sense = default_sense(vocab[vid]) or ""
            if not sense:
                problems.error(where, f"词条 {vid} 没有可用义项")
            idx = len(tokens) + len(item_tokens)
            entry = {
                "i": idx,
                "text": t["text"],
                "lower": low,
                "vocab": vid,
                "sense": sense,
                "sentenceId": None,
                "paragraphId": None,
                "start": t["start"],
                "end": t["end"],
                "nth": 0,
                "formLabel": form_label,
                "scope": scope,
            }
            if option_id:
                entry["optionId"] = option_id
            if question_number is not None:
                entry["questionNumber"] = question_number
            item_tokens.append(entry)
            toks.append({"start": t["start"], "end": t["end"], "w": idx})
        return toks

    def add_inline_phrases(text, toks, phrases, scope, number, option_id, where):
        for pi, ph in enumerate(phrases or []):
            pw = f"{where}.phrases[{pi}]"
            parts = []
            cursor = 0
            for part in ph.get("parts") or []:
                idx = text.find(part, cursor)
                if idx < 0:
                    continue
                parts.append({"start": idx, "end": idx + len(part), "text": part})
                cursor = idx + len(part)
            if not parts:
                problems.error(pw, "短语未能在该句文本中定位")
                continue
            prefix = "opt" if scope == "option" else "stem"
            occid = f"{prefix}-{number}-{option_id or 'q'}-{pi + 1}"
            tok_idx = [t["w"] for t in toks
                       if any(p["start"] <= t["start"] and t["end"] <= p["end"] for p in parts)]
            occ = {
                "occId": occid,
                "phraseId": occid,
                "display": ph.get("display", ""),
                "kind": ph.get("kind", "collocation"),
                "priority": PHRASE_PRIORITY.get(ph.get("kind", "collocation"), 99),
                "sentenceId": None,
                "paragraphId": None,
                "scope": scope,
                "questionNumber": number,
                "parts": parts,
                "start": parts[0]["start"],
                "end": max(p["end"] for p in parts),
                "tokenIndices": sorted(set(tok_idx)),
            }
            if option_id:
                occ["optionId"] = option_id
            occurrences[occid] = occ
            phrases_src[occid] = {
                "display": ph.get("display", ""),
                "kind": occ["kind"],
                "meaning": ph.get("meaning", ""),
                "contextMeaning": ph.get("meaning", ""),
                "structure": ph.get("structure", ""),
                "usage": ph.get("usage", ""),
                "examples": ph.get("examples", []),
                "extensions": ph.get("extensions", []),
                "occurrences": [occ],
            }

    for q in article.get("questions") or []:
        for oi, opt in enumerate(q.get("options") or []):
            where = f"{w}.questions[{q['number']}].options[{oi}]"
            opt["tokens"] = add_inline_tokens(opt.get("text"), where, "option",
                                              q["number"], opt.get("id"))
            add_inline_phrases(as_text(opt.get("text")), opt["tokens"], opt.get("phrases"),
                               "option", q["number"], opt.get("id"), where)
        # Stems read like a sentence of the passage: clickable words, phrases and
        # a whole-sentence translation. Only English reading stems carry tokens.
        if modern and article.get("kind", "reading") == "reading" and as_text(q.get("stem")).strip():
            sw = f"{w}.questions[{q['number']}].stem"
            q["stemTokens"] = add_inline_tokens(q.get("stem"), sw, "stem", q["number"])
            add_inline_phrases(as_text(q.get("stem")), q["stemTokens"], q.get("stemPhrases"),
                               "stem", q["number"], None, sw)

    scf = article.get("sevenChooseFive")
    if scf:
        for opt in scf.get("options", []) or []:
            where = f"{w}.sevenChooseFive.options.{opt.get('id')}"
            opt["tokens"] = add_inline_tokens(opt.get("text"), where, "option")
            add_inline_phrases(as_text(opt.get("text")), opt["tokens"], opt.get("phrases"),
                               "option", None, opt.get("id"), where)
        for b in scf.get("blanks", []) or []:
            if b.get("answer") and b["answer"] not in [o.get("id") for o in scf.get("options", [])]:
                problems.error(f"{w}.sevenChooseFive", f"blank {b.get('number')} 的答案 {b.get('answer')} 不存在")

    gaps = article.get("gaps")
    if gaps and article.get("kind") == "bank":
        for opt in gaps.get("options", []) or []:
            where = f"{w}.gaps.options.{opt.get('id')}"
            opt["tokens"] = add_inline_tokens(opt.get("text"), where, "option")
            add_inline_phrases(as_text(opt.get("text")), opt["tokens"], opt.get("phrases"),
                               "option", None, opt.get("id"), where)

    if missing_option_words:
        problems.warn(w, f"{len(missing_option_words)} 个选项单词不在词表中，无法点击（v1 数据允许，新数据应补全）")

    # --- restored answer words -------------------------------------------
    # In restored mode the answer is written back into the passage. Those words
    # must stay clickable, so they get their own token list and every blank
    # records the token indices belonging to its answer text.
    blank_tokens: list[dict] = []
    blank_block = article.get("gaps") or article.get("sevenChooseFive") or {}
    for b in (blank_block.get("blanks") or []):
        if not isinstance(b, dict):
            continue
        answer_text = as_text(b.get("answerText"))
        if not answer_text:
            continue
        indices = []
        for t in tokenize(answer_text):
            low = t["text"].lower()
            vid, form_label = resolve_vocab_token(low, vocab, forms)
            if vid is None:
                continue
            indices.append(len(blank_tokens))
            blank_tokens.append({
                "i": len(blank_tokens),
                "text": t["text"],
                "lower": low,
                "vocab": vid,
                "sense": default_sense(vocab[vid]) or "",
                "sentenceId": None,
                "paragraphId": None,
                "start": t["start"],
                "end": t["end"],
                "nth": 1,
                "formLabel": form_label,
                "scope": "blank",
                "questionNumber": b.get("number"),
            })
        if indices:
            b["answerTokenIndices"] = indices
    if blank_tokens:
        article["blankTokens"] = blank_tokens

    # --- runtime article ---
    out = dict(article)
    out["paragraphs"] = paragraphs
    out["sentences"] = sentence_objs
    out["tokens"] = tokens
    out["optionTokens"] = item_tokens
    out["occurrences"] = occurrences
    out["segments"] = segments
    out["wordCount"] = len(tokens)
    out["sentenceCount"] = len(sentence_objs)
    out["kind"] = article.get("kind", "reading")
    out.pop("senseOverrides", None)
    return out


def load_source(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def compile_files(paths: list[str | Path], problems: Problems | None = None,
                  strict_quality: bool = False) -> tuple[list[dict], Problems]:
    probs = problems or Problems()
    compiled = []
    for path in paths:
        try:
            data = load_source(path)
        except Exception as exc:
            probs.error(str(path), f"无法读取 JSON：{exc}")
            continue
        if not isinstance(data, dict):
            probs.error(str(path), "顶层必须是对象")
            continue
        articles = data.get("articles") if isinstance(data.get("articles"), list) else None
        items = articles if articles is not None else [data]
        for item in items:
            art = compile_article(item, probs, Path(path).expanduser().parent, strict_quality)
            if art:
                compiled.append(art)
    ids = [a["id"] for a in compiled]
    if len(ids) != len(set(ids)):
        probs.error("collection", "文章 id 重复")
    return compiled, probs


def print_problems(problems: Problems) -> None:
    for msg in problems.warnings:
        print(f"WARN  {msg}", file=sys.stderr)
    for msg in problems.errors:
        print(f"ERROR {msg}", file=sys.stderr)
