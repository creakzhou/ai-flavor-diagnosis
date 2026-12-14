# AI 味诊断与修复

[![License: MIT](https://img.shields.io/badge/license-MIT-2b2b2b.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-2b2b2b.svg)](https://www.python.org/)
[![Not a detector](https://img.shields.io/badge/not%20an-AI%20detector-a1c1aa.svg)](#与检测器的关系)

**把"这段读起来很 AI"拆成可测量的读数，再按分布修复。不是 AI 检测器，不承诺过任何检测器。**

大多数"去 AI 味"项目给你一份禁用词清单，让你把"综上所述"换成别的话。这个项目不一样：它先测量文本的统计分布（句长 burstiness、词汇尾部、模板密度、段落结构），再定位到具体第几句、哪个短语，最后告诉你**哪句该改、哪句更该留**。

> 给 agent 的价值：改稿最有价值的不是"能改"，是"知道什么时候不该改"。

### English

A diagnostic skill for "AI-flavored" writing, built for Chinese and English prose. It measures the statistical distribution of a text (sentence burstiness, lexical tail, discourse templates), locates suspected patterns by sentence, and grades each hit into three tiers: **safe to fix**, **needs human judgment**, **flag only**. Facts, quotes, URLs, paths and version strings are verified after rewriting. It is not an AI detector, and it never claims to pass one — the theoretical ceiling of detection is the total-variation distance between human and machine distributions, not a tunable threshold.

## 为什么不是又一份提示词

| 常见做法 | 这个项目 |
|---|---|
| 一份禁用词清单，全文替换 | 先测分布，再定位到句，按三档处置 |
| 所有"AI 词"一律删 | 每条规则带**豁免条件**：「随着文件数量增加，检索时间也在增长」是真因果，必须留 |
| 改得越多越好 | 文本本来自然时，正确答案是"不用改" |
| 事实靠模型自觉 | `check_preserved.py` 核对数字、引文、URL、路径、版本号、代码标识符 |
| 学术/公文本一律口语化 | `--register formal` 整体降档——中文"公文味"和"AI 味"高度重叠，宁可漏报 |

## 安装

三种方式，任选：

```bash
# 1) 用 skills 生态的 CLI（第三方工具）
npx skills add creakzhou/ai-flavor-diagnosis

# 2) 用仓库自带脚本（自动探测安装位置）
git clone https://github.com/creakzhou/ai-flavor-diagnosis.git
cd ai-flavor-diagnosis && bash install.sh

# 3) 手动复制
cp -R ai-flavor-diagnosis ~/.claude/skills/          # Claude Code
cp -R ai-flavor-diagnosis ~/.workbuddy/skills/       # WorkBuddy
cp -R ai-flavor-diagnosis ~/.dsh/skills/             # DSH
```

要求：Python 3.8+；可选 `jieba`（中文分词更准，未安装则按字符切分）。

不需要 Python 也能用：`SKILL.md` 里的四层模型、编辑范围、九条动作、质量闸门都是纯文本规则，任何支持 skill 的 agent 都能读。

## 快速开始

```bash
SKILL_DIR="${AI_FLAVOR_DIR:-$HOME/.claude/skills/ai-flavor-diagnosis}"   # 换成你的安装位置

# 1. 分布诊断：整体节奏窄不窄
python3 "$SKILL_DIR/scripts/diagnose.py" draft.md

# 2. 模式定位：第几句、哪个短语、该改还是该留
python3 "$SKILL_DIR/scripts/lint_patterns.py" draft.md

# 3. 存基线，改完复测
python3 "$SKILL_DIR/scripts/diagnose.py" draft.md --json --out before.json
python3 "$SKILL_DIR/scripts/diagnose.py" revised.md --baseline before.json

# 4. 事实与专名核对
python3 "$SKILL_DIR/scripts/check_preserved.py" draft.md revised.md
```

也可以当流水线门禁用（只报不改，给退出码）：

```bash
python3 "$SKILL_DIR/scripts/lint_patterns.py" draft.md --check          # 有可直接改的命中 → 退出码 1
python3 "$SKILL_DIR/scripts/lint_patterns.py" draft.md --check --strict # 有建议改也 → 退出码 1
```

## 输出示例

```
命中：共 12 处 = 可直接改 3 + 建议改 8 + 仅标记 1

## 可直接改（3 处 / 3 类）
| 模式 | 次数 | 句 | 命中片段 | 动作 |
| 时代背景式开头 | 1 | 1 | `在当今数字化转型的时代背景下` | 删掉背景句，直接从具体对象或事实写起。|
| 意义拔高 | 1 | 9 | `具有重要的战略意义` | 删掉；前面的事实已经说了。|

## 别改错的例外
- 时代背景式开头：背景句若带时间、政策、数据等独立信息，压成半句而不是全删。
- 声势型黑话：「闭环控制」「生态位」这类术语必须原样保留，只清理修辞用法。
```

## 三档处置

| 档 | 含义 | 谁决定 |
|---|---|---|
| `safe` 可直接改 | 删了不丢信息，也不改变语气强度 | 人看一眼引用即可落地 |
| `suggest` 建议改 | 改了可能改变信息或语气 | 人逐条判断，不改也正常 |
| `review` 仅标记 | 可能是合法修辞、术语、引语 | 只提醒，不催改 |

两条保护机制：

- **保护区**：代码块、行内代码、URL、邮箱、front matter 不判 `safe`；**引号内一律降为 `review`**——那是别人的话。
- **豁免条件只在命中附近 ±40 字生效**。用全文关键词放宽，一处"流程"就能放过整篇的"首先/其次"。

## 编辑范围（先定边界，再动手）

| 范围 | 边界 | 场景 |
|---|---|---|
| `in-place` | 不删句、不并句、不重排，只在句内改 | 合同、合规文本、已审批文件 |
| `bounded`（默认） | 不删整句、不并句、不重排；纯空句列"建议删除（待确认）" | 周报、方案、对客户邮件 |
| `structural` | 可删、并、重排，保留有效信息 | 自有博客、公众号、内部草稿 |

力度只调强度，不改范围。用户说"改狠一点"不等于授权重排结构。

## 校准读数（2026-12-14，语料在 `assets/eval/`）

| 样本 | 性质 | 总命中 | safe | suggest | review |
|---|---|---:|---:|---:|---:|
| human_work_note.md | 人写工作记录 | 0 | 0 | 0 | 0 |
| human_backying.md | 公版散文（1925） | 2 | 0 | 0 | 2 |
| human_sample_author.md | 人写的项目说明 | 9 | 0 | 0 | 9 |
| sample_after.md | 人写改写样本 | 1 | 0 | 0 | 1 |
| sample_before.md | 典型 AI 稿 | 12 | 3 | 8 | 1 |
| ai_proposal.md | 典型 AI 方案稿 | 13 | 5 | 7 | 1 |

人写样本 `safe`/`suggest` 命中为 0；那 9 处 `review` 全部落在引号内（该文档正在**讨论**这些词），被保护机制降档。样本量小，这组数字只支持"不会大面积误伤"，**不支持"能识别 AI"**。

## 与检测器的关系

不判断作者身份，不输出"AI 概率"，不针对任何检测器调参。

这不是免责声明，是数学约束：任何检测器的 TPR−FPR 之差不超过人机两个分布的全变差距离（TV），似然比检验可取到上界。检测存在天花板，超过它的判定必然是错的。详见 [`docs/methodology.md`](docs/methodology.md)。

## 方法论依据

指标口径、阈值取向和伦理边界来自一份 32 篇文献的调研（2023–2026，含 ICML / NeurIPS / ICLR / ACL / EMNLP / TMLR / Nature 与中文评测）：

- [`docs/methodology.md`](docs/methodology.md)：工程摘要，含三层证据、七个杠杆、代价、中文特殊性
- [`docs/ai-flavor-metrics-report.pdf`](docs/ai-flavor-metrics-report.pdf)：原文，1.2 万字

一句话：**AI 味是分布太窄，去 AI 味是把分布重新拉开；检测是在测量这两条分布还有多近。**

## 文件结构

```
SKILL.md                        技能主文件：任务形态、编辑范围、四层模型、九条动作、质量闸门
scripts/diagnose.py             分布诊断（L1–L3 统计），Markdown / JSON
scripts/lint_patterns.py        模式定位，三档处置，只报不改，可做门禁
scripts/check_preserved.py      事实与专名保留核对
references/rubric.md            指标口径、参考带、L4 评分、误改率验收
references/zh-patterns.md       中文模式清单 31 条：该改 / 更该留 / 档位
references/rewrite-playbook.md  编辑范围矩阵 + 九条动作与示例
references/research-notes.md    证据摘要与边界
docs/                           方法论依据
assets/eval/                    人写 / AI 双向对照语料（回归用）
```

## 局限

- 规则只能覆盖可模式化的表层表达。四字排比用顿号还是逗号连接，正则分不清，逗号版只给 `review`。
- 校准语料仅 6 份、单一体裁，读数只支持"不会大面积误伤"。
- 英文规则只有 6 条，英文场景以 `diagnose.py` 的统计为主。
- L4（具体性、立场、例子、冗余、收束）永远靠人读，脚本不碰这一层。
- 命中数不是质量分，不必追求降到 0。

## 许可

MIT，见 [LICENSE](LICENSE)。变更记录见 [CHANGELOG.md](CHANGELOG.md)。
