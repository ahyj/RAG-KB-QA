"""
任务 B 评测脚本的自检（离线，不连库、不调模型）

只验证 eval_retrieval.judge() 这段纯逻辑：命中判定与引用判定是否按预期工作。
真实检索质量需要数据库与外部模型，见 eval_retrieval.py 文件头部前置条件。
"""
from eval_retrieval import CASES, EvalCase, judge


def test_cases_count_in_range():
    """验收要求固定 5–10 条样例"""
    assert 5 <= len(CASES) <= 10


def test_cases_are_unique():
    assert len({c.question for c in CASES}) == len(CASES)


def test_judge_hit_and_correct_citation():
    case = EvalCase("年假多少天", "员工手册.txt", ["年假"])
    result = [{"content": "员工每年享有带薪年假 10 天", "filename": "员工手册.txt"}]
    hit, cite, _ = judge(case, result)
    assert hit == "命中"
    assert cite == "引用正确"


def test_judge_miss_when_keyword_absent():
    case = EvalCase("年假多少天", "员工手册.txt", ["年假"])
    result = [{"content": "本制度与休假无关", "filename": "员工手册.txt"}]
    hit, _, _ = judge(case, result)
    assert hit == "未命中"


def test_judge_wrong_citation_when_other_file():
    case = EvalCase("年假多少天", "员工手册.txt", ["年假"])
    result = [{"content": "带薪年假 10 天", "filename": "其他文档.txt"}]
    _, cite, _ = judge(case, result)
    assert cite == "引用不正确"


def test_judge_empty_results():
    case = EvalCase("年假多少天", "员工手册.txt", ["年假"])
    hit, cite, _ = judge(case, [])
    assert hit == "未命中"
    assert cite == "引用不正确"
