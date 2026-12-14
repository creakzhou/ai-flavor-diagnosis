#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 味诊断：可解释的文本统计读数。

测量 L1 词汇、L2 句长/节奏、L3 话语模板与段落结构，输出 Markdown 或 JSON。
这不是 AI 检测器：不输出“AI 概率”，不判断作者身份，也不能证明文本由谁写成。

用法：
  python3 diagnose.py draft.md
  python3 diagnose.py draft.md --json --out before.json
  python3 diagnose.py revised.md --baseline before.json
  python3 diagnose.py - --lang zh
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

VERSION = "1.0.0"

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")
SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?…])\s*|\n+")
PUNCT_RE = re.compile(
    r"[\s，。！？!?；;：:、,.\(\)（）\[\]【】“”\"'‘’《》〈〉<>—–\-…·/\\|+*=#@%&~`]"
)

TEMPLATES_ZH = [
    "首先", "其次", "再次", "最后", "总的来说", "综上所述", "总而言之",
    "值得注意的是", "值得一提的是", "不难发现", "由此可见", "换言之",
    "一方面", "另一方面", "不仅", "而且", "在当今", "随着", "背景下",
    "从某种意义上说", "在一定程度上", "具有重要的", "发挥着", "提供了有力的",
    "为……提供", "为...提供", "在一定程度上", "从长远来看", "可以说",
]

TEMPLATES_EN = [
    "moreover", "furthermore", "in conclusion", "to sum up", "it is important to note",
    "it is worth noting", "not only", "on the one hand", "on the other hand",
    "in today's", "in the ever-evolving", "delve into", "navigate the", "a testament to",
    "plays a crucial role", "plays a pivotal role", "underscores the importance",
    "in the realm of", "at the forefront of", "seamlessly integrate", "robust framework",
    "multifaceted", "intricate", "tapestry", "landscape of", "leverage",
]

BUZZ_EN = [
    "leverage", "robust", "seamless", "pivotal", "crucial", "transformative",
    "holistic", "synergy", "ecosystem", "framework", "landscape", "realm",
    "testament", "underscore", "foster", "navigate", "multifaceted", "intricate",
    "cutting-edge", "game-changer", "paradigm", "empower", "unlock",
]

MODIFIERS_EN = [
    "very", "extremely", "significantly", "highly", "increasingly", "effectively",
    "comprehensively", "deeply", "truly", "remarkably", "substantially",
]

BUZZ_ZH = [
    "赋能", "闭环", "抓手", "生态", "范式", "维度", "层面", "机制", "体系", "格局",
    "态势", "举措", "成效", "价值", "意义", "路径", "矩阵", "组合拳", "底层逻辑",
    "顶层设计", "系统性", "全方位", "多维度", "深层次", "高质量发展", "数字化转型",
]

MODIFIERS_ZH = [
    "非常", "十分", "极其", "显著", "有效地", "进一步", "不断", "持续", "深入",
    "全面", "系统性", "全方位", "高度", "充分", "切实", "有力", "极大地",
]

GENRE_NOTES = {
    "general": "通用散文/评论；阈值按一般说明文校准。",
    "academic": "学术写作允许综述性连接词与长句；模板密度阈值放宽，重点看具体性与句长尾部。",
    "news": "新闻/商务写作短句多是正常文体特征；不要为了 burstiness 硬造长句。",
    "social": "社媒/博客允许碎片句与强立场；重点看模板、抽象词与重复。",
    "technical": "技术文档以清晰为先；句长变化不是硬指标，重点看词汇具体性与重复。",
}

GENRE_TEMPLATE_REF = {
    "general": 5.0,
    "academic": 8.0,
    "news": 4.0,
    "social": 3.0,
    "technical": 6.0,
}


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def norm(x: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.0
    return clamp((x - lo) / (hi - lo))


def strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s+.*$", "", text, flags=re.M)
    text = re.sub(r"^\s*>\s?", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.M)
    text = re.sub(r"[*_~]{1,3}", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    return text


def detect_lang(text: str) -> str:
    cjk = len(CJK_RE.findall(text))
    latin = len(LATIN_WORD_RE.findall(text))
    if cjk + latin == 0:
        return "zh"
    return "zh" if cjk / max(1, cjk + latin) >= 0.2 else "en"


ABBREVIATIONS = ["Mr.", "Mrs.", "Ms.", "Dr.", "Prof.", "e.g.", "i.e.", "et al.", "vs.", "Fig.", "No.", "U.S.", "U.K."]


def split_sentences(text: str, lang: str = "zh") -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if lang == "en":
        for abbr in ABBREVIATIONS:
            text = text.replace(abbr, abbr.replace(".", "\u2024"))

    chunks = SENT_SPLIT_RE.split(text)
    out: list[str] = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        if not CJK_RE.search(chunk) and re.search(r"[.!?]\s", chunk):
            out.extend(x.strip() for x in re.split(r"(?<=[.!?])\s+", chunk) if x.strip())
        else:
            out.append(chunk)
    cleaned = []
    for s in out:
        s = re.sub(r"\s+", " ", s).strip()
        if not s:
            continue
        # 丢弃纯标点/纯括号碎片（如句号后残留的“）”）
        if not CJK_RE.search(s) and not LATIN_WORD_RE.search(s):
            continue
        cleaned.append(s)
    if lang == "en":
        cleaned = [s.replace("\u2024", ".") for s in cleaned]
    return cleaned


def content_len(s: str) -> int:
    return len(PUNCT_RE.sub("", s))


def _mtld_pass(seq: list[str], threshold: float) -> float:
    factors = 0.0
    types: set[str] = set()
    count = 0
    for token in seq:
        count += 1
        types.add(token)
        if len(types) / count <= threshold:
            factors += 1.0
            types = set()
            count = 0
    if count:
        factors += (1.0 - len(types) / count) / (1.0 - threshold)
    if factors <= 0:
        return float(len(seq))
    return len(seq) / factors


def mtld(tokens: list[str], threshold: float = 0.72) -> float | None:
    if len(tokens) < 50:
        return None
    return (_mtld_pass(tokens, threshold) + _mtld_pass(tokens[::-1], threshold)) / 2.0


def tokenize(text: str, lang: str) -> tuple[list[str], str]:
    if lang == "zh":
        words: list[str] = []
        try:
            import jieba  # type: ignore

            jieba.setLogLevel(60)
            words = [
                w.strip()
                for w in jieba.cut(text)
                if w.strip() and (CJK_RE.search(w) or LATIN_WORD_RE.search(w))
            ]
            if words:
                return words, "jieba-word"
        except Exception:
            pass
        chars = CJK_RE.findall(text) + [w.lower() for w in LATIN_WORD_RE.findall(text)]
        return chars, "char"
    return [w.lower() for w in LATIN_WORD_RE.findall(text)], "word"


def find_hits(text: str, phrases: list[str]) -> tuple[int, list[str]]:
    hits = 0
    found: list[str] = []
    lower = text.lower()
    for phrase in phrases:
        p = phrase.lower()
        c = lower.count(p)
        if c:
            hits += c
            found.append(phrase)
    return hits, found


def opening_key(s: str) -> str:
    s = re.sub(r'^[\s"“”\'‘’（(【\[]+', "", s)
    s = re.sub(r"\s+", "", s)
    return s[:2]


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = (len(values) - 1) * p
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    if lo == hi:
        return values[lo]
    return values[lo] * (hi - k) + values[hi] * (k - lo)


def compact(s: str, limit: int = 90) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def compute(text: str, lang: str, genre: str) -> dict[str, Any]:
    plain = strip_markdown(text)
    lang = detect_lang(plain) if lang == "auto" else lang
    sents = split_sentences(plain, lang)
    chars = len(PUNCT_RE.sub("", plain))
    cjk_chars = len(CJK_RE.findall(plain))
    latin_words = LATIN_WORD_RE.findall(plain)

    if lang == "en":
        lens = [len(LATIN_WORD_RE.findall(s)) for s in sents]
        short_cut, long_cut = 6, 32
    else:
        lens = [content_len(s) for s in sents]
        short_cut, long_cut = 10, 40
    lens = [x for x in lens if x > 0]
    mean_len = statistics.mean(lens) if lens else 0.0
    sd_len = statistics.pstdev(lens) if len(lens) > 1 else 0.0
    cv = sd_len / mean_len if mean_len else 0.0
    bn = (cv - 1.0) / (cv + 1.0) if cv else -1.0
    short_ratio = sum(1 for x in lens if x < short_cut) / len(lens) if lens else 0.0
    long_ratio = sum(1 for x in lens if x > long_cut) / len(lens) if lens else 0.0

    paras = [p.strip() for p in re.split(r"\n\s*\n", plain) if content_len(p.strip()) >= 20]
    para_lens = [content_len(p) for p in paras]
    para_cv = (statistics.pstdev(para_lens) / statistics.mean(para_lens)) if len(para_lens) > 1 and statistics.mean(para_lens) else 0.0

    tokens, token_mode = tokenize(plain, lang)
    counts = Counter(tokens)
    n_tokens = len(tokens)
    ttr = len(counts) / n_tokens if n_tokens else 0.0
    hapax = sum(1 for c in counts.values() if c == 1) / n_tokens if n_tokens else 0.0
    top10 = sum(c for _, c in counts.most_common(10)) / n_tokens if n_tokens else 0.0
    mtld_value = mtld(tokens)

    templates = TEMPLATES_ZH if lang == "zh" else TEMPLATES_EN
    tpl_hits, tpl_found = find_hits(plain, templates)
    tpl_per_1k = tpl_hits / max(1, chars) * 1000
    tpl_sents = [i for i, s in enumerate(sents) if any(p.lower() in s.lower() for p in templates)]

    openings = [opening_key(s) for s in sents if opening_key(s)]
    opening_unique = len(set(openings)) / len(openings) if openings else 1.0
    opening_counts = Counter(openings)
    repeated_openings = [
        {"opening": o, "count": c} for o, c in opening_counts.most_common(5) if c > 1
    ]

    buzz = BUZZ_ZH if lang == "zh" else BUZZ_EN
    buzz_hits, buzz_found = find_hits(plain, buzz)
    buzz_per_1k = buzz_hits / max(1, chars) * 1000
    mods = MODIFIERS_ZH if lang == "zh" else MODIFIERS_EN
    mod_hits, mod_found = find_hits(plain, mods)
    mod_per_1k = mod_hits / max(1, chars) * 1000

    if lang == "zh":
        units = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]|[A-Za-z][A-Za-z'\-]*", plain.lower())
        ngram_size = 4
    else:
        units = [w.lower() for w in LATIN_WORD_RE.findall(plain)]
        ngram_size = 4
    grams = ["".join(units[i:i + ngram_size]) for i in range(max(0, len(units) - ngram_size + 1))]
    gram_counts = Counter(grams)
    repeated = sum(c - 1 for c in gram_counts.values() if c > 1)
    repeated_ratio = repeated / len(grams) if grams else 0.0
    top_grams = [{"gram": g, "count": c} for g, c in gram_counts.most_common(6) if c > 1]

    punct = {
        "comma": len(re.findall(r"[，,]", plain)),
        "period": len(re.findall(r"[。.]", plain)),
        "semicolon": len(re.findall(r"[；;]", plain)),
        "colon": len(re.findall(r"[：:]", plain)),
        "dash": len(re.findall(r"[—–]", plain)),
        "quote": len(re.findall(r'[“”"]', plain)),
        "paren": len(re.findall(r"[（）()]", plain)),
        "bang": len(re.findall(r"[！!]", plain)),
    }
    punct["comma_per_sentence"] = punct["comma"] / max(1, len(sents))
    punct["dash_per_1k"] = punct["dash"] / max(1, chars) * 1000
    punct["colon_per_1k"] = punct["colon"] / max(1, chars) * 1000

    # 连续型分层读数：越高表示该层越“窄”。仅用于前后对比与分诊，不是概率。
    tail = 1.0 - norm(hapax, 0.25, 0.70) if lang == "zh" else 1.0 - norm(hapax, 0.30, 0.70)
    abstract = norm(buzz_per_1k, 3.0, 18.0)
    modifier = norm(mod_per_1k, 3.0, 18.0)
    l1 = 100.0 * (0.55 * tail + 0.30 * abstract + 0.15 * modifier)

    uniform = 1.0 - norm(cv, 0.28, 0.62)
    short_s = 1.0 - norm(short_ratio, 0.04, 0.20)
    long_s = 1.0 - norm(long_ratio, 0.01, 0.12)
    open_s = 1.0 - norm(opening_unique, 0.50, 0.88)
    l2 = 100.0 * (0.45 * uniform + 0.25 * short_s + 0.15 * long_s + 0.15 * open_s)

    tpl_ref = GENRE_TEMPLATE_REF.get(genre, 5.0)
    tpl_s = norm(tpl_per_1k, tpl_ref, tpl_ref * 2.8)
    para_s = 1.0 - norm(para_cv, 0.18, 0.60) if len(para_lens) > 1 else 0.5
    rep_s = norm(repeated_ratio, 0.01, 0.09)
    l3 = 100.0 * (0.55 * tpl_s + 0.25 * para_s + 0.20 * rep_s)

    narrowness = 0.25 * l1 + 0.42 * l2 + 0.33 * l3

    flags: list[dict[str, Any]] = []

    def add(layer: str, signal: str, level: str, reading: str, reference: str, why: str) -> None:
        flags.append(
            {"layer": layer, "signal": signal, "level": level, "reading": reading,
             "reference": reference, "why": why}
        )

    if len(lens) >= 4:
        if cv < 0.30:
            add("L2", "句长过匀", "强", f"CV {cv:.2f} / B_n {bn:+.2f}", "CV ≥ 0.40 更常见于自然散文",
                "句长缺少短-长尾部，读起来像匀速铺开。")
        elif cv < 0.40:
            add("L2", "句长偏匀", "中", f"CV {cv:.2f} / B_n {bn:+.2f}", "CV ≥ 0.40",
                "句长分布偏集中，可增加尺度自由的短句与长句。")
        if short_ratio < 0.06:
            add("L2", "短句稀缺", "强", f"短句占比 {short_ratio * 100:.0f}%", "≥ 12%",
                f"几乎没有 {short_cut} {'词' if lang == 'en' else '字'}以内的句子，节奏缺少落点。")
        elif short_ratio < 0.12:
            add("L2", "短句偏少", "中", f"短句占比 {short_ratio * 100:.0f}%", "≥ 12%",
                "短句不足，长句之间缺少呼吸。")
        if long_ratio < 0.03:
            add("L2", "长句稀缺", "中", f"长句占比 {long_ratio * 100:.0f}%", "≥ 5%",
                "缺少展开性的长句，复杂关系被切成均匀短段。")
        if opening_unique < 0.40:
            add("L2", "句首重复", "强", f"句首唯一率 {opening_unique * 100:.0f}%", "≥ 55%",
                "多句共享同一开头，形成模板感。")
        elif opening_unique < 0.55:
            add("L2", "句首偏重复", "中", f"句首唯一率 {opening_unique * 100:.0f}%", "≥ 55%",
                "句首多样性不足，读起来像同一句式复制。")

    if len(para_lens) >= 4 and para_cv < 0.16:
        add("L3", "段落等长", "中", f"段长 CV {para_cv:.2f}", "≥ 0.25",
            "每段体量接近，像按模板分配篇幅。")

    if n_tokens >= 120:
        hx = 0.30 if lang == "zh" else 0.35
        hm = 0.42 if lang == "zh" else 0.45
        if hapax < hx:
            add("L1", "词汇尾部过短", "强", f"hapax {hapax * 100:.0f}%", f"≥ {hm * 100:.0f}%",
                "一次性词太少，词汇集中在中高频，缺少具体、意外的词。")
        elif hapax < hm:
            add("L1", "词汇尾部偏短", "中", f"hapax {hapax * 100:.0f}%", f"≥ {hm * 100:.0f}%",
                "词汇多样性偏低，可恢复一些具体名词与低频词。")

    if buzz_per_1k > 16:
        add("L1", "抽象/套话密度高", "强", f"{buzz_per_1k:.1f}/千字", "≤ 8/千字",
            "抽象名词与流行套话密集，信息密度被稀释。")
    elif buzz_per_1k > 8:
        add("L1", "抽象/套话偏多", "中", f"{buzz_per_1k:.1f}/千字", "≤ 8/千字",
            "抽象词偏多，具体动作与对象偏少。")

    if tpl_per_1k > tpl_ref * 1.8:
        add("L3", "话语模板密集", "强", f"{tpl_per_1k:.1f}/千字", f"≤ {tpl_ref:.0f}/千字（{genre}）",
            "首先/其次/综上所述一类路标词密集，逻辑靠连接词而不是内容推进。")
    elif tpl_per_1k > tpl_ref:
        add("L3", "话语模板偏多", "中", f"{tpl_per_1k:.1f}/千字", f"≤ {tpl_ref:.0f}/千字（{genre}）",
            "路标词偏多，可让内容自己承担过渡。")

    if repeated_ratio > 0.08:
        add("L3", "四字/四词重复", "强", f"重复 n-gram {repeated_ratio * 100:.1f}%", "≤ 5%",
            "成串重复明显，像自我复述或模板句。")
    elif repeated_ratio > 0.05:
        add("L3", "四字/四词重复", "中", f"重复 n-gram {repeated_ratio * 100:.1f}%", "≤ 5%",
            "存在成串重复表达，可能是自我复述或模板句。")

    if punct["dash_per_1k"] > 9:
        add("L2", "破折号高频", "弱", f"{punct['dash_per_1k']:.1f}/千字", "习惯信号，非缺陷",
            "破折号是个人风格，也可能是生成文本的标点习惯；只作观察。")

    flags.sort(key=lambda f: {"强": 0, "中": 1, "弱": 2}.get(f["level"], 3))

    dominant = [
        {"layer": k, "score": round(v, 1)}
        for k, v in sorted([("L1", l1), ("L2", l2), ("L3", l3)], key=lambda x: -x[1])
        if v >= 30
    ][:2]
    score = narrowness
    if score >= 65:
        lean = "分布明显偏窄"
    elif score >= 45:
        lean = "分布偏窄"
    elif score >= 30:
        lean = "混合信号"
    else:
        lean = "表层分布较自然"
    if len(sents) < 5:
        confidence = "低（文本过短）"
    elif chars < 200:
        confidence = "低"
    elif chars < 500:
        confidence = "中"
    else:
        confidence = "高"

    longest = sorted(range(len(sents)), key=lambda i: content_len(sents[i]), reverse=True)[:2]
    shortest = sorted(range(len(sents)), key=lambda i: content_len(sents[i]))[:2]

    return {
        "tool": "ai-flavor-diagnosis",
        "version": VERSION,
        "meta": {
            "language": lang,
            "genre": genre,
            "chars": chars,
            "cjk_chars": cjk_chars,
            "latin_words": len(latin_words),
            "sentences": len(sents),
            "paragraphs": len(para_lens),
            "token_mode": token_mode,
            "tokens": n_tokens,
        },
        "config": {
            "short_sentence_cut": short_cut,
            "long_sentence_cut": long_cut,
            "template_ref_per_1k": tpl_ref,
            "genre_note": GENRE_NOTES.get(genre, ""),
        },
        "metrics": {
            "mean_len": round(mean_len, 2),
            "sd_len": round(sd_len, 2),
            "cv": round(cv, 4),
            "bn": round(bn, 4),
            "min_len": min(lens) if lens else 0,
            "max_len": max(lens) if lens else 0,
            "p10_len": round(percentile(lens, 0.10), 1),
            "p90_len": round(percentile(lens, 0.90), 1),
            "short_ratio": round(short_ratio, 4),
            "long_ratio": round(long_ratio, 4),
            "para_cv": round(para_cv, 4),
            "ttr": round(ttr, 4),
            "hapax": round(hapax, 4),
            "top10_token_ratio": round(top10, 4),
            "mtld": round(mtld_value, 1) if mtld_value is not None else None,
            "template_hits": tpl_hits,
            "template_per_1k": round(tpl_per_1k, 2),
            "template_found": tpl_found,
            "opening_unique": round(opening_unique, 4),
            "buzz_per_1k": round(buzz_per_1k, 2),
            "buzz_found": buzz_found,
            "modifier_per_1k": round(mod_per_1k, 2),
            "repeated_ngram_ratio": round(repeated_ratio, 4),
            "punctuation": punct,
        },
        "layer_scores": {
            "L1_lexical": round(l1, 1),
            "L2_rhythm": round(l2, 1),
            "L3_discourse": round(l3, 1),
            "narrowness": round(narrowness, 1),
        },
        "flags": flags,
        "spans": {
            "longest": [{"index": i + 1, "text": compact(sents[i])} for i in longest],
            "shortest": [{"index": i + 1, "text": compact(sents[i])} for i in shortest],
            "template_sentences": [
                {"index": i + 1, "text": compact(sents[i])} for i in tpl_sents[:5]
            ],
            "repeated_openings": repeated_openings,
            "repeated_ngrams": top_grams,
        },
        "verdict": {
            "lean": lean,
            "confidence": confidence,
            "dominant_layers": dominant,
            "note": "这是表层统计分诊，不是 AI 检测概率，也不能证明作者身份；L4 语义/具体性需人工细读。",
        },
    }


def fmt_num(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v)


def render_markdown(result: dict[str, Any], baseline: dict[str, Any] | None = None) -> str:
    meta = result["meta"]
    metrics = result["metrics"]
    scores = result["layer_scores"]
    verdict = result["verdict"]
    lines: list[str] = []
    lines.append("# AI 味诊断报告")
    lines.append("")
    lines.append(
        f"- 文本：{meta['chars']} {'characters' if meta['language'] == 'en' else '字'} / "
        f"{meta['sentences']} {'sentence' if meta['sentences'] == 1 else 'sentences'} / "
        f"{meta['paragraphs']} {'paragraph' if meta['paragraphs'] == 1 else 'paragraphs'}；"
        if meta['language'] == 'en' else
        f"- 文本：{meta['chars']} 字 / {meta['sentences']} 句 / {meta['paragraphs']} 段；"
        f"语言 {meta['language']}；体裁 {meta['genre']}；分词 {meta['token_mode']}"
    )
    lines.append(f"- 结论：**{verdict['lean']}**（置信度 {verdict['confidence']}）")
    if verdict["dominant_layers"]:
        ds = "、".join(f"{d['layer']} {d['score']}" for d in verdict["dominant_layers"])
        lines.append(f"- 主要信号层：{ds}")
    lines.append(f"- 说明：{verdict['note']}")
    lines.append("")
    lines.append("## 一、分层读数")
    lines.append("")
    lines.append("| 层 | 读数（0–100，越高越窄） | 说明 |")
    lines.append("|---|---:|---|")
    lines.append(f"| L1 词汇 | {scores['L1_lexical']} | 词汇尾部、抽象词、套话 |")
    lines.append(f"| L2 节奏 | {scores['L2_rhythm']} | 句长 CV/burstiness、短长句、句首 |")
    lines.append(f"| L3 话语 | {scores['L3_discourse']} | 模板密度、段长、重复 n-gram |")
    lines.append(f"| 合计 | {scores['narrowness']} | 仅 L1–L3 的加权分诊，不含语义层 |")
    lines.append("")
    lines.append("## 二、指标明细")
    lines.append("")
    lines.append("| 指标 | 读数 | 参考带（启发式） |")
    lines.append("|---|---:|---|")
    rows = [
        ("平均句长", f"{metrics['mean_len']}", "随文体变化"),
        ("句长 CV", f"{metrics['cv']:.2f}", "≥ 0.40 更常见于自然散文"),
        ("burstiness B_n", f"{metrics['bn']:+.2f}", "≥ −0.20 较自然"),
        ("短句占比", f"{metrics['short_ratio'] * 100:.0f}%", "≥ 12%"),
        ("长句占比", f"{metrics['long_ratio'] * 100:.0f}%", "≥ 5%"),
        ("段长 CV", f"{metrics['para_cv']:.2f}", "≥ 0.25"),
        ("hapax 比例", f"{metrics['hapax'] * 100:.0f}%", "中文 ≥ 42% / 英文 ≥ 45%"),
        ("MTLD", fmt_num(metrics["mtld"]), "越高越分散；跨语言不可比"),
        ("模板词", f"{metrics['template_per_1k']:.1f}/千字", f"≤ {result['config']['template_ref_per_1k']:.0f}/千字"),
        ("句首唯一率", f"{metrics['opening_unique'] * 100:.0f}%", "≥ 55%"),
        ("抽象/套话", f"{metrics['buzz_per_1k']:.1f}/千字", "≤ 8/千字"),
        ("重复 n-gram", f"{metrics['repeated_ngram_ratio'] * 100:.1f}%", "≤ 5%"),
    ]
    for label, value, ref in rows:
        lines.append(f"| {label} | {value} | {ref} |")
    lines.append("")
    lines.append(f"体裁说明：{result['config']['genre_note']}")
    lines.append("")

    flags = result["flags"]
    lines.append("## 三、命中信号与证据")
    lines.append("")
    if not flags:
        lines.append("未命中强/中信号。仍建议做 L4 细读：具体性、立场、例子、冗余、收束。")
        lines.append("")
    else:
        lines.append("| 层 | 信号 | 强度 | 读数 | 参考 | 为什么 |")
        lines.append("|---|---|---|---|---|---|")
        for f in flags:
            lines.append(
                f"| {f['layer']} | {f['signal']} | {f['level']} | {f['reading']} | {f['reference']} | {f['why']} |"
            )
        lines.append("")
        spans = result["spans"]
        if spans["shortest"] or spans["longest"]:
            lines.append("**句长尾部样本**")
            lines.append("")
            for s in spans["shortest"][:1]:
                lines.append(f"- 最短（第 {s['index']} 句）：{s['text']}")
            for s in spans["longest"][:1]:
                lines.append(f"- 最长（第 {s['index']} 句）：{s['text']}")
            lines.append("")
        if spans["template_sentences"]:
            lines.append("**模板句样本**")
            lines.append("")
            for s in spans["template_sentences"][:3]:
                lines.append(f"- 第 {s['index']} 句：{s['text']}")
            lines.append("")
        if spans["repeated_openings"]:
            lines.append("**重复句首**")
            lines.append("")
            for o in spans["repeated_openings"][:3]:
                lines.append(f"- 「{o['opening']}」× {o['count']}")
            lines.append("")

    if baseline:
        b = baseline.get("metrics", {})
        bs = baseline.get("layer_scores", {})
        lines.append("## 四、复测对比")
        lines.append("")
        lines.append("| 指标 | 改前 | 改后 | 变化 | 方向 |")
        lines.append("|---|---:|---:|---:|---|")
        pairs = [
            ("句长 CV", b.get("cv"), metrics["cv"], "up", False),
            ("B_n", b.get("bn"), metrics["bn"], "up", False),
            ("短句占比", b.get("short_ratio"), metrics["short_ratio"], "up", True),
            ("长句占比", b.get("long_ratio"), metrics["long_ratio"], "up", True),
            ("hapax", b.get("hapax"), metrics["hapax"], "up", True),
            ("模板/千字", b.get("template_per_1k"), metrics["template_per_1k"], "down", False),
            ("句首唯一率", b.get("opening_unique"), metrics["opening_unique"], "neutral", True),
            ("段长 CV", b.get("para_cv"), metrics["para_cv"], "neutral", False),
            ("重复 n-gram", b.get("repeated_ngram_ratio"), metrics["repeated_ngram_ratio"], "down", True),
            ("窄化读数", bs.get("narrowness"), scores["narrowness"], "down", False),
        ]
        for label, before, after, direction, pct in pairs:
            if before is None or after is None:
                continue
            delta = after - before
            up = delta > 0
            if direction == "up":
                good = up
            elif direction == "down":
                good = not up
            else:
                good = None
            arrow = "↑" if up else ("↓" if delta < 0 else "→")
            if good is None or abs(delta) < 1e-9:
                mark = "观察"
            else:
                mark = "改善" if good else "回退"
            if pct:
                lines.append(f"| {label} | {before * 100:.0f}% | {after * 100:.0f}% | {delta * 100:+.0f}pp | {arrow} {mark} |")
            elif isinstance(before, float) and abs(before) <= 1.0 and abs(after) <= 1.0 and label != "窄化读数":
                lines.append(f"| {label} | {before:.2f} | {after:.2f} | {delta:+.2f} | {arrow} {mark} |")
            else:
                lines.append(f"| {label} | {fmt_num(before)} | {fmt_num(after)} | {delta:+.2f} | {arrow} {mark} |")
        lines.append("")

    lines.append("## 边界")
    lines.append("")
    lines.append("- 本报告只覆盖 L1–L3 表层统计；L4（语义具体性、立场、例子、冗余、收束）需人工细读。")
    lines.append("- 指标受文体、长度、语言、分词影响，不可跨文体/跨语言直接比较，更不是 AI 概率。")
    lines.append("- 检测器分数不是作者身份证据；本工具不用于规避检测或伪造作者性。")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AI 味诊断：句长/词汇/话语模板的可解释读数。不是 AI 检测器。"
    )
    parser.add_argument("path", nargs="?", help="文本文件；用 - 从 stdin 读取")
    parser.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    parser.add_argument("--genre", choices=sorted(GENRE_NOTES), default="general")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--baseline", help="改前 JSON（由 --json --out 生成），用于复测对比")
    parser.add_argument("--out", help="写入文件而不是 stdout")
    args = parser.parse_args(argv)

    if not args.path:
        parser.print_help()
        return 2
    try:
        if args.path == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.path).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 2

    result = compute(text, args.lang, args.genre)
    if result["meta"]["sentences"] == 0:
        print("文本为空，或没有可用句子（只含标点/空白）。", file=sys.stderr)
        return 2
    baseline = None
    if args.baseline:
        try:
            baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"读取 baseline 失败：{exc}", file=sys.stderr)
            return 2

    output = json.dumps(result, ensure_ascii=False, indent=2) if args.json else render_markdown(result, baseline)
    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"已写入 {args.out}", file=sys.stderr)
    else:
        print(output, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
