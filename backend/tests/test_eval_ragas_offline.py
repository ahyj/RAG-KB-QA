"""评测判定逻辑的离线测试：不联网、不连数据库、不读 .env。

覆盖 PRD 8.5.6 要求的三块内容：
1. testset.json 格式校验（合法与非法各至少一例）；
2. 题组通过判定（全部通过、一问不通过、出错、no_answer 关键词）；
3. 达标判断（9/10、8/10）。
"""
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from eval.run_ragas import (  # noqa: E402
    RAGAS_METRIC_ALIASES,
    REPO_ROOT,
    ScoringError,
    TestsetFormatError,
    average_scores,
    has_no_answer_statement,
    judge_group,
    judge_turn,
    meets_target,
    missing_required_scores,
    normalize_scores,
    sanitize_message,
    score_with_retry,
    target_text,
    validate_testset,
)
from eval.judge import _embeddings_base_url  # noqa: E402
from eval.generate_testset import find_source_files, is_chinese, map_query_type  # noqa: E402


@pytest.mark.parametrize(
    "synthesizer_name, expected",
    [
        # RAGAS 真实使用的名字是下划线形式，不能只匹配 multihop
        ("single_hop_specifc_query_synthesizer", "single_hop"),
        ("multi_hop_abstract_query_synthesizer", "multi_hop"),
        ("multi_hop_specific_query_synthesizer", "multi_hop"),
        ("SingleHopSpecificQuerySynthesizer", "single_hop"),
        ("MultiHopAbstractQuerySynthesizer", "multi_hop"),
        ("", "single_hop"),
    ],
)
def test_map_query_type(synthesizer_name, expected):
    assert map_query_type(synthesizer_name) == expected


def test_find_source_files_ignores_whitespace():
    """文档解析出的表格空格、换行差异不应导致匹配失败"""
    documents = [
        ("员工手册.txt", "一、年假制度\n员工每年享有 5 天带薪年假。"),
        ("培训报告.pdf", "预算科目  金额（万元）\n外聘讲师费用  120"),
    ]

    found = find_source_files(["一、年假制度 员工每年享有5天带薪年假。"], documents)
    assert found == ["员工手册.txt"]

    found = find_source_files(["预算科目 金额（万元） 外聘讲师费用 120"], documents)
    assert found == ["培训报告.pdf"]


def test_find_source_files_strips_hop_markers():
    """多段题的原文带 <1-hop> 这类标记，匹配前必须去掉"""
    documents = [("会议纪要模板.html", "二、会议议题 Q2产品线复盘总结 Q3产品迭代计划确认")]

    found = find_source_files(
        ["<1-hop>\n\n二、会议议题 Q2产品线复盘总结 Q3产品迭代计划确认"], documents
    )
    assert found == ["会议纪要模板.html"]


def test_find_source_files_multihop_from_two_documents():
    """跨段题可能同时引用两份文档，要都能识别出来"""
    documents = [
        ("项目管理制度.md", "项目立项需要经过审批流程，由项目分级决定审批层级。"),
        ("员工手册.txt", "员工每年享有五天带薪年假，年假可以分次申请。"),
    ]

    found = find_source_files(
        [
            "<1-hop>\n\n项目立项需要经过审批流程，由项目分级决定审批层级。"
            "<2-hop>\n\n员工每年享有五天带薪年假，年假可以分次申请。"
        ],
        documents,
    )
    assert found == ["项目管理制度.md", "员工手册.txt"]


def test_find_source_files_reports_unmatched():
    """匹配不上就写"未匹配"，不能猜"""
    assert find_source_files(["这段原文不在任何文件里"], [("a.txt", "完全不同的内容")]) == ["未匹配"]


def test_find_source_files_deduplicates():
    documents = [("a.txt", "员工每年享有五天带薪年假，年假可以分次使用。")]
    found = find_source_files(
        ["员工每年享有五天带薪年假", "年假可以分次使用"], documents
    )
    assert found == ["a.txt"]


def test_is_chinese():
    assert is_chinese("员工每年有多少天带薪年假？") is True
    assert is_chinese("How many annual leave days?") is False
    assert is_chinese("") is False


@pytest.mark.parametrize(
    "raw, expected",
    [
        # .env 里填完整的 /embeddings 地址（本地部署常见的写法）
        ("http://127.0.0.1:1234/v1/embeddings", "http://127.0.0.1:1234/v1"),
        # 填到 /v1 也能用
        ("https://dashscope.aliyuncs.com/compatible-mode/v1", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
        # 结尾多一个斜杠
        ("http://127.0.0.1:1234/v1/embeddings/", "http://127.0.0.1:1234/v1"),
        ("  http://127.0.0.1:1234/v1/  ", "http://127.0.0.1:1234/v1"),
    ],
)
def test_embeddings_base_url_normalization(raw, expected):
    """向量地址要能同时接受"完整 /embeddings 地址"和"base_url"两种写法"""
    assert _embeddings_base_url(raw) == expected


def _group(group_id="g01", group_type="single_hop", turns=None):
    """构造一条合法的题组记录，便于各测试按需改写某个字段"""
    if turns is None:
        turns = [
            {
                "question": "员工每年有多少天带薪年假？",
                "reference": "5 天",
                "reference_contexts": ["员工每年享有 5 天带薪年假"],
            }
        ]
    return {"id": group_id, "type": group_type, "turns": turns}


# ---------------------------------------------------------------- 格式校验


def test_validate_accepts_valid_testset():
    data = [
        _group("g01", "single_hop"),
        _group(
            "g02",
            "follow_up",
            turns=[
                {
                    "question": "年假有几天？",
                    "reference": "5 天",
                    "reference_contexts": ["员工每年享有 5 天带薪年假"],
                },
                {
                    "question": "那病假呢？",
                    "reference": "病假按工龄计算",
                    "reference_contexts": ["病假根据工龄计算"],
                },
            ],
        ),
        _group(
            "g03",
            "no_answer",
            turns=[
                {
                    "question": "公司有没有食堂？",
                    "reference": "文档中无相关信息",
                    "reference_contexts": [],
                }
            ],
        ),
    ]

    groups = validate_testset(data)

    assert [g["id"] for g in groups] == ["g01", "g02", "g03"]
    assert groups[1]["turns"][1]["question"] == "那病假呢？"
    assert groups[2]["turns"][0]["reference_contexts"] == []


def test_validate_strips_whitespace():
    groups = validate_testset([_group(turns=[{
        "question": "  问题  ",
        "reference": "  答案  ",
        "reference_contexts": ["  原文  ", "   "],
    }])])

    turn = groups[0]["turns"][0]
    assert turn["question"] == "问题"
    assert turn["reference"] == "答案"
    # 只有空白的原文会被丢掉
    assert turn["reference_contexts"] == ["原文"]


@pytest.mark.parametrize(
    "data, expected",
    [
        ({}, "非空数组"),
        ([], "非空数组"),
        (["不是对象"], "必须是一个对象"),
        ([{"type": "single_hop", "turns": [_group()["turns"][0]]}], "缺少非空的 id"),
        ([_group(group_type="unknown")], "type 不合法"),
        ([_group(group_type="single_hop", turns=[_group()["turns"][0]] * 2)], "只能有 1 问"),
        ([_group(group_type="follow_up")], "follow_up 必须有 2–3 问"),
        (
            [
                _group(group_type="follow_up", turns=[_group()["turns"][0]] * 4),
            ],
            "follow_up 必须有 2–3 问",
        ),
        (
            [_group(turns=[{"reference": "答案", "reference_contexts": ["原文"]}])],
            "缺少非空的 question",
        ),
        (
            [_group(turns=[{"question": "问题", "reference_contexts": ["原文"]}])],
            "缺少非空的 reference",
        ),
        (
            [_group(turns=[{"question": "问题", "reference": "答案", "reference_contexts": "不是数组"}])],
            "reference_contexts 必须是字符串数组",
        ),
        (
            [_group(turns=[{"question": "问题", "reference": "答案", "reference_contexts": []}])],
            "至少要有 1 条 reference_contexts",
        ),
        (
            [_group(
                group_type="no_answer",
                turns=[{"question": "问题", "reference": "无相关信息", "reference_contexts": ["居然有原文"]}],
            )],
            "no_answer 题的 reference_contexts 必须是空数组",
        ),
        ([_group("g01"), _group("g01")], "id 重复"),
    ],
)
def test_validate_rejects_invalid_testset(data, expected):
    with pytest.raises(TestsetFormatError) as exc:
        validate_testset(data)
    assert expected in str(exc.value)


def test_validate_points_to_the_bad_group():
    """报错要能指出是第几条，方便用户定位"""
    data = [_group("g01"), _group("g02", group_type="不存在的题型")]
    with pytest.raises(TestsetFormatError) as exc:
        validate_testset(data)
    message = str(exc.value)
    assert "第 2 条" in message and "g02" in message


# ------------------------------------------------------------ 题组通过判定


def test_group_passes_when_every_turn_passes():
    results = [{"status": "pass"}, {"status": "pass"}]
    assert judge_group(results) == "pass"


def test_group_fails_when_one_turn_fails():
    results = [{"status": "pass"}, {"status": "fail"}]
    assert judge_group(results) == "fail"


def test_group_is_error_when_any_turn_errors():
    results = [{"status": "pass"}, {"status": "error"}]
    assert judge_group(results) == "error"


def test_group_is_error_when_empty():
    assert judge_group([]) == "error"


# ------------------------------------------------------------ no_answer 判定


@pytest.mark.parametrize(
    "answer",
    [
        "抱歉，在知识库中未找到与您问题相关的信息。",
        "知识库中没有相关记录。",
        "参考资料依据不足，无法确定。",
        "这个问题无法回答。",
    ],
)
def test_no_answer_keywords_hit(answer):
    assert has_no_answer_statement(answer) is True


@pytest.mark.parametrize(
    "answer",
    ["员工每年享有 5 天带薪年假。", "", "根据[1]，年假为5天"],
)
def test_no_answer_keywords_miss(answer):
    assert has_no_answer_statement(answer) is False


def test_no_answer_turn_passes_on_keyword():
    result = judge_turn("no_answer", answer="未找到相关信息")
    assert result["status"] == "pass"


def test_no_answer_turn_fails_without_keyword():
    """no_answer 题如果编了一个答案，判定为不通过"""
    result = judge_turn("no_answer", answer="公司有五层食堂，午餐免费。")
    assert result["status"] == "fail"


# ------------------------------------------------------------ 单问分数判定


def test_turn_passes_at_thresholds():
    result = judge_turn("single_hop", scores={"faithfulness": 0.8, "context_recall": 0.8})
    assert result["status"] == "pass"


@pytest.mark.parametrize(
    "scores",
    [
        {"faithfulness": 0.79, "context_recall": 1.0},
        {"faithfulness": 1.0, "context_recall": 0.79},
    ],
)
def test_turn_fails_below_threshold(scores):
    assert judge_turn("single_hop", scores=scores)["status"] == "fail"


def test_turn_missing_score_is_error_not_fail():
    """分数缺失算"出错"，不能算成"不通过"（PRD 8.5.5）"""
    result = judge_turn("single_hop", scores={"faithfulness": 0.9})
    assert result["status"] == "error"
    assert "context_recall" in result["reason"]


def test_turn_nan_score_is_error():
    result = judge_turn(
        "single_hop", scores={"faithfulness": float("nan"), "context_recall": 0.9}
    )
    assert result["status"] == "error"


def test_turn_error_takes_priority():
    result = judge_turn(
        "single_hop",
        scores={"faithfulness": 1.0, "context_recall": 1.0},
        error="调用超时",
    )
    assert result["status"] == "error"
    assert result["reason"] == "调用超时"


# ---------------------------------------------------------------- 达标判断


def test_meets_target_9_of_10():
    assert meets_target(9, 10) is True


def test_meets_target_8_of_10():
    assert meets_target(8, 10) is False


def test_meets_target_scales_with_size():
    assert meets_target(18, 20) is True
    assert meets_target(17, 20) is False


def test_meets_target_without_any_group():
    assert meets_target(0, 0) is False


# ---------------------------------------------------------------- 平均分


def test_average_scores_ignores_missing():
    turns = [
        {"scores": {"faithfulness": 1.0, "answer_relevancy": 0.5,
                    "context_precision": 0.5, "context_recall": 0.0}},
        {"scores": {"faithfulness": 0.0, "answer_relevancy": 1.0,
                    "context_precision": None, "context_recall": 1.0}},
        {"scores": {"faithfulness": float("nan"), "answer_relevancy": 1.0}},
    ]

    averages = average_scores(turns)

    assert averages["faithfulness"] == pytest.approx(0.5)  # NaN 不参与
    assert averages["answer_relevancy"] == pytest.approx(0.8333, abs=1e-3)  # (0.5+1+1)/3
    assert averages["context_precision"] == pytest.approx(0.5)  # None 不参与
    assert averages["context_recall"] == pytest.approx(0.5)


def test_average_scores_without_data():
    averages = average_scores([{"scores": {}}])
    assert all(value is None for value in averages.values())


def test_normalize_scores_maps_ragas_internal_names():
    """RAGAS 的 context_precision 内部名是 llm_context_precision_with_reference，必须映射对"""
    raw = {
        "faithfulness": 0.9,
        "answer_relevancy": 0.8,
        "llm_context_precision_with_reference": 0.7,
        "context_recall": 0.6,
    }

    scores = normalize_scores(raw)

    assert scores == {
        "faithfulness": 0.9,
        "answer_relevancy": 0.8,
        "context_precision": 0.7,
        "context_recall": 0.6,
    }


def test_normalize_scores_keeps_missing_as_none():
    scores = normalize_scores({"faithfulness": float("nan")})

    assert set(scores) == {
        "faithfulness",
        "answer_relevancy",
        "context_precision",
        "context_recall",
    }
    assert all(value is None for value in scores.values())


def test_metric_aliases_cover_real_ragas_names():
    """直接拿 ragas 真实的指标名比对，防止再出现"检索精度无数据"（不联网）"""
    from ragas.metrics import (
        Faithfulness,
        LLMContextPrecisionWithReference,
        LLMContextRecall,
        ResponseRelevancy,
    )

    for metric_class in (
        Faithfulness,
        ResponseRelevancy,
        LLMContextPrecisionWithReference,
        LLMContextRecall,
    ):
        assert metric_class().name in RAGAS_METRIC_ALIASES


def test_target_text_scales_with_size():
    assert target_text(10) == "9/10"
    assert target_text(20) == "18/20"


def test_sanitize_message_hides_urls_keys_and_paths():
    """报告要提交到仓库，接口地址/疑似密钥/本机路径都必须被抹掉"""
    raw = (
        "BadRequestError: key sk-abc123456789 failed at "
        "https://internal-gateway.example.com/v1/chat/completions "
        f"{REPO_ROOT}/backend/eval/run_ragas.py"
    )

    cleaned = sanitize_message(raw)

    assert "sk-abc123456789" not in cleaned
    assert "https://internal-gateway" not in cleaned
    assert str(REPO_ROOT) not in cleaned
    assert "BadRequestError" in cleaned  # 错误类型要保留，便于判断


# ------------------------------------------------------ 打分失败重试（g06/h03）


def test_missing_required_scores():
    assert missing_required_scores({"faithfulness": 0.9, "context_recall": 0.9}) == []
    assert missing_required_scores({"faithfulness": 0.9}) == ["context_recall"]
    assert missing_required_scores(
        {"faithfulness": float("nan"), "context_recall": 0.9}
    ) == ["faithfulness"]


def test_score_with_retry_succeeds_first_time():
    calls = []

    def scorer(attempt):
        calls.append(attempt)
        return {"faithfulness": 0.9, "context_recall": 0.9}

    assert score_with_retry(scorer)["faithfulness"] == 0.9
    assert calls == [1]


def test_score_with_retry_retries_after_missing_score():
    """裁判模型偶发解析失败会返回空分数，重试应能拿到真实分数"""
    calls = []

    def scorer(attempt):
        calls.append(attempt)
        if attempt == 1:
            return {"faithfulness": None, "context_recall": 0.9}
        return {"faithfulness": 0.88, "context_recall": 0.9}

    scores = score_with_retry(scorer)

    assert calls == [1, 2]
    assert scores["faithfulness"] == 0.88


def test_score_with_retry_retries_after_exception():
    calls = []

    def scorer(attempt):
        calls.append(attempt)
        if attempt == 1:
            raise ValueError("裁判解析失败")
        return {"faithfulness": 0.8, "context_recall": 0.8}

    scores = score_with_retry(scorer)

    assert calls == [1, 2]
    assert scores["context_recall"] == 0.8


def test_score_with_retry_raises_after_all_attempts():
    def scorer(attempt):
        return {"faithfulness": None, "context_recall": None}

    with pytest.raises(ScoringError) as exc:
        score_with_retry(scorer)

    assert "已尝试 2 次" in str(exc.value)
    assert "faithfulness" in str(exc.value)


def test_score_with_retry_raises_when_always_failing():
    def scorer(attempt):
        raise RuntimeError("接口异常")

    with pytest.raises(ScoringError) as exc:
        score_with_retry(scorer)

    assert "RuntimeError" in str(exc.value)
