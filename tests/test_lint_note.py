from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from formal_save_helpers import formal_save_args, reviewed_insert_fields, tagged

import lint_note
from localization import note_schema
from lint_note import (
    core_info_structure_issues,
    figure_structure_issues,
    figure_structure_passes,
    find_missing_sections,
    front_matter_order_warnings,
    has_figure_marker,
    inspect_note_plan,
    inspect_figure_callouts,
    inspect_reference_hygiene,
    inspect_substantive_content,
    math_render_issues,
    mechanical_translation_artifact_issues,
    mixed_language_issues,
    strip_frontmatter,
    suspicious_code_formatted_math,
    suspicious_mid_sentence_linebreaks,
)


MY_NOTES_GUIDANCE = note_schema("zh-CN")["my_notes_guidance"]


@pytest.fixture(autouse=True)
def _method_note_structure():
    """Module-level lint helpers read the configured language and paper type."""
    lint_note.configure_output_language("zh-CN")
    lint_note.configure_paper_type("method")
    yield
    lint_note.configure_output_language("zh-CN")


def _type_fields() -> dict:
    """Plan fields added with the type-specific note body (the storyline rides along)."""
    return {
        "storyline": _valid_plan_payload()["storyline"],
        "positioning": "technique",
        "survey_mode": "",
        "secondary_type": "",
        "secondary_host_section": "",
        "core_answers": _method_core_answers(),
        "workflow": [_method_workflow()],
    }


def _valid_note_text() -> str:
    return """---
tags:
  - papers/机器学习
aliases:
  - "Paper"
date: 2024
paper_type: method
methods: [tool-state tracking]
datasets: []
tasks: [multi-hop question answering]
read_date: 2026-11-06
---

# Paper

## 核心信息

- 标题: Paper
- 发表时间: 2024
- DOI: 10.1234/example

## 原文摘要翻译

论文围绕长链路推理中的错误传播问题，提出一种把检索证据、工具调用状态和最终答案联合建模的框架，并报告了主要实验结论。

## 创新点

- 论文把检索证据选择和工具调用规划放在同一个状态转移过程里建模，使错误证据不会在后续步骤中被默认当成可靠输入。
- 论文设计了失败调用回溯机制，显式记录每一步工具返回的置信度和异常类型，从而让最终答案能区分证据不足和模型推理错误。

## 一句话总结

这篇论文用可审计的工具调用状态机降低长链路问答中的错误累积。

## 背景与问题

论文关注多步问答系统在检索证据不完整、工具调用失败和中间状态被误用时，如何保持最终答案的可追溯性与可靠性。

## 现有方法的局限

已有的只看答案的方法无法区分证据不足和推理错误，失败的工具调用也不会留下可检查的记录。

## 核心思路与挑战

核心思路是把每一步工具调用写进可审计的状态机；难点在于失败调用的置信度和异常类型需要在后续步骤中被显式消费。

## 方法

### 方法流程

证据筛选 → 工具规划 → 答案生成

| 步骤 | 输入 | 做什么 | 输出 | 本文新做法 |
| --- | --- | --- | --- | --- |
| 证据筛选 | 问题与候选证据 | 过滤低置信证据 | 证据集合 | 否 |
| 工具规划 | 证据集合与状态日志 | 选择下一步调用 | 调用记录 | 是 |
| 答案生成 | 状态日志 | 结合日志输出结论 | 可追溯答案 | 是 |

> [!figure] 图一 方法概览
> 建议位置：方法
> 放置原因：帮助理解整体过程。
> 当前状态：保留占位；未找到高置信度整图。

## 实验证据

在三个多步问答数据集上，方法把答案准确率从 71.2% 提升到 78.5%，并将不可追溯错误比例从 18% 降到 9%。

## 深度分析

这项工作的关键价值不只是提升最终分数，而是把失败工具调用从隐藏中间状态变成可检查证据，因此适合需要审计链路的知识密集型问答。

## 局限

论文主要在英文问答数据上验证，工具集合也集中在检索和计算两类，尚未证明该状态机能稳定覆盖多模态工具或高延迟外部服务。

## 阅读收获

### 可迁移

- 失败回溯机制可以迁移到论文精读流程：把证据缺失和模型总结不足记录成两类不同的状态，前提是每一步都有可判定的返回结果。

### 下一步

- 怀疑状态机在高延迟外部服务下会失效，可以在注入超时的环境里复跑主实验来检验。

## 关联

### 库内笔记

库里暂无相关笔记

### 关键前置文献

- Smith et al. 2024. Auditable Tool Use for Multi-hop Question Answering（基线）
- Yao et al. 2023. ReAct: Synergizing Reasoning and Acting in Language Models（方法来源）
- Schick et al. 2023. Toolformer: Language Models Can Teach Themselves to Use Tools（方法来源）

## 我的笔记

""" + MY_NOTES_GUIDANCE + "\n"


def _valid_plan_payload() -> dict:
    return {
        "output_language": "zh-CN",
        "paper_type": "method",
        "paper_type_rationale": "The paper proposes a model mechanism and evaluates it experimentally.",
        "positioning": "technique",
        "survey_mode": "",
        "secondary_type": "",
        "secondary_host_section": "",
        "core_answers": _method_core_answers(),
        "workflow": [_method_workflow()],
        "storyline": "多步问答在工具失败后会悄悄累积错误。作者把每次工具调用写进可审计的状态机。消融显示收益来自状态日志而不是额外重试。所以这条思路适合需要审计链路的问答系统。",
        "dominant_domain": "reasoning",
        "must_cover": ["方法"],
        "key_numbers": ["78.5"],
        "real_comparisons": ["baseline"],
        "central_claims": [
            {
                "claim": "The method improves traceability.",
                "supporting_evidence": [{"section_id": "sec:method"}],
                "what_it_actually_proves": "The described mechanism records tool states.",
                "what_it_does_not_prove": "It does not prove production robustness.",
            }
        ],
        "claim_boundaries": ["The evidence is limited to the reported workflow."],
        "negative_or_limiting_results": ["The paper does not report multi-service failures."],
        "mechanism_result_map": ["The failure-state mechanism explains lower unrecoverable errors."],
        "comparative_positioning": ["The method is compared against answer-only baselines."],
        "reuse_takeaways": ["Track tool failure state explicitly so later steps can tell missing evidence apart."],
        "followup_questions": ["Check whether the mechanism survives missing tool outputs under injected timeouts."],
        "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
        "connections": [],
        "section_plan": [{"section": "方法", "evidence_sources": [{"section_id": "sec:method"}]}],
    }


def _method_core_answers() -> dict:
    answers = {
        qid: {"answer": f"Answer for {qid}.", "evidence_refs": [{"section_id": "sec:method"}]}
        for qid in ("method.problem", "method.prior_gaps", "method.key_idea", "method.claim_evidence", "method.boundary_cost")
    }
    answers["method.comparison"] = {"not_reported": True, "reason": "The paper reports a single run without error bars."}
    return answers


def _method_workflow() -> dict:
    steps = [("证据筛选", "问题与候选证据", "过滤低置信证据", "证据集合", False),
             ("工具规划", "证据集合与状态日志", "选择下一步调用", "调用记录", True),
             ("答案生成", "状态日志", "结合日志输出结论", "可追溯答案", True)]
    return {"name": "推理", "steps": [
        {"step": step, "input": inp, "operation": op, "output": out, "novel": novel}
        for step, inp, op, out, novel in steps
    ]}


def _source_manifest_path(tmp_path: Path) -> Path:
    path = tmp_path / "source_manifest.json"
    path.write_text(
        json.dumps({"status": "ok", "source_sha256": "a" * 64}),
        encoding="utf-8",
    )
    return path


def test_reference_hygiene_allows_images_doi_arxiv_and_urls() -> None:
    note = (
        _valid_note_text()
        + "\n![Figure 1](images/page_001_fig_figure_1.png)\n"
        + "*论文原图编号：Fig. 1。方法示意图。*\n"
        + "\n- arXiv: 2401.00001\n"
        + "- Project: https://example.org/papers/demo\n"
    )

    assert inspect_reference_hygiene(note) == []


def test_reference_hygiene_gate_flags_runtime_artifact_references(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    plan_path = tmp_path / "Paper.plan.json"
    note_path.write_text(
        _valid_note_text().replace(
            "- Smith et al. 2024. Auditable Tool Use for Multi-hop Question Answering（基线）",
            "- LLaMA source: /private/tmp/dpn-test-runs/candidate/artifacts/llama_source_manifest.json（基线）",
        ),
        encoding="utf-8",
    )
    plan_path.write_text(json.dumps(_valid_plan_payload()), encoding="utf-8")

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--input",
            str(note_path),
            "--plan-file",
            str(plan_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert payload["passes_reference_hygiene_gate"] is False
    assert "runtime_artifact_references_present" in payload["warnings"]
    assert payload["reference_hygiene_issues"]
    assert payload["reference_hygiene_issues"][0]["reason"] == "runtime_artifact_reference"
    assert "llama_source_manifest.json" in payload["reference_hygiene_issues"][0]["match"]


def test_figure_callout_requires_status_line() -> None:
    note = """# Title

## 核心信息

> [!figure] Fig. 1 方法图
> 建议位置：方法主线
> 放置原因：帮助理解整体流程。
"""
    warnings = inspect_figure_callouts(note)
    assert "figure_callout_missing_status" in warnings


def test_legacy_placeholder_block_is_flagged() -> None:
    note = """# Title

[FIGURE_PLACEHOLDER]
id: Fig.1
[/FIGURE_PLACEHOLDER]
"""
    warnings = inspect_figure_callouts(note)
    assert "legacy_figure_placeholder_block_used" in warnings


def test_figure_bucket_heading_is_figure_structure_issue() -> None:
    note = """# Title

## 深度分析

### 剩余图表占位

> [!figure] Fig. 6 补充图
> 建议位置：深度分析
> 放置原因：帮助理解补充材料。
> 当前状态：保留占位；未找到高置信度整图。
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "figure_placeholder_bucket_heading" for issue in issues)
    assert figure_structure_passes(note) is False


def test_figure_callout_target_section_mismatch_is_flagged() -> None:
    note = """# Title

## 深度分析

> [!figure] Fig. 1 问题边界图
> 建议位置：背景与问题
> 放置原因：帮助定义问题边界。
> 当前状态：保留占位；未找到高置信度整图。
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "figure_callout_placement_mismatch" for issue in issues)


def test_figure_callout_inside_declared_section_passes() -> None:
    note = """# Title

## 方法

### 方法流程

> [!figure] Fig. 2 总体流程
> 建议位置：方法
> 放置原因：帮助理解执行链。
> 当前状态：保留占位；未找到高置信度整图。

> [!figure] Fig. 3 机制细节
> 建议位置：机制流程
> 放置原因：帮助理解执行链细节。
> 当前状态：保留占位；未找到高置信度整图。
"""
    assert figure_structure_issues(note) == []
    assert figure_structure_passes(note) is True


def test_figure_callout_with_inserted_image_status_fails_figure_structure_gate() -> None:
    note = """# Title

## 方法主线

> [!figure] Fig. 2 总体流程
> 建议位置：方法主线
> 放置原因：帮助理解执行链。
> 当前状态：已替换为真实图片；当前插入的是论文原图的局部面板。
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "inserted_figure_redundant_callout" for issue in issues)
    assert figure_structure_passes(note) is False


def test_dqn_style_callout_plus_embed_fails_figure_structure_gate() -> None:
    note = """# Title

## 方法主线

> [!figure] Fig. 1 Agent-environment loop
> 建议位置：方法主线
> 放置原因：帮助理解强化学习交互闭环。
> 当前状态：已复制到 images/figure_1.png，并插入为真实图片。
![[Research/Papers/DQN/images/figure_1.png]]
*论文原图编号：Fig. 1。Agent-environment loop。*
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "inserted_figure_redundant_callout" for issue in issues)
    assert figure_structure_passes(note) is False


def test_non_figure_remaining_heading_is_not_flagged() -> None:
    note = """# Title

## 深度分析

### 剩余问题

这里讨论论文还没有回答的问题。
"""
    assert figure_structure_issues(note) == []


def test_figure_callout_missing_location_fails_figure_structure_gate() -> None:
    note = """# Title

## 方法主线

> [!figure] Fig. 1 方法图
> 放置原因：帮助理解整体流程。
> 当前状态：保留占位；未找到高置信度整图。
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "figure_callout_missing_location" for issue in issues)
    assert figure_structure_passes(note) is False


def test_figure_callout_missing_title_fails_figure_structure_gate() -> None:
    note = """# Title

## 方法主线

> [!figure]
> 建议位置：方法主线
> 放置原因：帮助理解整体流程。
> 当前状态：保留占位；未找到高置信度整图。
"""
    warnings = inspect_figure_callouts(note)
    issues = figure_structure_issues(note)
    assert "figure_callout_missing_title" in warnings
    assert any(issue["reason"] == "figure_callout_missing_title" for issue in issues)
    assert figure_structure_passes(note) is False


def test_nonstandard_bracket_figure_placeholder_fails_figure_structure_gate() -> None:
    note = """# Title

## 研究问题

[图表占位 | Fig. 1] 论文给出的整体任务示意图。
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "nonstandard_figure_placeholder_format" for issue in issues)
    assert figure_structure_passes(note) is False


def test_nonstandard_colon_and_english_figure_placeholders_fail_gate() -> None:
    note = """# Title

## 关键结果

图表占位：Table 2 跨数据集结果。

Figure Placeholder | Fig. 3 reasoning example.
"""
    issues = figure_structure_issues(note)
    assert len([issue for issue in issues if issue["reason"] == "nonstandard_figure_placeholder_format"]) == 2
    assert figure_structure_passes(note) is False


def test_image_embed_without_italic_caption_fails_figure_structure_gate() -> None:
    note = """# Title

## 方法主线

![Fig. 2 Architecture](images/page_005_fig_figure_2.png)
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "inserted_figure_missing_caption" for issue in issues)
    assert figure_structure_passes(note) is False


def test_flashattention_style_embed_with_italic_caption_passes() -> None:
    note = """# Title

## 方法主线

![[Research/Papers/FlashAttention/images/page_005_fig_figure_2.png]]
*论文原图编号：Fig. 2。FlashAttention 的分块计算流程图。这里插入是因为它最能帮助理解方法主线。*
"""
    assert figure_structure_issues(note) == []
    assert figure_structure_passes(note) is True
    assert has_figure_marker(note) is True


def test_usable_candidate_soft_placeholder_reasons_fail_figure_structure_gate() -> None:
    statuses = [
        "图像裁剪可读，但最终笔记采用占位以保持轻量。",
        "图像匹配度高，但最终笔记不插入真实图片。",
        "表格裁剪清晰，但正文已摘录核心数值。",
        "虽然有可用候选图，但表格内容在正文中更适合直接转写关键数值。",
        "已人工查看，裁剪清晰且图号匹配；但 Fig. 1 已承担主流程说明，因此作为低优先级补充图保留占位。",
        "已人工查看，图像清晰且图号匹配；由于它服务于辅助集说明，而非主结论，因此作为低优先级补充图保留占位。",
    ]
    for status in statuses:
        note = f"""# Title

## 方法主线

> [!figure] Fig. 2 候选图
> 建议位置：方法主线
> 放置原因：帮助理解执行链。
> 当前状态：{status}
"""
        issues = figure_structure_issues(note)
        assert any(issue["reason"] == "usable_candidate_unresolved_decision" for issue in issues)
        assert figure_structure_passes(note) is False


def test_usable_candidate_visual_defect_placeholder_reason_passes() -> None:
    note = """# Title

## 方法

> [!figure] Table 5 评测表
> 建议位置：方法
> 放置原因：帮助理解评测协议。
> 当前状态：候选裁剪可用，但混入相邻 Table 6。
"""
    assert figure_structure_issues(note) == []
    assert figure_structure_passes(note) is True


def test_usable_candidate_lower_priority_placeholder_reason_fails() -> None:
    note = """# Title

## 方法主线

> [!figure] Fig. 3 补充机制图
> 建议位置：方法主线
> 放置原因：帮助理解补充机制。
> 当前状态：候选裁剪可用；已插入 Figure 2 作为同一机制更核心图，因此本图低优先级。
"""
    issues = figure_structure_issues(note)
    assert any(issue["reason"] == "usable_candidate_unresolved_decision" for issue in issues)
    assert figure_structure_passes(note) is False


def test_usable_candidate_materialization_blocked_reason_passes() -> None:
    note = """# Title

## 方法

> [!figure] Fig. 4 工具链图
> 建议位置：方法
> 放置原因：帮助理解工具链。
> 当前状态：候选可用但 materialize_figure_asset.py 复制失败/权限不足。
"""
    assert figure_structure_issues(note) == []
    assert figure_structure_passes(note) is True


def test_missing_asset_must_not_be_reported_as_materialization_blocked() -> None:
    note = """# Title

## 方法主线

> [!figure] Fig. 4 系统图
> 建议位置：方法主线
> 放置原因：帮助理解整体执行链。
> 当前状态：保留占位：对应图像资产缺失导致 materialize_figure_asset.py 复制 blocked；保留结构占位用于回查原图。
"""
    issues = figure_structure_issues(note)
    assert any(
        issue["reason"] == "missing_asset_misreported_as_materialization_blocked"
        for issue in issues
    )
    assert figure_structure_passes(note) is False


def test_chinese_placeholder_policy_prose_is_not_flagged_as_nonstandard_placeholder() -> None:
    note = """# Title

## 深度分析

这里讨论图表占位策略为什么不能替代正文分析。
"""
    assert figure_structure_issues(note) == []


def test_mechanical_translation_detector_flags_figure_title_artifacts() -> None:
    note = "> [!figure] Figure 7 Storing the KV缓存 of two requests at the same time in vLLM"

    issues = mechanical_translation_artifact_issues(note)

    assert len(issues) == 1
    assert issues[0]["artifact"]


def test_mechanical_translation_detector_flags_metadata_artifacts() -> None:
    note = "- 机构: UC Berkeley, Stanford University, In相关 Researcher, UC San Diego"

    issues = mechanical_translation_artifact_issues(note)

    assert len(issues) == 1
    assert issues[0]["line_number"] == 1


def test_mechanical_translation_detector_accepts_stable_proper_nouns() -> None:
    note = "> [!figure] Fig. 2 Overview of the training pipeline，训练流程概览。"

    assert mechanical_translation_artifact_issues(note) == []


def test_mixed_language_detector_flags_prose_line() -> None:
    note = "这篇论文 uses a model and the result is better than baseline in several settings."
    issues = mixed_language_issues(note)
    assert len(issues) == 1


def test_mixed_language_detector_exempts_figure_status_lines() -> None:
    note = "> 当前状态：保留占位；当前提取结果只拿到 partial crop，无法稳定恢复。"
    issues = mixed_language_issues(note)
    assert issues == []


def test_mixed_language_detector_exempts_figure_callout_title_only() -> None:
    note = "> [!figure] Fig. 2 Overview of the training pipeline，训练流程概览。"
    issues = mixed_language_issues(note)
    assert issues == []


def test_mixed_language_detector_flags_ordinary_blockquote_prose() -> None:
    note = "> 这段解释 uses a model and the result is better than baseline in experiments."
    issues = mixed_language_issues(note)
    assert len(issues) == 1


def test_mixed_language_detector_exempts_core_info_section() -> None:
    note = """## 核心信息

- 标题：
`AffectGPT: A New Dataset, Model, and Benchmark for Emotion Understanding with Multimodal Large Language Models`
- 作者：
Zheng Lian, Haoyu Chen, Lan Chen
- 机构：
Institute of Automation, Chinese Academy of Sciences
"""
    issues = mixed_language_issues(note)
    assert issues == []


def test_mixed_language_detector_exempts_core_info_wrapped_value_lines() -> None:
    note = """## 核心信息

- 作者：
Zheng Lian, Haoyu Chen, Lan Chen, Haiyang Sun
and additional collaborators from multiple institutions
"""
    issues = mixed_language_issues(note)
    assert issues == []


def test_mixed_language_detector_flags_summary_section_when_mixed() -> None:
    note = """## 原文摘要翻译

这篇论文 uses a multimodal framework and achieves strong performance.
"""
    issues = mixed_language_issues(note)
    assert len(issues) == 1


def test_mixed_language_detector_ignores_inline_math() -> None:
    note = r"注意力计算为 $\mathrm{softmax}(QK^T/\sqrt{d})V$，其中 KV cache 会随序列长度增长。"

    assert mixed_language_issues(note) == []


def test_mixed_language_detector_ignores_backticked_proper_nouns() -> None:
    note = "作者在 `MMLU`、`GSM8K`、`HumanEval`、`MATH`、`BBH`、`ARC-C` 和 `LLaMA-2-7B` 上评测。"

    assert mixed_language_issues(note) == []


def test_mixed_language_detector_counts_bare_proper_noun_lists() -> None:
    note = "作者在 MMLU、GSM8K、HumanEval、MATH、BBH、ARC-C 和 LLaMA-2-7B 上做了评测。"

    issues = mixed_language_issues(note)

    assert len(issues) == 1
    assert issues[0]["signal"] == "scattered_english_words"


def test_mixed_language_detector_flags_scattered_english_words() -> None:
    note = "下游 consumption 前要 fail closed；fetch 使用了 stale 或 wrong identity 时直接停止。"

    issues = mixed_language_issues(note)

    assert len(issues) == 1
    assert issues[0]["english_words"] == [
        "consumption", "fail", "closed", "fetch", "stale", "wrong", "identity",
    ]


def test_mixed_language_detector_ignores_wikilinks_and_citations() -> None:
    note = "这沿用了 [[Segment Anything in the Wild]] 的评测 (Kirillov et al., 2023) [12, 13]。"

    assert mixed_language_issues(note) == []


def test_mixed_language_detector_ignores_fenced_code() -> None:
    note = "```python\nx = encoder(x)  # 计算 the output of the encoder layer\n```"

    assert mixed_language_issues(note) == []


def test_mixed_language_detector_reports_the_english_run() -> None:
    note = "我们发现 the model is used to predict the mask，这是一处翻译残留。"

    issues = mixed_language_issues(note)

    assert len(issues) == 1
    assert issues[0]["signal"] == "english_clause"
    assert issues[0]["english_run"] == "the model is used to predict the mask"


def test_mixed_language_detector_flags_clause_hidden_in_backticks() -> None:
    note = "作者认为 `the model is used to predict the mask` 是关键。"

    issues = mixed_language_issues(note)

    assert len(issues) == 1
    assert issues[0]["english_run"] == "the model is used to predict the mask"


def test_mixed_language_detector_flags_clause_around_inline_math() -> None:
    note = r"其中 the loss $\mathcal{L}$ is minimized over the training set，这一点很重要。"

    issues = mixed_language_issues(note)

    assert len(issues) == 1
    assert issues[0]["english_run"] == "the loss is minimized over the training set"


def test_mid_sentence_linebreak_detector_flags_pdf_style_wrapping() -> None:
    note = "这篇论文最重要的贡献在于，\n它重新定义了视觉自回归的预测顺序。"
    issues = suspicious_mid_sentence_linebreaks(note)
    assert len(issues) == 1


def test_mid_sentence_linebreak_detector_ignores_real_paragraph_breaks() -> None:
    note = "这篇论文最重要的贡献在于重新定义了视觉自回归的预测顺序。\n\n## 方法主线"
    issues = suspicious_mid_sentence_linebreaks(note)
    assert issues == []


def test_code_formatted_math_detector_flags_inline_code_formula() -> None:
    note = "核心分解可以写成 `p(r_1, r_2)=\\prod_k p(r_k | r_{<k})`。"
    issues = suspicious_code_formatted_math(note)
    assert len(issues) == 1


def test_code_formatted_math_detector_flags_fenced_formula_block() -> None:
    note = """```
L = x + y
```"""
    issues = suspicious_code_formatted_math(note)
    assert len(issues) == 1


def test_math_render_detector_flags_double_escaped_tex_command() -> None:
    note = """## 方法主线

$$
\\\\tau = \\\\exp(x)
$$
"""
    issues = math_render_issues(note)
    assert any(issue["reason"] == "double_escaped_tex_command" for issue in issues)


def test_math_render_detector_flags_invalid_frac_arguments() -> None:
    note = r"""$$
\mathrm{Precision} =
\frac{a}
\left|b\right|}
$$
"""
    issues = math_render_issues(note)
    assert any(issue["reason"] == "invalid_frac_arguments" for issue in issues)


def test_math_render_detector_flags_environment_mismatch() -> None:
    note = r"""$$
\begin{cases}
a
$$
"""
    issues = math_render_issues(note)
    assert any(issue["reason"] == "environment_mismatch" for issue in issues)


def test_math_render_detector_flags_left_right_mismatch() -> None:
    note = r"""$$
\left| x + y
$$
"""
    issues = math_render_issues(note)
    assert any(issue["reason"] == "left_right_mismatch" for issue in issues)


def test_math_render_detector_flags_unbalanced_braces() -> None:
    note = r"""$$
\bar{R_t
$$
"""
    issues = math_render_issues(note)
    assert any(issue["reason"] == "unbalanced_braces" for issue in issues)


def test_math_render_detector_accepts_valid_cases_formula() -> None:
    note = r"""$$
\tau =
\begin{cases}
1, & \bar R_t^{(c)} \ge \bar R_t^{(w)} \\
\exp(\bar R_t^{(c)} - \bar R_t^{(w)}), & \bar R_t^{(c)} < \bar R_t^{(w)}
\end{cases}
$$
"""
    issues = math_render_issues(note)
    assert issues == []


def test_find_missing_sections_requires_innovation_section() -> None:
    note = """# Title

## 核心信息

## 原文摘要翻译

## 一句话总结

## 研究问题

## 数据与任务定义

## 方法主线

## 关键结果

## 深度分析

## 局限

## 我的笔记

## 引用
"""
    missing = find_missing_sections(note)
    assert "创新点" in missing


def test_substantive_gate_passes_specific_note() -> None:
    issues = inspect_substantive_content(_valid_note_text())

    assert issues == []


def test_substantive_gate_rejects_empty_shell_innovation() -> None:
    note = _valid_note_text().replace(
        "- 论文把检索证据选择和工具调用规划放在同一个状态转移过程里建模，使错误证据不会在后续步骤中被默认当成可靠输入。\n"
        "- 论文设计了失败调用回溯机制，显式记录每一步工具返回的置信度和异常类型，从而让最终答案能区分证据不足和模型推理错误。",
        "本文提出一种新方法，具有创新性。",
    )

    issues = inspect_substantive_content(note)

    assert any(issue["reason"] == "innovation_empty_shell" for issue in issues)
    assert any(issue["severity"] == "error" for issue in issues)


def test_substantive_gate_warns_single_specific_innovation() -> None:
    note = _valid_note_text().replace(
        "- 论文把检索证据选择和工具调用规划放在同一个状态转移过程里建模，使错误证据不会在后续步骤中被默认当成可靠输入。\n"
        "- 论文设计了失败调用回溯机制，显式记录每一步工具返回的置信度和异常类型，从而让最终答案能区分证据不足和模型推理错误。",
        "- 论文把检索证据选择和工具调用规划放在同一个状态转移过程里建模，使错误证据不会在后续步骤中被默认当成可靠输入。",
    )

    issues = inspect_substantive_content(note)

    assert any(issue["reason"] == "innovation_too_few_specific_points" for issue in issues)
    assert all(issue["severity"] != "error" for issue in issues)


def test_substantive_gate_rejects_generic_key_results() -> None:
    note = _valid_note_text().replace(
        "在三个多步问答数据集上，方法把答案准确率从 71.2% 提升到 78.5%，并将不可追溯错误比例从 18% 降到 9%。",
        "实验结果表明方法有效。",
    )

    issues = inspect_substantive_content(note)

    assert any(issue["reason"] == "key_results_empty_shell" for issue in issues)
    assert any(issue["severity"] == "error" for issue in issues)


def test_substantive_gate_rejects_honest_missing_in_key_results() -> None:
    note = _valid_note_text().replace(
        "在三个多步问答数据集上，方法把答案准确率从 71.2% 提升到 78.5%，并将不可追溯错误比例从 18% 降到 9%。",
        "本文未给出可复现的定量 benchmark；依据是正文和附录都只报告案例分析，没有指标表或 baseline 对比，因此这里不能伪造数值结论，只能说明结论强度受限。",
    )

    issues = inspect_substantive_content(note)

    assert any(issue["reason"] == "key_results_honest_missing_not_allowed" for issue in issues)
    assert any(issue["severity"] == "error" for issue in issues)


def test_substantive_gate_rejects_honest_missing_outside_references() -> None:
    note = _valid_note_text().replace(
        "已有的只看答案的方法无法区分证据不足和推理错误，失败的工具调用也不会留下可检查的记录。",
        "本文未给出可复现的方法流程；依据是正文和附录都没有展开模块输入输出，因此这里不能补写机制细节，只能说明方法理解受限。",
    )

    issues = inspect_substantive_content(note)

    assert any(issue["reason"] == "section_honest_missing_not_allowed" for issue in issues)
    assert any(issue["section"] == "现有方法的局限" for issue in issues)
    assert any(issue["severity"] == "error" for issue in issues)


def test_connections_gate_rejects_placeholder_text() -> None:
    note = _valid_note_text().replace("库里暂无相关笔记", "待补充。")

    issues = lint_note.inspect_connections(note, {"connections": []})

    assert [issue["reason"] for issue in issues] == ["connections_empty_statement_invalid"]


def test_substantive_gate_accepts_the_empty_vault_statement() -> None:
    issues = inspect_substantive_content(_valid_note_text())

    assert not any(issue["section"] == "关联" for issue in issues)


def test_substantive_gate_rejects_generic_limitation() -> None:
    note = _valid_note_text().replace(
        "论文主要在英文问答数据上验证，工具集合也集中在检索和计算两类，尚未证明该状态机能稳定覆盖多模态工具或高延迟外部服务。",
        "未来工作需要更多数据。",
    )

    issues = inspect_substantive_content(note)

    assert any(issue["reason"] == "limitations_empty_shell" for issue in issues)
    assert any(issue["severity"] == "error" for issue in issues)


def test_strip_frontmatter_removes_yaml_block() -> None:
    text = "---\ntags:\n  - papers/NLP\ndate: 2024-01-01\n---\n\n# Title\n\n## 核心信息\n"
    assert strip_frontmatter(text).lstrip().startswith("# Title")


def test_strip_frontmatter_is_noop_without_frontmatter() -> None:
    text = "# Title\n\n## 核心信息\n"
    assert strip_frontmatter(text) == text


def test_title_heading_not_flagged_when_frontmatter_present() -> None:
    # A note that starts with YAML frontmatter should NOT trigger title_heading_missing.
    # We test via strip_frontmatter directly since main() does I/O.
    text = "---\ntags:\n  - papers/NLP\naliases:\n  - MyPaper\ndate: 2024-01-01\ndoi: 10.1234/test\n---\n\n# My Paper Title\n"
    assert strip_frontmatter(text).lstrip().startswith("# ")


def test_mid_sentence_linebreaks_not_triggered_by_frontmatter() -> None:
    # Frontmatter lines like "date: 2024-01-01\ndoi: 10.xxx" must not be treated as
    # mid-sentence prose linebreaks.
    frontmatter_only = "---\ntags:\n  - papers/NLP\naliases:\n  - MyPaper\ndate: 2024-01-01\ndoi: 10.1234/test\n---\n"
    issues = suspicious_mid_sentence_linebreaks(strip_frontmatter(frontmatter_only))
    assert issues == []


def test_front_matter_order_requires_innovation_after_abstract() -> None:
    note = """# Title

## 核心信息

## 原文摘要翻译

## 一句话总结

## 创新点
"""
    warnings = front_matter_order_warnings(note)
    assert "front_matter_order_invalid" in warnings


def test_core_info_accepts_fixed_metadata_schema() -> None:
    note = """# Title

## 核心信息

- 标题: Example Paper
- 标题翻译: 示例论文
- 作者: Ada Lovelace; Alan Turing
- 机构: Example Lab
- 发表时间: 2024
- 发表渠道: arXiv
- DOI: 10.1234/example
- arXiv: 2401.00001
- 论文链接: https://arxiv.org/abs/2401.00001
- 代码 / 项目: https://github.com/example/project
- 数据 / 资源: https://example.org/data
- 论文类型: AI_method

## 原文摘要翻译
"""

    assert core_info_structure_issues(note) == []


def test_core_info_rejects_prose_and_ad_hoc_fields() -> None:
    note = """# Title

## 核心信息

- 标题: Example Paper
- 作者: Ada Lovelace
- 我的评价: 很重要

这篇论文的核心不是提出新模型，而是建立一个评测场。

## 原文摘要翻译
"""

    issues = core_info_structure_issues(note)

    assert any(issue["reason"] == "core_info_unknown_field" for issue in issues)
    assert any(issue["reason"] == "core_info_non_metadata_line" for issue in issues)


def test_core_info_rejects_out_of_order_fields() -> None:
    note = """# Title

## 核心信息

- 作者: Ada Lovelace
- 标题: Example Paper

## 原文摘要翻译
"""

    issues = core_info_structure_issues(note)

    assert any(issue["reason"] == "core_info_field_order_invalid" for issue in issues)


def test_core_info_issues_fail_basic_structure_gate(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    plan_path = tmp_path / "Paper.plan.json"
    note_path.write_text(
        _valid_note_text().replace(
            "- DOI: 10.1234/example",
            "- DOI: 10.1234/example\n\n这篇论文在元数据块里追加了一句导读。",
        ),
        encoding="utf-8",
    )
    plan_path.write_text(
        json.dumps(
            {
                "paper_type": "AI_method",
                "paper_type_rationale": "method paper",
                "dominant_domain": "NLP",
                "must_cover": ["problem", "method"],
                "key_numbers": ["78.5"],
                "real_comparisons": ["baseline"],
                "central_claims": [
                    {
                        "claim": "The method improves traceability.",
                        "supporting_evidence": [{"section_id": "sec:method"}],
                        "what_it_actually_proves": "The described mechanism records tool states.",
                        "what_it_does_not_prove": "It does not prove production robustness.",
                    }
                ],
                "claim_boundaries": ["The evidence is limited to the reported workflow."],
                "negative_or_limiting_results": ["The paper does not report multi-service failures."],
                "mechanism_result_map": ["The failure-state mechanism explains lower unrecoverable errors."],
                "comparative_positioning": ["The method is compared against answer-only baselines."],
                "reuse_takeaways": ["Track failure state explicitly."],
                "followup_questions": ["Check whether the mechanism survives missing tool outputs."],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [{"section": "方法主线", "evidence_sources": [{"section_id": "sec:method"}]}],
            }
        ),
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--input",
            str(note_path),
            "--plan-file",
            str(plan_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert payload["passes_basic_structure"] is False
    assert "core_info_non_metadata_line" in payload["warnings"]


def test_note_plan_missing_fails_plan_gate(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    note_path.write_text(_valid_note_text(), encoding="utf-8")

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [sys.executable, str(script_path), "--input", str(note_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert payload["planning_artifact_found"] is False
    assert payload["planning_artifact_issues"] == ["planning_artifact_missing"]
    assert "planning_artifact_missing" in payload["warnings"]
    assert payload["passes_basic_structure"] is True
    assert payload["passes_style_gate"] is True
    assert payload["passes_math_gate"] is True
    assert payload["passes_figure_gate"] is True
    assert payload["passes_plan_gate"] is False


def test_note_plan_language_mismatch_fails_plan_gate(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    plan_path = tmp_path / "Paper.plan.json"
    note_path.write_text(_valid_note_text(), encoding="utf-8")
    plan = _valid_plan_payload()
    plan["output_language"] = "en"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [sys.executable, str(script_path), "--input", str(note_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert payload["output_language"] == "zh-CN"
    assert payload["passes_plan_gate"] is False
    assert any(
        issue.startswith("planning_output_language_contract_failed:")
        for issue in payload["planning_artifact_issues"]
    )
    assert len(payload["note_sha256"]) == 64


def test_mechanical_translation_artifacts_fail_style_gate(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    plan_path = tmp_path / "Paper.plan.json"
    note_path.write_text(
        _valid_note_text().replace(
            "放置原因：帮助理解整体过程。",
            "放置原因：Figure 7 Storing the KV缓存 of two requests.",
        ),
        encoding="utf-8",
    )
    plan_path.write_text(
        json.dumps(
            {
                "paper_type": "AI_method",
                "paper_type_rationale": "The paper proposes a model mechanism and evaluates it experimentally.",
                "dominant_domain": "reasoning",
                "must_cover": ["方法主线"],
                "key_numbers": ["78.5"],
                "real_comparisons": ["baseline"],
                "central_claims": [
                    {
                        "claim": "The method improves traceability.",
                        "supporting_evidence": [{"section_id": "sec:method"}],
                        "what_it_actually_proves": "The described mechanism records tool states.",
                        "what_it_does_not_prove": "It does not prove production robustness.",
                    }
                ],
                "claim_boundaries": ["The evidence is limited to the reported workflow."],
                "negative_or_limiting_results": ["The paper does not report multi-service failures."],
                "mechanism_result_map": ["The failure-state mechanism explains lower unrecoverable errors."],
                "comparative_positioning": ["The method is compared against answer-only baselines."],
                "reuse_takeaways": ["Track failure state explicitly."],
                "followup_questions": ["Check whether the mechanism survives missing tool outputs."],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [{"section": "方法主线", "evidence_sources": [{"section_id": "sec:method"}]}],
            }
        ),
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--input",
            str(note_path),
            "--plan-file",
            str(plan_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert payload["passes_style_gate"] is False
    assert "mechanical_translation_artifacts_present" in payload["warnings"]
    assert payload["mechanical_translation_artifact_issues"]


def test_note_plan_empty_required_values_fail_plan_gate(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    plan_path = tmp_path / "Paper.plan.json"
    note_path.write_text(_valid_note_text(), encoding="utf-8")
    plan_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "paper_type": "",
                "paper_type_rationale": "",
                "dominant_domain": "   ",
                "storyline": "",
                "must_cover": [],
                "key_numbers": [],
                "real_comparisons": [],
                "central_claims": [],
                "claim_boundaries": [],
                "negative_or_limiting_results": [],
                "mechanism_result_map": [],
                "comparative_positioning": [],
                "reuse_takeaways": [],
                "followup_questions": [],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [],
            }
        ),
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [sys.executable, str(script_path), "--input", str(note_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert payload["planning_artifact_found"] is True
    assert payload["passes_plan_gate"] is False
    assert payload["planning_artifact_issues"] == [
        "planning_paper_type_empty",
        "planning_paper_type_rationale_empty",
        "planning_dominant_domain_empty",
        "planning_storyline_empty",
        "planning_must_cover_empty",
        "planning_key_numbers_empty",
        "planning_real_comparisons_empty",
        "planning_central_claims_empty",
        "planning_claim_boundaries_empty",
        "planning_negative_or_limiting_results_empty",
        "planning_mechanism_result_map_empty",
        "planning_comparative_positioning_empty",
        "planning_reuse_takeaways_empty",
        "planning_followup_questions_empty",
        "planning_section_plan_empty",
    ]


def test_note_plan_explicit_not_reported_entries_pass_plan_gate(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    plan_path = tmp_path / "Paper.plan.json"
    note_path.write_text(_valid_note_text(), encoding="utf-8")
    plan_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "paper_type": "method",
                    **_type_fields(),
                "paper_type_rationale": "The paper proposes a model mechanism and evaluates it experimentally.",
                "dominant_domain": "reasoning",
                "must_cover": ["方法主线"],
                "key_numbers": ["论文未报告明确核心数字"],
                "real_comparisons": ["论文未提供直接对比"],
                "central_claims": [
                    {
                        "claim": "The paper offers a method mechanism.",
                        "supporting_evidence": [{"section_id": "sec:method"}],
                        "what_it_actually_proves": "The mechanism is described in source sections.",
                        "what_it_does_not_prove": "It does not prove all deployment cases.",
                    }
                ],
                "claim_boundaries": ["The comparison evidence is limited."],
                "negative_or_limiting_results": ["论文未清楚报告负向消融。"],
                "mechanism_result_map": ["The state log explains why errors can be recovered."],
                "comparative_positioning": ["The method is positioned against answer-only tool use."],
                "reuse_takeaways": ["Use explicit state logs when evaluating tool chains."],
                "followup_questions": ["Test the state log with slower external tools."],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [{"section": "方法主线"}],
            }
        ),
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [sys.executable, str(script_path), "--input", str(note_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert payload["planning_artifact_issues"] == []
    assert payload["passes_plan_gate"] is True


def test_write_obsidian_note_refuses_failed_plan_gate(tmp_path) -> None:
    (tmp_path / "vault").mkdir()
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "passes_basic_structure": True,
                "passes_style_gate": True,
                "passes_math_gate": True,
                "passes_figure_gate": True,
                "passes_plan_gate": False,
            }
        ),
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "write_obsidian_note.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Plan Gate Paper",
            "--vault",
            str(tmp_path / "vault"),
            *formal_save_args(tmp_path, '# Plan Gate Paper', lint_path=lint_path, source_manifest_path=_source_manifest_path(tmp_path)),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "plan gate failed" in result.stderr
    assert "See lint JSON" in result.stderr


def test_write_obsidian_note_reports_lint_warning_details(tmp_path) -> None:
    (tmp_path / "vault").mkdir()
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "passes_basic_structure": True,
                "passes_style_gate": False,
                "passes_math_gate": True,
                "warnings": ["mixed_language_lines_present"],
                "mixed_language_issues": [{"line": "Table 2 是主结果表。"}],
            }
        ),
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "write_obsidian_note.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Style Gate Paper",
            "--vault",
            str(tmp_path / "vault"),
            *formal_save_args(tmp_path, '# Style Gate Paper', lint_path=lint_path, source_manifest_path=_source_manifest_path(tmp_path)),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "style gate failed" in result.stderr
    assert "mixed_language_lines_present" in result.stderr
    assert "Table 2 是主结果表" in result.stderr


def test_write_obsidian_note_reports_all_lint_issue_details(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(
        json.dumps(
            {
                "output_language": "zh-CN",
                "passes_plan_gate": False,
                "warnings": ["planning_required_fields_missing"],
                "core_info_structure_issues": [
                    {"reason": "core first", "line": "unused core line"},
                    {"reason": "core second", "snippet": "unused core snippet"},
                ],
                "figure_structure_issues": [
                    {"reason": "", "line": "figure first", "snippet": "unused figure snippet"},
                    {"line": "figure second"},
                ],
                "planning_artifact_issues": [
                    "planning_must_cover_missing",
                    "planning_key_numbers_missing",
                ],
                "substantive_content_issues": [
                    {"reason": "", "line": "", "snippet": "content first"},
                    {"snippet": "content second"},
                ],
                "math_render_issues": [{"reason": "math first"}, {"reason": "math second"}],
                "reference_hygiene_issues": [
                    {"reason": "reference first"},
                    {"reason": "reference second"},
                ],
            }
        ),
        encoding="utf-8",
    )
    script_path = (
        Path(__file__).resolve().parents[1]
        / "skills/deeppapernote/scripts/write_obsidian_note.py"
    )
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Lint Details Paper",
            "--vault",
            str(vault),
            *formal_save_args(tmp_path, "# Lint Details Paper", lint_path=lint_path),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "plan gate failed" in result.stderr
    assert "planning_required_fields_missing" in result.stderr
    for detail in (
        "core_info_structure_issues: core first",
        "core_info_structure_issues: core second",
        "figure_structure_issues: figure first",
        "figure_structure_issues: figure second",
        "planning_artifact_issues: planning_must_cover_missing",
        "planning_artifact_issues: planning_key_numbers_missing",
        "substantive_content_issues: content first",
        "substantive_content_issues: content second",
        "math_render_issues: math first",
        "math_render_issues: math second",
        "reference_hygiene_issues: reference first",
        "reference_hygiene_issues: reference second",
    ):
        assert detail in result.stderr
    assert "unused" not in result.stderr
    assert f"See lint JSON: {lint_path}" in result.stderr
    assert not list(vault.rglob("*.md"))


def test_real_image_embed_counts_as_figure_marker_in_full_lint(tmp_path) -> None:
    note_path = tmp_path / "Paper.md"
    note_path.write_text(
        """# Paper

## 核心信息

这是一条完整元信息占位。

## 原文摘要翻译

这是一段中文摘要翻译。

## 创新点

这里记录论文的具体创新。

## 一句话总结

这篇论文解决一个清晰问题。

## 研究问题

问题边界描述清楚。

## 数据与任务定义

任务输入和输出定义清楚。

## 方法主线

### 执行流程

这里说明方法过程。

![[Research/Papers/Paper/images/page_001_fig_figure_1.png]]
*论文原图编号：Fig. 1。方法流程图。*

## 关键结果

结果部分记录关键发现。

## 深度分析

分析部分说明为什么成立。

## 局限

这里记录限制。

## 我的笔记

这里记录个人理解。

## 引用

这里记录引用信息。
""",
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "lint_note.py"
    result = subprocess.run(
        [sys.executable, str(script_path), "--input", str(note_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert "no_figure_markers" not in payload["warnings"]
    assert payload["passes_figure_gate"] is True
    assert payload["passes_substantive_content"] is False
    assert any(
        issue["reason"] == "innovation_empty_shell"
        for issue in payload["substantive_content_issues"]
    )


def test_write_obsidian_note_refuses_failed_substantive_gate(tmp_path) -> None:
    (tmp_path / "vault").mkdir()
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "passes_basic_structure": True,
                "passes_style_gate": True,
                "passes_math_gate": True,
                "passes_figure_gate": True,
                "passes_plan_gate": True,
                "passes_substantive_content": False,
            }
        ),
        encoding="utf-8",
    )

    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "write_obsidian_note.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Substantive Gate Paper",
            "--vault",
            str(tmp_path / "vault"),
            *formal_save_args(tmp_path, '# Substantive Gate Paper', lint_path=lint_path, source_manifest_path=_source_manifest_path(tmp_path)),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "substantive content gate failed" in result.stderr


def passing_lint_payload(note_text: str) -> dict:
    return {
        "output_language": "zh-CN",
        "note_sha256": hashlib.sha256(note_text.encode("utf-8")).hexdigest(),
        "passes_basic_structure": True,
        "passes_style_gate": True,
        "passes_math_gate": True,
        "passes_figure_gate": True,
        "passes_plan_gate": True,
        "passes_substantive_content": True,
    }


def test_write_obsidian_note_materializes_insert_decision(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    source_image = tmp_path / "page_001_fig_figure_1.png"
    source_image.write_bytes(b"fake-png")
    digest = hashlib.sha256(b"fake-png").hexdigest()
    note_text = tagged("# Figure Insert Paper\n\n![Figure 1](images/figure_1.png)\n*Fig. 1 caption.*\n", "Figure_Insert_Paper")
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(json.dumps(passing_lint_payload(note_text)), encoding="utf-8")
    decisions_path = tmp_path / "figure_decisions.json"
    decisions_path.write_text(
        json.dumps(
            {
                "output_language": "zh-CN",
                "decisions": [
                    {
                        "source_id": "Figure 1",
                        "decision": "insert",
                        "source_image_path": str(source_image),
                        "vault_image_filename": "figure_1.png",
                        "source_image_sha256": digest,
                        "review_evidence": reviewed_insert_fields(source_image)["review_evidence"],
                        "visual_review": {
                            "status": "pass",
                            "reviewed_asset_sha256": digest,
                            "preserved_scientific_elements": ["complete figure"],
                            "omitted_scientific_elements": [],
                            "notes": "Caption-free visual body.",
                            "failure_reason": "",
                            "repair_attempts": 0,
                            "revised_bbox": [],
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    output_path = tmp_path / "write.json"
    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "write_obsidian_note.py"

    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Figure Insert Paper",
            "--filename",
            "Figure Insert Paper.md",
            "--vault",
            str(vault),
            "--output",
            str(output_path),
            *formal_save_args(tmp_path, note_text, lint_path=lint_path, decisions_path=decisions_path, source_manifest_path=_source_manifest_path(tmp_path), domain="Figure_Insert_Paper"),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    payload = json.loads(output_path.read_text(encoding="utf-8"))

    materialized = payload["materialized_figures"][0]
    assert materialized["relative_markdown_path"] == "images/figure_1.png"
    assert Path(materialized["dest_image_path"]).read_bytes() == b"fake-png"


def test_write_obsidian_note_rejects_stale_reviewed_insert_bytes(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    source_image = tmp_path / "page_001_fig_figure_1.png"
    reviewed_digest = hashlib.sha256(b"reviewed").hexdigest()
    source_image.write_bytes(b"changed-after-review")
    note_text = tagged("# Stale Figure Review\n\n![Figure 1](images/figure_1.png)\n*Fig. 1 caption.*\n")
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(json.dumps(passing_lint_payload(note_text)), encoding="utf-8")
    decisions_path = tmp_path / "figure_decisions.json"
    decisions_path.write_text(
        json.dumps(
            {
                "output_language": "zh-CN",
                "decisions": [
                    {
                        "source_id": "Figure 1",
                        "decision": "insert",
                        "source_image_path": str(source_image),
                        "vault_image_filename": "figure_1.png",
                        "source_image_sha256": reviewed_digest,
                        "review_evidence": reviewed_insert_fields(source_image)["review_evidence"],
                        "visual_review": {
                            "status": "pass",
                            "reviewed_asset_sha256": reviewed_digest,
                            "preserved_scientific_elements": ["complete figure"],
                            "omitted_scientific_elements": [],
                            "notes": "Caption-free visual body.",
                            "failure_reason": "",
                            "repair_attempts": 0,
                            "revised_bbox": [],
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    script_path = (
        Path(__file__).resolve().parents[1]
        / "skills"
        / "deeppapernote"
        / "scripts"
        / "write_obsidian_note.py"
    )

    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Stale Figure Review",
            "--vault",
            str(vault),
            *formal_save_args(tmp_path, note_text, lint_path=lint_path, decisions_path=decisions_path, source_manifest_path=_source_manifest_path(tmp_path)),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "figure_visual_review_stale" in result.stderr


def test_write_obsidian_note_rejects_unreferenced_insert_decision(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    source_image = tmp_path / "page_001_fig_figure_1.png"
    source_image.write_bytes(b"fake-png")
    note_text = tagged("# Figure Insert Paper\n\n正文没有引用图片。\n")
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(json.dumps(passing_lint_payload(note_text)), encoding="utf-8")
    decisions_path = tmp_path / "figure_decisions.json"
    decisions_path.write_text(
        json.dumps(
            {
                "output_language": "zh-CN",
                "decisions": [
                    {
                        "source_id": "Figure 1",
                        "decision": "insert",
                        "source_image_path": str(source_image),
                        "vault_image_filename": "figure_1.png",
                        **reviewed_insert_fields(source_image),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "write_obsidian_note.py"

    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Figure Insert Paper",
            "--vault",
            str(vault),
            *formal_save_args(tmp_path, note_text, lint_path=lint_path, decisions_path=decisions_path, source_manifest_path=_source_manifest_path(tmp_path)),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "is not referenced as an image embed" in result.stderr


def test_write_obsidian_note_rejects_plain_path_for_insert_decision(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    source_image = tmp_path / "page_001_fig_figure_1.png"
    source_image.write_bytes(b"fake-png")
    note_text = tagged("# Figure Insert Paper\n\n正文只提到 images/figure_1.png 这个路径。\n")
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(json.dumps(passing_lint_payload(note_text)), encoding="utf-8")
    decisions_path = tmp_path / "figure_decisions.json"
    decisions_path.write_text(
        json.dumps(
            {
                "output_language": "zh-CN",
                "decisions": [
                    {
                        "source_id": "Figure 1",
                        "decision": "insert",
                        "source_image_path": str(source_image),
                        "vault_image_filename": "figure_1.png",
                        **reviewed_insert_fields(source_image),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "write_obsidian_note.py"

    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Figure Insert Paper",
            "--vault",
            str(vault),
            *formal_save_args(tmp_path, note_text, lint_path=lint_path, decisions_path=decisions_path, source_manifest_path=_source_manifest_path(tmp_path)),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "is not referenced as an image embed" in result.stderr


def test_write_obsidian_note_rejects_unsafe_insert_filename(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    source_image = tmp_path / "page_001_fig_figure_1.png"
    source_image.write_bytes(b"fake-png")
    note_text = tagged("# Figure Insert Paper\n\n![Figure 1](images/../escaped.png)\n*Fig. 1 caption.*\n")
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(json.dumps(passing_lint_payload(note_text)), encoding="utf-8")
    decisions_path = tmp_path / "figure_decisions.json"
    decisions_path.write_text(
        json.dumps(
            {
                "output_language": "zh-CN",
                "decisions": [
                    {
                        "source_id": "Figure 1",
                        "decision": "insert",
                        "source_image_path": str(source_image),
                        "vault_image_filename": "../escaped.png",
                        **reviewed_insert_fields(source_image),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    script_path = Path(__file__).resolve().parents[1] / "skills" / "deeppapernote" / "scripts" / "write_obsidian_note.py"

    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Figure Insert Paper",
            "--vault",
            str(vault),
            *formal_save_args(tmp_path, note_text, lint_path=lint_path, decisions_path=decisions_path, source_manifest_path=_source_manifest_path(tmp_path)),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "Unsafe figure image filename" in result.stderr


def test_write_obsidian_note_requires_the_planned_vault_filename(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    source_image = tmp_path / "page_001_fig_figure_1_review.png"
    source_image.write_bytes(b"fake-png")
    note_text = tagged(
        f"# Figure Insert Paper\n\n![Figure 1](images/{source_image.name})\n"
        "*Fig. 1 caption.*\n"
    )
    lint_path = tmp_path / "lint.json"
    lint_path.write_text(json.dumps(passing_lint_payload(note_text)), encoding="utf-8")
    decisions_path = tmp_path / "figure_decisions.json"
    decisions_path.write_text(
        json.dumps(
            {
                "output_language": "zh-CN",
                "decisions": [
                    {
                        "source_id": "Figure 1",
                        "decision": "insert",
                        "source_image_path": str(source_image),
                        "source_image_filename": source_image.name,
                        **reviewed_insert_fields(source_image),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    script_path = (
        Path(__file__).resolve().parents[1]
        / "skills/deeppapernote/scripts/write_obsidian_note.py"
    )

    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--title",
            "Figure Insert Paper",
            "--vault",
            str(vault),
            *formal_save_args(
                tmp_path,
                note_text,
                lint_path=lint_path,
                decisions_path=decisions_path,
                source_manifest_path=_source_manifest_path(tmp_path),
            ),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "no vault_image_filename" in result.stderr
    assert not list(vault.rglob("*.png"))


def test_inspect_note_plan_reports_missing_file(tmp_path) -> None:
    found, issues = inspect_note_plan(tmp_path / "missing.plan.json")
    assert found is False
    assert issues == ["planning_artifact_missing"]


def test_inspect_note_plan_reports_invalid_json(tmp_path) -> None:
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text("{not-json", encoding="utf-8")

    found, issues = inspect_note_plan(plan_path)
    assert found is True
    assert issues == ["planning_artifact_invalid_json"]


def test_inspect_note_plan_reports_non_object(tmp_path: Path) -> None:
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text("[]", encoding="utf-8")

    found, issues = inspect_note_plan(plan_path)

    assert found is True
    assert issues == ["planning_artifact_not_object"]


def test_inspect_note_plan_names_all_missing_fields(tmp_path: Path) -> None:
    plan = _valid_plan_payload()
    del plan["paper_type_rationale"]
    del plan["must_cover"]
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    found, issues = inspect_note_plan(plan_path)

    assert found is True
    assert issues == [
        "planning_required_fields_missing",
        "planning_paper_type_rationale_missing",
        "planning_must_cover_missing",
    ]


def test_inspect_note_plan_rejects_invalid_paper_type(tmp_path) -> None:
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "paper_type": "AI_method",
                "paper_type_rationale": "The model-facing plan should use the shared paper type enum.",
                "dominant_domain": "reasoning",
                "must_cover": ["方法主线"],
                "key_numbers": ["42"],
                "real_comparisons": ["baseline"],
                "central_claims": [
                    {
                        "claim": "The method improves a target behavior.",
                        "supporting_evidence": [{"section_id": "sec:method"}],
                        "what_it_actually_proves": "The source states the mechanism and reported setting.",
                        "what_it_does_not_prove": "It does not prove all deployment cases.",
                    }
                ],
                "claim_boundaries": ["The claim is limited to reported settings."],
                "negative_or_limiting_results": ["No external failure case is reported."],
                "mechanism_result_map": ["The mechanism explains the reported target behavior."],
                "comparative_positioning": ["The plan names the relevant baseline comparison."],
                "reuse_takeaways": ["Track the mechanism separately from the final result."],
                "followup_questions": ["Check whether the mechanism transfers to a new dataset."],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [{"section": "方法主线"}],
            }
        ),
        encoding="utf-8",
    )

    found, issues = inspect_note_plan(plan_path)
    assert found is True
    assert "planning_paper_type_invalid" in issues


def test_inspect_note_plan_reports_invalid_field_types(tmp_path) -> None:
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "paper_type": "method",
                    **_type_fields(),
                "paper_type_rationale": "The paper proposes a model mechanism.",
                "dominant_domain": "reasoning",
                "must_cover": "method",
                "key_numbers": [],
                "real_comparisons": [],
                "central_claims": "not-a-list",
                "claim_boundaries": [],
                "negative_or_limiting_results": [],
                "mechanism_result_map": [],
                "comparative_positioning": [],
                "reuse_takeaways": [],
                "followup_questions": [],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [{"section": "方法主线"}],
            }
        ),
        encoding="utf-8",
    )

    found, issues = inspect_note_plan(plan_path)
    assert found is True
    assert "planning_required_fields_invalid" in issues
    assert "planning_must_cover_invalid: expected array" in issues
    assert "planning_central_claims_invalid: expected array" in issues


def test_inspect_note_plan_names_each_missing_field(tmp_path) -> None:
    plan_path = tmp_path / "note.plan.json"
    plan = {
        "output_language": "zh-CN",
        "paper_type": "AI_method",
        "paper_type_rationale": "The paper proposes a model mechanism.",
        "dominant_domain": "reasoning",
        "must_cover": ["方法主线"],
        "key_numbers": ["42"],
        "real_comparisons": ["baseline"],
        "central_claims": [
            {
                "claim": "The method improves a target behavior.",
                "supporting_evidence": [{"section_id": "sec:method"}],
                "what_it_actually_proves": "The source states the reported setting.",
                "what_it_does_not_prove": "It does not prove all deployment cases.",
            }
        ],
        "negative_or_limiting_results": ["No external failure case is reported."],
        "mechanism_result_map": ["The mechanism explains the target behavior."],
        "comparative_positioning": ["The plan names the baseline comparison."],
        "reuse_takeaways": ["Track the mechanism separately from the result."],
        "followup_questions": ["Check whether the mechanism transfers."],
        "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
        "connections": [],
    }
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    found, issues = inspect_note_plan(plan_path)
    assert found is True
    assert "planning_required_fields_missing" in issues
    assert "planning_claim_boundaries_missing" in issues
    assert "planning_section_plan_missing" in issues


@pytest.mark.parametrize(
    ("field", "value", "expected_type"),
    [
        ("paper_type_rationale", [], "string"),
        ("must_cover", "method", "array"),
    ],
)
def test_inspect_note_plan_reports_expected_field_types(
    tmp_path: Path, field: str, value: object, expected_type: str
) -> None:
    plan = _valid_plan_payload()
    plan[field] = value
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    found, issues = inspect_note_plan(plan_path)

    assert found is True
    assert issues == [
        "planning_required_fields_invalid",
        f"planning_{field}_invalid: expected {expected_type}",
    ]


def test_inspect_note_plan_reports_empty_section_plan(tmp_path) -> None:
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "paper_type": "method",
                    **_type_fields(),
                "paper_type_rationale": "The paper proposes a model mechanism.",
                "dominant_domain": "reasoning",
                "must_cover": [],
                "key_numbers": [],
                "real_comparisons": [],
                "central_claims": [],
                "claim_boundaries": [],
                "negative_or_limiting_results": [],
                "mechanism_result_map": [],
                "comparative_positioning": [],
                "reuse_takeaways": [],
                "followup_questions": [],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [],
            }
        ),
        encoding="utf-8",
    )

    found, issues = inspect_note_plan(plan_path)
    assert found is True
    assert issues == [
        "planning_must_cover_empty",
        "planning_key_numbers_empty",
        "planning_real_comparisons_empty",
        "planning_central_claims_empty",
        "planning_claim_boundaries_empty",
        "planning_negative_or_limiting_results_empty",
        "planning_mechanism_result_map_empty",
        "planning_comparative_positioning_empty",
        "planning_reuse_takeaways_empty",
        "planning_followup_questions_empty",
        "planning_section_plan_empty",
    ]


def test_inspect_note_plan_accepts_valid_plan(tmp_path) -> None:
    plan_path = tmp_path / "note.plan.json"
    plan_path.write_text(
        json.dumps(
                {
                    "output_language": "zh-CN",
                    "paper_type": "method",
                    **_type_fields(),
                "paper_type_rationale": "The paper proposes a model mechanism.",
                "dominant_domain": "reasoning",
                "must_cover": ["方法主线"],
                "key_numbers": ["42"],
                "real_comparisons": ["baseline"],
                "central_claims": [
                    {
                        "claim": "The method improves a target behavior.",
                        "supporting_evidence": [{"section_id": "sec:method"}],
                        "what_it_actually_proves": "The source states the mechanism and reported setting.",
                        "what_it_does_not_prove": "It does not prove all deployment cases.",
                    }
                ],
                "claim_boundaries": ["The claim is limited to reported settings."],
                "negative_or_limiting_results": ["No external failure case is reported."],
                "mechanism_result_map": ["The mechanism explains the reported target behavior."],
                "comparative_positioning": ["The plan names the relevant baseline comparison."],
                "reuse_takeaways": ["Track the mechanism separately from the final result."],
                "followup_questions": ["Check whether the mechanism transfers to a new dataset."],
                "key_prior_work": [{"work": "Smith et al. 2024. Auditable Tool Use", "role": "baseline"}, {"work": "Yao et al. 2023. ReAct", "role": "method source"}, {"work": "Schick et al. 2023. Toolformer", "role": "method source"}],
                "connections": [],
                "section_plan": [{"section": "方法主线"}],
            }
        ),
        encoding="utf-8",
    )

    found, issues = inspect_note_plan(plan_path)
    assert found is True
    assert issues == []


def test_mixed_language_issues_parity_across_nested_h2_h3_sections() -> None:
    zh_note = "\n".join(
        [
            "# Paper",
            "",
            "## 核心信息",
            "- 标题: A long English title with the and of in metadata",
            "这里是核心信息里的句子 with an untranslated clause in the metadata section.",
            "",
            "## 方法",
            "### 方法流程",
            "模型在这里给出说明 with a clear english clause in the middle of Chinese prose.",
            "### 细节说明",
            "第二段纯中文描述，不应当被误报。",
            "```python",
            "## 核心信息",
            "这里是代码块里的句子 with an english clause that must stay ignored.",
            "```",
            "代码块之后已经回到核心信息标题下 with an english clause matching section_name_for_line.",
            "",
            "## 深度分析",
            "### 子分析一",
            "这里再次出现中文混合 this is an english clause inside nested h3 section.",
            "",
            "## 关联",
            "### 库内笔记",
            "关联节下允许英文标题 with the and of in the citation line.",
            "### 关键前置文献",
            "- Smith et al. 2024. This is a full English citation title with the and of（基线）",
            "",
            "## 局限",
            "离开关联节之后再次出现 this is an english clause that must be flagged.",
        ]
    )

    lines = zh_note.splitlines()
    # Public helpers remain intact and track nested H2/H3 transitions accurately.
    assert lint_note.section_name_for_line(lines, 8) == "方法"
    assert lint_note.subsection_name_for_line(lines, 8) == "方法流程"
    assert lint_note.section_name_for_line(lines, 10) == "方法"
    assert lint_note.subsection_name_for_line(lines, 10) == "细节说明"
    assert lint_note.section_name_for_line(lines, 19) == "深度分析"
    assert lint_note.subsection_name_for_line(lines, 19) == "子分析一"
    assert lint_note.section_name_for_line(lines, 28) == "局限"
    assert lint_note.subsection_name_for_line(lines, 28) == ""

    lint_note.configure_output_language("zh-CN")
    zh_issues = mixed_language_issues(zh_note)
    assert [item["line_number"] for item in zh_issues] == [9, 20, 29]

    en_note = "\n".join(
        [
            "# Paper",
            "",
            "## Core Information",
            "- Title: `中文标题`",
            "### Metadata Detail",
            "Metadata note citing `中文术语` stays exempt.",
            "",
            "## Method",
            "### Workflow",
            "Here is stray 中文 inside an English subsection.",
            "",
            "## Connections",
            "### In-Vault Notes",
            "- [[中文笔记|中文标题]] (extends): Valid connection wikilink.",
            "### Key Prior Work",
            "- Author 2024. `中文原题` (baseline)",
            "",
            "## Limitations",
            "Another stray 中文 outside exempt sections.",
        ]
    )
    lint_note.configure_output_language("en")
    en_issues = mixed_language_issues(en_note)
    assert [item["line_number"] for item in en_issues] == [10, 19]


def test_lint_note_main_reads_plan_path_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    note_path = tmp_path / "Paper.md"
    plan_path = tmp_path / "Paper.plan.json"
    output_path = tmp_path / "Paper.lint.json"
    note_text = _valid_note_text().replace(
        "- 失败回溯机制可以迁移到论文精读流程：把证据缺失和模型总结不足记录成两类不同的状态，前提是每一步都有可判定的返回结果。",
        "- **判断：**失败回溯机制可以迁移到论文精读流程，把证据缺失和模型总结不足记录成两类不同的状态。",
    )
    plan_payload = {
        **_valid_plan_payload(),
        "reader_research_direction": "可审计的多步问答代理",
    }
    note_path.write_text(note_text, encoding="utf-8")
    plan_path.write_text(json.dumps(plan_payload, ensure_ascii=False), encoding="utf-8")
    expected_sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()

    resolved_plan = plan_path.resolve()
    plan_opens = 0
    real_open = Path.open

    def counted_open(self: Path, *args, **kwargs):
        nonlocal plan_opens
        if self.resolve() == resolved_plan:
            plan_opens += 1
        return real_open(self, *args, **kwargs)

    plan_json_loads = 0
    real_json_loads = lint_note.json.loads

    def counted_json_loads(raw: str, *args, **kwargs):
        nonlocal plan_json_loads
        if "可审计的多步问答代理" in raw:
            plan_json_loads += 1
        return real_json_loads(raw, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counted_open)
    monkeypatch.setattr(lint_note.json, "loads", counted_json_loads)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "lint_note.py",
            "--input",
            str(note_path),
            "--plan-file",
            str(plan_path),
            "--output",
            str(output_path),
        ],
    )

    lint_note.main()

    assert plan_opens == 1
    assert plan_json_loads == 1
    result = json.loads(output_path.read_text(encoding="utf-8"))
    assert result["note_plan_sha256"] == expected_sha
    assert result["passes_plan_gate"] is True
    assert result["passes_basic_structure"] is True
    assert result["passes_substantive_content"] is True

    # Standalone Path compatibility remains intact for helpers.
    assert lint_note.plan_paper_type(plan_path) == "method"
    assert lint_note.plan_reader_research_direction(plan_path) == "可审计的多步问答代理"
    assert lint_note.inspect_note_plan(plan_path, "zh-CN") == (True, [])
