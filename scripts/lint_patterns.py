#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模式命中检查：把"AI 味"的可疑表达按三档处置列出来，只报不改。

三档含义（与 diagnose.py 的统计读数互补，不替代）：
  safe    删掉/换掉不损失信息（空铺垫、客服腔、纯装饰）。仍需人看一眼才能落地。
  suggest 建议改，但要人判断是否改变语气与信息（进行+动词、被字句堆叠、伪对比）。
  review  只标记，不自动改。可能是合法修辞、术语、引语，或需要外部事实才能判断。

设计纪律（吸收自社区项目，非照抄）：
  1. 按作用判断，不按出现次数判断；正式语体整体降档（--register formal）。
  2. 保护区不碰：代码块、行内代码、URL、邮箱、YAML front matter。
  3. 引号内一律降为 review —— 那是别人的话或原文引语。
  4. 豁免条件只在命中附近（±40 字）生效，不用全文关键词放宽，否则一条"流程"会放过整篇。
  5. 找不到命中就什么都不说，不制造改动理由。
  6. `safe` 只表示"删了不丢信息"，不表示"批准自动写回原文"。

用法：
  python3 lint_patterns.py draft.md
  python3 lint_patterns.py draft.md --json --out hits.json
  python3 lint_patterns.py draft.md --check          # 门禁：有 safe 命中即退出码 1
  python3 lint_patterns.py draft.md --check --strict # 更严：有 suggest 也退出码 1
  python3 lint_patterns.py draft.md --register formal
  python3 lint_patterns.py - --lang en
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VERSION = "2.0.0"

TIER_ORDER = {"safe": 0, "suggest": 1, "review": 2}
TIER_LABEL = {"safe": "可直接改", "suggest": "建议改（需确认）", "review": "仅标记"}
REGISTER_SHIFT = {"casual": 0, "neutral": 0, "formal": 1}

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?…])\s*|\n+")
KEEP_WINDOW = 40

# ---------------------------------------------------------------- 保护区

FENCE_RE = re.compile(r"```.*?```", re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
URL_RE = re.compile(r"https?://[^\s)\]]+|www\.[^\s)\]]+")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
FRONTMATTER_RE = re.compile(r"\A---\n.*?\n---\n", re.S)


def protect_spans(text: str) -> list[tuple[int, int, str]]:
    """返回保护区区间。命中落在这些区间内一律不判 safe。"""
    spans: list[tuple[int, int, str]] = []
    for m in FENCE_RE.finditer(text):
        spans.append((m.start(), m.end(), "code_block"))
    for m in INLINE_CODE_RE.finditer(text):
        spans.append((m.start(), m.end(), "inline_code"))
    for m in URL_RE.finditer(text):
        spans.append((m.start(), m.end(), "url"))
    for m in EMAIL_RE.finditer(text):
        spans.append((m.start(), m.end(), "email"))
    m = FRONTMATTER_RE.match(text)
    if m:
        spans.append((m.start(), m.end(), "frontmatter"))
    return spans


def quoted_spans(text: str) -> list[tuple[int, int, str]]:
    """引号区间：引号内是引语或术语，只标不改。"""
    out: list[tuple[int, int, str]] = []
    for pat in (r"“[^”\n]{2,200}”", r"「[^」\n]{2,200}」"):
        for m in re.finditer(pat, text):
            out.append((m.start(), m.end(), "quoted"))
    return out


def overlap(a0: int, a1: int, spans: list[tuple[int, int, str]]) -> str | None:
    for b0, b1, kind in spans:
        if a0 < b1 and b0 < a1:
            return kind
    return None


# ---------------------------------------------------------------- 规则表

def R(rid: str, tier: str, group: str, name: str, pattern: str,
      action: str, keep: str | None = None, keep_re: str | None = None) -> dict[str, Any]:
    return {
        "id": rid,
        "tier": tier,
        "group": group,
        "name": name,
        "re": re.compile(pattern),
        "action": action,
        "keep": keep,
        "keep_re": re.compile(keep_re) if keep_re else None,
    }


RULES_ZH: list[dict[str, Any]] = [
    # ---- A 铺垫代替陈述
    R("A4", "safe", "A 铺垫",
      "时代背景式开头",
      r"(?:在当今|在当前|在如今)[^。！？\n]{0,16}(?:背景|语境|浪潮|大潮|形势)下?",
      "删掉背景句，直接从具体对象或事实写起。",
      keep="背景句若带时间、政策、数据等独立信息，压成半句而不是全删。",
      keep_re=r"(?:\d{2,4}\s*年|政策|规定|报告|统计)"),
    R("A4b", "safe", "A 铺垫",
      "随着……的发展／到来",
      r"随着[^。，；\n]{0,18}(?:的(?:飞速|快速|不断|持续)?(?:发展|进步|普及|演进|到来|深入))",
      "背景无独立信息就压缩或删除。",
      keep="「随着文件数量增加，检索时间也在增长」这类是真因果，必须留。",
      keep_re=r"(?:增加|上升|下降|减少|扩大|缩小)[，,]\s*[^。]{0,20}(?:也|随之|相应|都)"),
    R("A1", "suggest", "A 铺垫",
      "不是 X，而是 Y／不仅是 X，更是 Y",
      r"(?:不仅仅?是|并非)[^。；\n]{2,30}(?:而是|更是)[^。；\n]{2,30}",
      "换成读者以前怎么做、现在怎么做；两层都有实质信息时保留。",
      keep="若 X 与 Y 各自承载不同事实（成本 vs 效率），两层都要在，只删「不仅…更是」这层壳。",
      keep_re=r"\d"),
    R("A5", "suggest", "A 铺垫",
      "只有…才能 式空洞条件",
      r"(?:只有这样|唯有如此|只有这[样般])[，,]?[^。\n]{0,20}(?:才能|方能|才可能)",
      "条件如果没写清就不成立；把条件写成可核查的事实。",
      keep="真有明确条件（只有降低 X 到 Y 才能中标）就保留并补数字。",
      keep_re=r"\d"),
    R("A3", "review", "A 铺垫",
      "格言式伪深度",
      r"(?:这才是|真正的)[^。\n]{0,8}(?:本质|底层逻辑|分水岭|分界线)(?:所在)?[。！]",
      "只标记：这类句子可能是作者的真实判断，别当模板删。",
      keep="作者自己的判断句不删；只有明显替代具体结论时才改。"),

    # ---- B 公式化节奏
    R("B6", "suggest", "B 节奏",
      "强凑三段／四段序列",
      r"(?:首先[^。\n]{0,40}[。；])[^。\n]{0,10}(?:其次|第二)[^。\n]{0,40}[。；]",
      "允许只写两点；把「最后」换成具体结论。",
      keep="学术综述、操作步骤里的序号是导航，按体裁保留。",
      keep_re=r"(?:步骤|第[一二三四五]步|操作顺序|实验阶段)"),
    R("B9", "suggest", "B 节奏",
      "限定词堆叠",
      r"(?:在一定程度上|从某种意义上说|在某种程度上|可以说)[^。\n]{0,30}(?:在一定程度上|从某种意义上说|在某种程度上|可以说)",
      "同类限定词全文留一处，其余删。",
      keep="每个判断各自的确定程度不同，不要统一降级。"),
    R("B11", "review", "B 节奏",
      "被字句（施事未知）",
      r"被认为|被视为|被广泛|被普遍|被赋予",
      "只标记：施事不明时被动句是对的，不要硬改主动。",
      keep="「被认为可能有关」不等于「导致」，改写不能升级因果关系。"),
    R("B10", "suggest", "B 节奏",
      "生造复合修饰",
      r"(?:全链路|全场景|多维度|立体化|矩阵式|体系化)(?:的)?(?:赋能|升级|解决方案|能力|布局)",
      "还原成具体做了什么、对谁做。"),

    # ---- C 拔高与借权威
    R("C13", "safe", "C 拔高",
      "意义拔高",
      r"(?:具有|有着)(?:重要|深远|重大|里程碑)(?:的)?(?:现实|历史|战略)?(?:意义|影响|价值)",
      "删掉；前面的事实已经说了。",
      keep="若后面紧跟可核查的具体影响（数字、范围），保留那半句。",
      keep_re=r"\d"),
    R("C15", "safe", "C 拔高",
      "句尾补充式拔高",
      r"(?:为|给)[^。；\n]{0,20}(?:奠定|打下)了?[^。；\n]{0,8}(?:坚实|良好|扎实)?(?:的)?(?:基础|根基)"
      r"|(?:提供|给予)了?[^。；\n]{0,10}(?:有力|强大|坚实)(?:的)?(?:支撑|保障|抓手)",
      "整句删；前半句有实质内容就留前半句。"),
    R("C16", "suggest", "C 拔高",
      "声势型黑话",
      r"(?:赋能|抓手|闭环|组合拳|底层逻辑|顶层设计|范式跃迁|方法论沉淀|打通心智|生态化|护城河)",
      "用来凑声势就换成材料里已有的动作或结果；作为行业术语原样保留。",
      keep="「闭环控制」「生态位」这类术语必须原样保留，只清理修辞用法。",
      keep_re=r"(?:闭环控制|生态位|控制回路|闭环系统)"),
    R("C17", "review", "C 拔高",
      "无来源借权威",
      r"(?:研究表明|研究显示|数据显示|专家(?:指出|认为)|业内(?:普遍|广泛)(?:认为|认可)|据统计)",
      "只标记：先去全文确认有没有给来源；没有就外置提示缺来源，不擅自删论断。",
      keep="普通事实未附证据不等于假。删无源论断需要用户明确授权。"),
    R("C18", "suggest", "C 拔高",
      "回避「是／有」",
      r"(?:起到了|发挥着|扮演着)[^。；\n]{0,12}(?:作用|角色)|(?:予以|加以)(?:解决|处理|优化|完善)",
      "换成直接的动词或「是／有」。",
      keep="正式文书里「予以处理」有固定文体功能，按 register 判断。"),
    R("C16b", "suggest", "C 拔高",
      "自我加冕式断言",
      r"(?:业内首个|行业首创|国内领先|全球领先|唯一一家|首创性)",
      "只降不升：有实据保留并补口径，无实据改成做了什么。",
      keep="排名、首次、保证属事实主张，删除会改变信息强度，需用户确认。"),

    # ---- D 公式化排版
    R("D19", "suggest", "D 排版",
      "粗体当段落标签",
      r"^\s*(?:[-*]\s*)?\*\*[^*\n]{2,12}(?:：|:)\*\*",
      "去掉标签，把内容并回段落；真正的并列项保留。",
      keep="操作步骤、参数清单、独立要点该用列表就用。"),
    R("D20", "suggest", "D 排版",
      "装饰性标题",
      r"^\s*#{1,6}\s*[^\n]{0,20}(?:🚀|✨|💡|🎯|🔥|📌|✅)\s*",
      "删 emoji，标题只留信息。"),
    R("D21", "suggest", "D 排版",
      "中英引号混用",
      r'(?<![A-Za-z])"[^"\n]{2,40}"(?![A-Za-z])',
      "中文正文改用中文引号；代码与配置里的直引号不动。",
      keep="URL、路径、代码片段里的直引号属保护区。"),

    # ---- E 聊天残留
    R("E22", "safe", "E 聊天残留",
      "客服腔",
      r"(?:感谢(?:您的|你的)(?:提问|关注|阅读)|希望对(?:您|你)(?:有所)?帮助|如有(?:任何)?(?:疑问|问题)[，,]?(?:欢迎|请)|如需进一步(?:了解|沟通))",
      "删；交付稿不需要客服话术。"),
    R("E23", "safe", "E 聊天残留",
      "模型免责与知识边界",
      r"(?:作为(?:一个)?(?:AI|人工智能|语言模型)|截至(?:我的)?知识(?:截止|更新)|我的训练数据)",
      "删；不要出现在成稿里。"),
    R("E25", "safe", "E 聊天残留",
      "谈论上一稿／编辑旁白",
      r"(?:在上一(?:版|稿)中|根据(?:您|你)的(?:要求|反馈)[，,]?(?:我)?(?:已|做了)|(?:我)?已(?:为您|帮你)(?:修改|调整|优化)|以下是(?:修改|优化)(?:后|过)的)",
      "删；交付稿不留编辑过程自述。"),
    R("E24", "suggest", "E 聊天残留",
      "首段复读标题",
      r"^#{1,6}\s*(?P<h>[^\n]{2,30})\n+\s*(?P=h)[，,。]",
      "首段不要重复标题，直接进入内容。"),

    # ---- F 中文专有
    R("F26", "suggest", "F 中文句式",
      "层叠的长定语",
      r"[\u4e00-\u9fff]{2,6}(?:的[\u4e00-\u9fff]{6,}){2,}的",
      "拆成两句或后置修饰；保留修饰关系，不按字数硬删。",
      keep="「我的同事看过你的稿子，也读过他的回复」这类短定语并列是对的，别动。"),
    R("F27", "suggest", "F 中文句式",
      "进行＋动词",
      r"进行(?:了|着|一次|全面|系统|深入|重点)?(?:测试|优化|调整|梳理|分析|评估|改进|升级|部署|推广|培训|排查|治理|改造)",
      "换直接动词（进行测试→测试）。",
      keep="保留「正在／已经／计划／次数／范围／结果」这些情态与量化信息；不能把「正在测试」写成「测试了」。",
      keep_re=r"(?:正在|已经|计划|将于|分\d+次)"),
    R("F28", "suggest", "F 中文句式",
      "同句被字句堆叠",
      r"被[^。；\n]{0,25}被",
      "拆句或改主动；施事未知的被动保留。",
      keep="改主动时不能改变归因：报告者不等于原因判断者。"),
    R("F29a", "suggest", "F 中文句式",
      "四字排比（顿号连接）",
      r"[\u4e00-\u9fff]{4}、[\u4e00-\u9fff]{4}、[\u4e00-\u9fff]{4}",
      "只处理同义堆叠或与文体不符的排比，改成具体表述。",
      keep="数量不变、顺序不变、权限不变这类排比各自承载约束，一条都不能删。"),
    R("F29b", "review", "F 中文句式",
      "四字短句串（逗号连接）",
      r"[\u4e00-\u9fff]{4}，[\u4e00-\u9fff]{4}，[\u4e00-\u9fff]{4}",
      "只标记：逗号连三个四字句可能真是排比，也可能只是正常短句串，正则分不清。",
      keep="自然叙事的短句串不要动；只有同义堆叠、凑声势的排比才值得改。"),
    R("F31", "safe", "F 中文句式",
      "套话收尾",
      r"(?:总而言之|综上所述|总的来说)[，,]?[^。\n]{0,20}(?:拭目以待|期待(?:更多)?可能|未来可期|开启(?:全新)?(?:篇章|征程)|迈(?:向|上)(?:新的)?台阶|让我们)",
      "删；前面已经说完了。",
      keep="「综上，两种方案都无法满足离线要求，暂不采用」是有内容的结论，保留。"),
    R("F30", "safe", "F 中文句式",
      "空洞总结句",
      r"(?:综上所述|总而言之)[，,][^。\n]{0,15}(?:具有|有着)[^。\n]{0,12}(?:意义|价值|作用|优势)",
      "删；换成具体结论或下一步。"),
    R("F32", "suggest", "F 中文句式",
      "抽象动词＋抽象宾语",
      r"(?:实现|构建|打造|推动|推进|深化|加快|提升|强化)(?:了)?(?:全面|整体|系统性|深层次)?(?:的)?(?:提升|优化|升级|演进|跃迁|闭环|体系|能力建设|能力重构)",
      "换成具体动作与对象；每段允许一个精确领域词。"),

    # ---- G 立场与具体性（L4 探针的文本线索）
    R("G40", "review", "G 立场",
      "两面都对的两面话",
      r"一方面[^。\n]{0,40}另一方面[^。\n]{0,40}",
      "只标记：给出一个明确判断，再给不成立的条件。",
      keep="真有对立利弊时两层都要在，不要改成一味断言。"),
    R("G41", "review", "G 立场",
      "集合名词当主语",
      r"(?:企业|用户|客户|行业|组织|团队)(?:们)?(?:应(?:当)?|需要|必须|要)[^。\n]{0,20}(?:理性|积极|高度|充分)",
      "只标记具体性弱：换一个可指认的对象或场景，细节必须来自材料。",
      keep="没有材料就不能补细节，宁可标「此处需要例子」。"),
]

RULES_EN: list[dict[str, Any]] = [
    R("e1", "safe", "A 铺垫", "in today's ... landscape",
      r"in today'?s (?:fast-paced|ever-changing|ever-evolving|digital|modern)[^.,\n]{0,30}",
      "Delete; start from the concrete subject."),
    R("e2", "safe", "E 聊天残留", "chatbot residue",
      r"(?:as an ai language model|i hope this helps|feel free to (?:ask|reach out)|let me know if you(?:'d| would) like)",
      "Delete from deliverable prose."),
    R("e3", "suggest", "A 铺垫", "not only ... but also",
      r"not only[^.\n]{2,60}but also[^.\n]{2,60}",
      "Rewrite as two plain statements when both carry facts."),
    R("e4", "suggest", "C 拔高", "AI-frequent verbs",
      r"\b(?:delve into|navigate the|underscore(?:s)? the|a testament to|plays? a (?:crucial|pivotal|vital) role|seamless(?:ly)? integrat\w+)",
      "Replace with the concrete action."),
    R("e5", "review", "C 拔高", "unsourced authority",
      r"\b(?:studies show|research suggests|experts (?:say|argue)|it is widely (?:believed|accepted)|data shows)\b",
      "Flag only; check whether the source is cited."),
    R("e6", "suggest", "B 节奏", "stacked hedges",
      r"\b(?:arguably|somewhat|relatively|to some extent|in some sense)\b[^.\n]{0,40}\b(?:arguably|somewhat|relatively|to some extent|in some sense)\b",
      "Keep one hedge per claim."),
]


def rules_for(lang: str) -> list[dict[str, Any]]:
    return RULES_ZH if lang == "zh" else RULES_EN


# ---------------------------------------------------------------- 主流程

def detect_lang(text: str) -> str:
    cjk = len(CJK_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z][A-Za-z'\-]*", text))
    if cjk + latin == 0:
        return "zh"
    return "zh" if cjk / max(1, cjk + latin) >= 0.2 else "en"


def sentence_index_map(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"[^。！？!?…\n]+[。！？!?…]?", text):
        seg = m.group(0)
        if seg.strip() and (CJK_RE.search(seg) or re.search(r"[A-Za-z]{2}", seg)):
            spans.append((m.start(), m.end()))
    return spans or [(0, len(text))]


def shift_tier(tier: str, register: str, forced: str | None = None) -> str:
    if forced:
        return forced
    n = TIER_ORDER[tier] + REGISTER_SHIFT.get(register, 0)
    return {0: "safe", 1: "suggest", 2: "review"}[min(2, n)]


def lint(text: str, lang: str, register: str, min_tier: str) -> dict[str, Any]:
    prot = protect_spans(text)
    quoted = quoted_spans(text)
    sent_spans = sentence_index_map(text)
    rules = rules_for(lang)

    hits: list[dict[str, Any]] = []
    seen: set[tuple[str, int, int]] = set()

    def locate(pos: int) -> int:
        for i, (a, b) in enumerate(sent_spans):
            if a <= pos < b:
                return i + 1
        return 1

    for rule in rules:
        for m in rule["re"].finditer(text):
            a, b = m.start(), m.end()
            key = (rule["id"], a, b)
            if key in seen:
                continue
            seen.add(key)

            forced, note = None, ""
            pk = overlap(a, b, prot)
            if pk:
                forced, note = "review", f"命中落在保护区（{pk}），不自动处置"
            elif overlap(a, b, quoted):
                forced, note = "review", "命中在引号内：这是引语或术语，只标不改"

            tier = shift_tier(rule["tier"], register, forced)
            # 豁免条件只在命中附近生效，避免一处关键词放宽整篇
            window = text[max(0, a - KEEP_WINDOW): b + KEEP_WINDOW]
            keep_hit = bool(rule["keep_re"] and rule["keep_re"].search(window))
            if keep_hit and tier == "safe":
                tier = "suggest"
            if TIER_ORDER[tier] < TIER_ORDER[min_tier]:
                continue

            hits.append({
                "rule": rule["id"],
                "name": rule["name"],
                "group": rule["group"],
                "tier": tier,
                "tier_label": TIER_LABEL[tier],
                "sentence": locate(a),
                "match": m.group(0),
                "context": re.sub(r"\s+", " ", text[max(0, a - 24): min(len(text), b + 24)]).strip(),
                "action": rule["action"],
                "keep": rule["keep"],
                "keep_triggered": keep_hit,
                "note": note,
            })

    counts = {t: sum(1 for h in hits if h["tier"] == t) for t in ("safe", "suggest", "review")}
    counts["total"] = len(hits)
    return {
        "tool": "ai-flavor-diagnosis/lint_patterns",
        "version": VERSION,
        "meta": {
            "language": lang,
            "register": register,
            "chars": len(re.sub(r"\s", "", text)),
            "sentences": len(sent_spans),
            "rules_checked": len(rules),
        },
        "counts": counts,
        "hits": hits,
        "note": "三档只是处置建议，不是 AI 概率；safe 表示删了不丢信息，不表示批准自动写回。",
    }


def group_hits(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一规则合并成一行，避免「闭环×4」把表格撑爆。"""
    groups: dict[str, dict[str, Any]] = {}
    for h in hits:
        g = groups.get(h["rule"])
        if g is None:
            g = dict(h)
            g["count"] = 0
            g["tokens"] = []
            g["sentences"] = []
            groups[h["rule"]] = g
        g["count"] += 1
        if h["match"] not in g["tokens"]:
            g["tokens"].append(h["match"])
        if h["sentence"] not in g["sentences"]:
            g["sentences"].append(h["sentence"])
    return list(groups.values())


def render(result: dict[str, Any]) -> str:
    meta, counts = result["meta"], result["counts"]
    lines = ["# 模式命中检查", ""]
    lines.append(f"- 文本：{meta['chars']} 字 / {meta['sentences']} 句；语言 {meta['language']}；"
                 f"语体 {meta['register']}；已查规则 {meta['rules_checked']} 条")
    lines.append(f"- 命中：共 {counts['total']} 处 = 可直接改 {counts['safe']} + "
                 f"建议改 {counts['suggest']} + 仅标记 {counts['review']}")
    lines.append(f"- 说明：{result['note']}")
    lines.append("")
    if not result["hits"]:
        lines.append("未命中任何模式。这不等于文本自然——L4（具体性、立场、例子、冗余、收束）仍需细读；"
                     "也可能只是这份稿子不在规则覆盖范围内。")
        return "\n".join(lines) + "\n"

    for tier in ("safe", "suggest", "review"):
        bucket = [h for h in result["hits"] if h["tier"] == tier]
        if not bucket:
            continue
        lines.append(f"## {TIER_LABEL[tier]}（{len(bucket)} 处 / {len(group_hits(bucket))} 类）")
        lines.append("")
        lines.append("| 模式 | 次数 | 句 | 命中片段 | 动作 |")
        lines.append("|---|---:|---|---|---|")
        for g in group_hits(bucket):
            toks = "、".join(f"`{t[:16]}`" for t in g["tokens"][:4])
            if len(g["tokens"]) > 4:
                toks += " 等"
            sents = ",".join(str(s) for s in g["sentences"][:6])
            hit_note = " ⚠️豁免触发" if g["keep_triggered"] else ""
            lines.append(f"| {g['name']}{hit_note} | {g['count']} | {sents} | {toks} | {g['action']} |")
        lines.append("")

    keeps = {h["rule"]: h for h in result["hits"] if h["keep"]}
    if keeps:
        lines.append("## 别改错的例外")
        lines.append("")
        for h in keeps.values():
            lines.append(f"- **{h['name']}**：{h['keep']}")
        lines.append("")

    notes = [h for h in result["hits"] if h["note"]]
    if notes:
        lines.append("## 降档原因")
        lines.append("")
        for h in notes[:10]:
            lines.append(f"- 第 {h['sentence']} 句：{h['note']}（`{h['match'][:20]}`）")
        lines.append("")

    lines.append("## 边界")
    lines.append("")
    lines.append("- 规则只覆盖可模式化的表层表达；语义具体性、立场强度、例子质量靠人工细读。")
    lines.append("- 正式语体（--register formal）整体降一档：学术、公文、技术规范里很多表达是合法的。")
    lines.append("- 命中数不是 AI 概率，也不是质量分。改完不必追求降到 0。")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="模式命中检查：三档处置，只报不改。")
    ap.add_argument("path", nargs="?", help="文本文件；用 - 从 stdin 读取")
    ap.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    ap.add_argument("--register", choices=["casual", "neutral", "formal"], default="neutral",
                    help="formal 时整体降一档（学术/公文/技术规范）")
    ap.add_argument("--min-tier", choices=["safe", "suggest", "review"], default="safe",
                    help="只显示该档及以上（safe < suggest < review）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--check", action="store_true", help="门禁模式：有 safe 命中即退出码 1")
    ap.add_argument("--strict", action="store_true", help="配合 --check：有 suggest 也退出码 1")
    args = ap.parse_args(argv)

    if not args.path:
        ap.print_help()
        return 2
    try:
        text = sys.stdin.read() if args.path == "-" else Path(args.path).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 2

    lang = detect_lang(text) if args.lang == "auto" else args.lang
    result = lint(text, lang, args.register, args.min_tier)

    if args.check:
        c = result["counts"]
        bad = c["safe"] > 0 or (args.strict and c["suggest"] > 0)
        print(f"mode_hits total={c['total']} safe={c['safe']} suggest={c['suggest']} review={c['review']} "
              f"-> {'FAIL' if bad else 'PASS'}")
        if bad:
            shown = [x for x in result["hits"]
                     if x["tier"] == "safe" or (args.strict and x["tier"] == "suggest")]
            for h in shown[:12]:
                print(f"  [{h['tier']}] 第{h['sentence']}句 {h['name']}: {h['context'][:70]}")
        return 1 if bad else 0

    output = json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result)
    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"已写入 {args.out}", file=sys.stderr)
    else:
        print(output, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
