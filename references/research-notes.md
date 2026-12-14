# 方法与证据边界

这份技能不是凭空写的规则集。它来自一次 32 篇文献的调研（2023–2026，含 ICML/NeurIPS/ICLR/ACL/EMNLP/TMLR/Nature 与中文评测）。这里只留与工程实现有关的结论；长版见 `docs/methodology.md` 与 `docs/ai-flavor-metrics-report.pdf`。

## 五个可用结论

1. **AI 味是分布窄化，不是词表。** 高概率路径让句长、词汇、话语结构都向均值收缩；单换同义词只能动最表层。[1][2][4]
2. **检测器在同分布内很强，改写后就塌。** DetectGPT 把 GPT-NeoX 假新闻 AUROC 从 0.81 提到 0.95；DIPPER 改写后检出率从 70.3% 掉到 4.6%。[1][6] 这说明检测器学的是生成痕迹，不是作者身份。
3. **语义空间更稳，但依赖嵌入与分词。** 人类文本内在维度：字母语言约 9、中文约 7；AI 平均低约 1.5。ProSSD/HLD/ASK-NN 把检测变成两样本分布检验。[5][12][13][14]
4. **有效修复在分布层，不在同义词层。** 句长 burstiness、词汇尾部、话语模板、具体性与立场，是比“换词”更稳的杠杆；对抗改写/DPO 更强，但代价高、可迁移性差。[6][11][17][19][20]
5. **评测必须报低 FPR 下的 TPR，并做校准。** AUC 会骗人；教育场景里 AUC 1.000 仍可能误判大量人类文本；非母语写作者被误判的比例可以超过 50%。[7][8][22][23]

## 关键数字（仅作方向感，不可横比）

| 方法/实验 | 数字 | 出处 |
|---|---|---|
| DetectGPT（GPT-NeoX 假新闻） | AUROC 0.81 → 0.95 | [1] |
| Fast-DetectGPT | 相对提升约 75%，速度快 340× | [2] |
| Binoculars | 0.01% FPR 下检出率 >90% | [3] |
| DIPPER 改写后 DetectGPT | 70.3% → 4.6%（固定 1% FPR） | [6] |
| DAMAGE 审计 GPTZero | 99.73% → 60.04% | [18] |
| DAMAGE 审计 Binoculars | 94.15% → 28.23% | [18] |
| SynthID-Text 改写后 | TPR 66.5% → 1.5% | [10] |
| 内在维度 ID | 人类 ≈9（英）/≈7（中）；AI 低 ≈1.5 | [5] |
| NormDetect（RAID） | 0.1% FPR 下召回 55.5% | [15] |
| 中文 NLPCC 2025 评测 | 最好 F1 ≈94.94 | [24] |

## 对技能实现的启示

- **不做单一“AI 概率”。** 研究里没有任何一个表层指标能单独定作者身份；技能只输出分层信号与置信度。
- **L4 必须人工。** 具体性、立场、例子、冗余、收束，脚本测不了；这些恰恰是“像人”的核心。
- **阈值必须按体裁校准。** 学术文本的 CV 天然低、模板词天然多；新闻短句多；社媒碎片化。脚本给的是通用说明文的参考带，不是普适常数。
- **改前/改后要配对比较。** 同一作者、同一体裁的 baseline 比绝对阈值可靠。
- **事实保留是硬约束。** 改写可以动分布，不能动数字、引文、限定条件；`check_preserved.py` 是最后一道闸。

## 证据边界

- 2026 年的部分工作还是预印本，未经同行评审；结论可能修订。
- 不同论文的阈值、数据集、文本集、任务定义不同，数字不可直接横向比较。
- 表层统计是**弱代理**：它能分诊“分布是否偏窄”，不能证明“这是 AI 写的”。
- 语义内在维度依赖嵌入模型、分词、文本长度；中文尤其受分词影响。
- 检测器对非母语写作者、翻译文本、混合语言有系统性偏差；不要把检测分数当纪律处分的唯一证据。
- 本技能不提供规避检测的操作指南；它面向风格修复与作者性重建。

## 关键参考文献（节选）

1. Mitchell, E., et al. (2023). DetectGPT: Zero-Shot Machine-Generated Text Detection using Probability Curvature. ICML.
2. Bao, G., et al. (2024). Fast-DetectGPT: Efficient Zero-Shot Detection of Machine-Generated Text via Conditional Probability Curvature. ICLR.
3. Hans, A., et al. (2024). Spotting LLMs With Binoculars: Zero-Shot Detection of Machine-Generated Text. ICML.
4. Gehrmann, S., et al. (2019). GLTR: Statistical Detection and Visualization of Generated Text. ACL Demo.
5. Tulchinskii, E., et al. (2023). Intrinsic Dimension Estimation for Robust Detection of AI-Generated Texts. NeurIPS.
6. Krishna, K., et al. (2023). Paraphrasing evades detectors of AI-generated text, but retrieval is an effective defense. NeurIPS.
7. Sadasivan, V. S., et al. (2023). Can AI-Generated Text be Reliably Detected? TMLR.
8. Chakraborty, S., et al. (2024). On the Possibilities of AI-Generated Text Detection: A Sample Complexity Analysis. ICML.
9. Kirchenbauer, J., et al. (2023). A Watermark for Large Language Models. ICML.
10. Dathathri, S., et al. (2024). Scalable watermarking for identifying large language model outputs. Nature.
11. Wu, J., et al. (2025). A Survey on LLM-Generated Text Detection. Computational Linguistics.
12. Guo, R., et al. (2026). HLD: Approximate Hierarchical Linguistic Distribution Modeling for LLM-Generated Text Detection. ICLR.
13. ProSSD: Verifiable LLM-Generated Text Detection via Projected Semantic-Structural Distributions. ACL 2026.
14. Zakharov, S., et al. (2026). ASK-NN: An Asymmetric Nearest-Neighbor Test that detects Distribution Drifts in Natural Language. arXiv.
15. Cui, H., et al. (2026). NormDetect: Anchored Calibration for Low-False-Positive Detection of Machine-Generated Web Text. arXiv.
16. Yu, X., et al. (2026). Formatting and Surface Feature Confounds in AI Text Detection: A Clever Hans Effect. EMNLP Findings.
17. Lanzo, V., & Dico Angelo (2026). Can Prompting Reliably Close the Sentence-Length Dispersion Gap? NeurIPS 2026 Workshop.
18. Masrour, F., et al. (2025). DAMAGE: Detecting Adversarially Modified AI Generated Text. COLING.
19. Cheng, Z., et al. (2025). Adversarial Paraphrasing: A Universal Attack for Humanizing AI-Generated Text. NeurIPS.
20. David, A., & Gervais, M. (2025). AuthorMist: Evading AI Text Detectors with Reinforcement Learning.
21. Nicks, C., et al. (2024). Language Model Detectors Are Easily Optimized Against. ICLR.
22. Liang, W., et al. (2023). GPT Detectors Are Biased Against Non-Native English Writers. Patterns.
23. Weber-Wulff, D., et al. (2023). Testing of Detection Tools for AI-Generated Text. International Journal for Educational Integrity.
24. EnsemJudge: Enhancing Reliability in Chinese LLM-Generated Text Detection through Diverse Model Ensembles. NLPCC 2025.
25. LOW-COST-AI-DETECTOR: An Efficient and Cost-Effective LLM-Generated Chinese Text Detection Model for NLPCC2025 Shared Task 1. NLPCC 2025.
26. MASH: Evading Black-Box AI-Generated Text Detectors via Style Humanization. (2026).
27. Indistinguishable by Design: On the Impossibility of AI Text Detection Without Generator Cooperation. (2026).
28. 简圣宇. 智能写作的“AI 味”问题. 中国社会科学网, 2026-07-03.
29. Epaphras, E., & Menzi, F. (2026). Evaluating the Effectiveness of AI Text Humanising Tools. International Journal of Advanced Research.
30. AI 味儿，到底是什么味儿？专家：它输出了太多“正确的废话”. 羊城晚报, 2024.
31. Goh, K.-I., & Barabási, A.-L. (2008). Burstiness and memory in complex systems. EPL, 81, 48002.
32. Gretton, A., et al. (2012). A Kernel Two-Sample Test. JMLR, 13, 723–773.
