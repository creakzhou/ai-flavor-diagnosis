#!/usr/bin/env python3
"""Check that facts survive a rewrite: numbers, quotes, and protected terms.

Covers what a rewrite most often destroys:
  1. numbers with units (37 个、12%、1.2 亿)
  2. quoted strings ("...", “...”)
  3. protected terms: URLs, file paths, version strings, emails, code identifiers

Usage:
    python3 check_preserved.py original.md revised.md
    python3 check_preserved.py original.md revised.md --json
    python3 check_preserved.py original.md revised.md --strict

Exit code 0 when nothing is missing AND no unconfirmed numbers were added;
1 otherwise (the report still prints).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FENCE_RE = re.compile(r"```.*?```", re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")

# Numbers with optional thousands separators, decimals, and a short unit.
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"(?:\.\d+)?"
    r"\s*(?:%|％|万|亿|元|万美元|亿元|个|家|人|年|月|日|岁|倍|bp|pct|台|天|周|小时)?"
)
QUOTE_RE = re.compile(r"[“\"]([^”\"\n]{2,80})[”\"]")

URL_RE = re.compile(r"https?://[^\s)\]）】]+|www\.[^\s)\]）】]+")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PATH_RE = re.compile(
    r"(?:/[\w.\-\u4e00-\u9fff]+){2,}/?[\w.\-\u4e00-\u9fff]*"
    r"|[\w\-\u4e00-\u9fff]+(?:/[\w\-\u4e00-\u9fff]+)*\.(?:md|txt|py|json|csv|xlsx|xls|docx|pdf|pptx|js|ts|html|sh|yaml|yml|sql)\b"
)
VERSION_RE = re.compile(r"\bv\d+\.\d+(?:\.\d+)?\b")
IDENT_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b|\b[a-z]+[A-Z][A-Za-z0-9]*\b")
UNIT_RE = re.compile(r"[%％万亿元个家人年月日岁倍台天周小时]|bp|pct|万美元")

LIST_NUMBERS = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}


def strip_code(text: str) -> str:
    return INLINE_CODE_RE.sub(" ", FENCE_RE.sub(" ", text))


def squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def norm_number(raw: str) -> str:
    s = raw.replace("％", "%").replace("，", "").replace(",", "")
    return re.sub(r"\s+", "", s)


def numbers(text: str) -> list[str]:
    out = []
    for m in NUMBER_RE.finditer(strip_code(text)):
        raw = m.group(0).strip()
        norm = norm_number(raw)
        has_unit = bool(UNIT_RE.search(raw))
        has_decimal = "." in norm
        if not has_unit and not has_decimal and norm in LIST_NUMBERS:
            continue
        if norm:
            out.append(norm)
    return out


def quotes(text: str) -> list[str]:
    out = []
    for m in QUOTE_RE.finditer(strip_code(text)):
        q = squeeze(m.group(1))
        if q:
            out.append(q)
    return out


def terms(text: str) -> dict[str, list[str]]:
    """受保护专名：URL、邮箱、路径、版本号、代码标识符。代码块内不算（代码本身不参与改写）。"""
    plain = strip_code(text)
    found: dict[str, list[str]] = {
        "url": URL_RE.findall(plain),
        "email": EMAIL_RE.findall(plain),
        "path": [p for p in PATH_RE.findall(plain) if len(p) > 3],
        "version": VERSION_RE.findall(plain),
        "identifier": [i for i in IDENT_RE.findall(plain) if len(i) >= 6],
    }
    return {k: list(dict.fromkeys(v)) for k, v in found.items()}


def compare(original: str, revised: str, strict: bool = False) -> dict:
    orig_nums, rev_nums = numbers(original), numbers(revised)
    orig_quotes, rev_quotes = quotes(original), quotes(revised)
    rev_num_set, rev_quote_set = set(rev_nums), set(rev_quotes)

    missing_nums = [n for n in dict.fromkeys(orig_nums) if n not in rev_num_set]
    missing_quotes = [q for q in dict.fromkeys(orig_quotes) if q not in rev_quote_set]
    extra_nums = [n for n in dict.fromkeys(rev_nums) if n not in set(orig_nums)]

    orig_terms, rev_terms = terms(original), terms(revised)
    rev_squeezed = squeeze(revised)
    missing_terms: dict[str, list[str]] = {}
    for kind, values in orig_terms.items():
        gone = [v for v in values if squeeze(v) not in rev_squeezed]
        if gone:
            missing_terms[kind] = gone

    ok = not missing_nums and not missing_quotes and not missing_terms
    if strict and extra_nums:
        ok = False
    return {
        "original": {
            "numbers": len(orig_nums),
            "unique_numbers": len(set(orig_nums)),
            "quotes": len(orig_quotes),
            "terms": {k: len(v) for k, v in orig_terms.items()},
        },
        "revised": {
            "numbers": len(rev_nums),
            "unique_numbers": len(set(rev_nums)),
            "quotes": len(rev_quotes),
            "terms": {k: len(v) for k, v in rev_terms.items()},
        },
        "missing_numbers": missing_nums,
        "missing_quotes": missing_quotes,
        "missing_terms": missing_terms,
        "extra_numbers": extra_nums,
        "strict": strict,
        "ok": ok,
    }


TERM_LABEL = {
    "url": "链接",
    "email": "邮箱",
    "path": "文件路径",
    "version": "版本号",
    "identifier": "代码标识符",
}


def main() -> int:
    ap = argparse.ArgumentParser(description="检查改写是否丢失数字/引文/受保护专名")
    ap.add_argument("original")
    ap.add_argument("revised")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="新增数字也算不通过（默认只提示）")
    args = ap.parse_args()

    try:
        original = Path(args.original).read_text(encoding="utf-8")
        revised = Path(args.revised).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"错误：无法读取文件：{exc}", file=sys.stderr)
        return 2

    result = compare(original, revised, args.strict)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("# 事实保留检查\n")
        print(f"- 原文数字/单位：{result['original']['unique_numbers']} 个；"
              f"改写后：{result['revised']['unique_numbers']} 个")
        print(f"- 原文引文：{result['original']['quotes']} 处；"
              f"改写后：{result['revised']['quotes']} 处")
        t = result["original"]["terms"]
        if t:
            print("- 受保护专名：" + "、".join(f"{TERM_LABEL.get(k, k)} {v}" for k, v in t.items() if v))
        if result["missing_numbers"]:
            print("\n## 缺失的数字（需人工确认）")
            for n in result["missing_numbers"]:
                print(f"- `{n}`")
        if result["missing_quotes"]:
            print("\n## 缺失的引文（需人工确认）")
            for q in result["missing_quotes"]:
                print(f"- “{q}”")
        if result["missing_terms"]:
            print("\n## 缺失的受保护专名（改写通常不该动这些）")
            for kind, values in result["missing_terms"].items():
                for v in values:
                    print(f"- [{TERM_LABEL.get(kind, kind)}] `{v}`")
        if result["extra_numbers"]:
            tag = "未确认新增" if args.strict else "确认不是编造"
            print(f"\n## 新增的数字（{tag}）")
            for n in result["extra_numbers"]:
                print(f"- `{n}`")
        print("\n结论：**通过**" if result["ok"] else "\n结论：**有缺失，需人工核对**")
        print("\n说明：只比对数字、引号内文本与受保护专名；同义换算（1.2 亿 → 12000 万）会被报为缺失，"
              "请人工确认语义是否等价；代码块不参与比对。")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
