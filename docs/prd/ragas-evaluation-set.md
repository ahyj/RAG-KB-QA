# RAGAS 评测集 需求问答

分支：`feature/ragas-evaluation-set`
状态：已实现（v0.8.0–v0.8.3）。实现与本文的差异以 `backend/eval/README.md` 为准，主要是：ragas 实际用 0.3.1（0.4.4 会升级现有依赖，经用户确认改用）；裁判实际为 `.env` 中当前配置的 GLM-5.3-Flash。

## 1. 要做什么？

在已有的检索评测脚本 `backend/eval_retrieval.py` 基础上，增加对**回答质量**的评测：
1. 用 RAGAS 根据文档自动生成候选题目；
2. 用户从候选题中人工挑选，组成正式评测集；
3. 让系统逐题作答，再用 RAGAS 打分，输出报告。

`eval_retrieval.py` 保持不变。

## 2. 题目从哪来？

**问：** 手写还是自动生成？
**答：** 用 RAGAS 自带的测试集生成功能自动生成，之后由用户人工挑选。

**问：** 自动生成能覆盖验收要求的四类题吗？
**答：** 不能全部覆盖：
| 题型 | 自动生成能力 | 处理方式 |
|------|------|------|
| 直接查找 | 能（单段问题） | 自动生成，人工挑选 |
| 跨段归纳 | 能（多段问题） | 自动生成，人工挑选 |
| 连续追问 | 基本不能 | 用户在评测集文件里手动补充题组 |
| 文档中无答案 | 不能 | 用户手动补充 |

已确认：后两类由用户手动补充。

## 3. 用哪些文档？

**答：** 用仓库自带的 `docs/sample-documents`，内容可以公开，题目和结果都可以提交到仓库。
文档包含 txt、md、pdf、docx、xlsx、html 等格式，生成题目时复用系统现有的文档解析代码（`document_parser.py`）提取文字，保证与系统入库时看到的内容一致。

注意：`document_parser.py` 不支持 xlsx，系统也无法上传它，所以 `产品目录与价格表.xlsx` 不参与出题；`generate_docs.py` 是生成样例文档的脚本，也要排除。

## 4. 裁判模型怎么配置？

**问：** 裁判模型要在系统里配置吗？
**答：** 裁判只在运行评测脚本时使用，问答系统本身不会调用它。按要求统一从 `backend/.env` 读取：
- 裁判和题目生成直接使用现有的 `LLM_*`（DeepSeek）；
- 需要向量的指标直接使用现有的 `EMBEDDING_*`（百炼）；
- 不新增环境变量。如果以后要换成别的裁判模型，再另行讨论。

已知影响：DeepSeek 给自己的回答打分，分数可能偏高。

## 5. 评哪些指标？

| 指标 | 含义 |
|------|------|
| faithfulness（忠实度） | 回答是否都有检索到的原文支撑，是否编造 |
| answer_relevancy（相关性） | 回答是否在回应问题 |
| context_precision（检索精度） | 检索结果中有用的原文是否排在前面 |
| context_recall（检索召回） | 标准答案需要的原文是否被检索到 |

## 6. 怎样算一道题"通过"？

CLAUDE.md 的规则：回答意思正确，且引用的原文确实支持回答，才算通过；无答案题要明确说明依据不足，不能编造；连续追问一组内每题都对才算通过；目标为每轮至少 9/10 通过。

已确认的分数线：faithfulness ≥ 0.8 且 context_recall ≥ 0.8 算通过。无答案题不用分数判断，检查回答中是否明确表示依据不足。RAGAS 分数只用来辅助，最终结果以人工核对引用为准。

## 7. 流程和文件

```
① 生成候选题  backend/eval/generate_testset.py → backend/eval/data/candidates.json
② 用户挑选、补题   → backend/eval/data/testset.json（每轮 10 题或题组）
③ 系统作答    backend/eval/run_ragas.py：逐题调用 RAGPipeline，同一题组的问题放在同一对话里
④ 打分出报告  → backend/eval/reports/<日期>.md + .json（每题分数、通过与否、总通过数）
```

前提：样例文档已上传入库，数据库、Redis、外网和 API Key 都可用。

## 8. 依赖

新增 `ragas`。当前最新版为 0.4.4（2026-12 查询）。项目已固定 `langchain==0.3.13`、`langchain-openai==0.2.14`、`openai>=1.58.1`，**尚未验证 ragas 0.4.4 与这几个版本能否同时安装**。开发者需先在独立虚拟环境里执行 `pip install ragas==0.4.4 -r requirements.txt`：
- 能装上：在 requirements.txt 中固定 `ragas==0.4.4`；
- 有冲突：停下来，把冲突信息报给用户，由用户决定是降级 ragas 还是升级 LangChain，不得自行改动现有依赖版本。

## 8.5 开发说明（给开发者）

以下内容根据现有代码核对得出，开发时必须遵守。

### 8.5.1 文件清单

| 文件 | 作用 |
|------|------|
| `backend/eval/__init__.py` | 空文件 |
| `backend/eval/judge.py` | 根据 `app.core.config.get_settings()` 的 `LLM_*` / `EMBEDDING_*` 构造 RAGAS 所需的 LLM 和 Embedding 对象，供下面两个脚本共用 |
| `backend/eval/generate_testset.py` | 生成候选题 |
| `backend/eval/run_ragas.py` | 作答、打分、出报告 |
| `backend/eval/data/candidates.json` | 自动生成的候选题（提交到仓库） |
| `backend/eval/data/testset.json` | 用户挑好的正式评测集（提交到仓库） |
| `backend/eval/reports/` | 评测报告（提交到仓库，作为每轮结果记录） |
| `backend/tests/test_eval_ragas_offline.py` | 离线单元测试，见 8.5.6 |

两个脚本都在 `backend/` 目录下用 `python -m eval.xxx` 运行，参考 `eval_retrieval.py` 的写法：结束时 `await engine.dispose()`。

### 8.5.2 模型接入（judge.py）

- 只读 `.env` 中现有的配置项，不新增变量，不在代码里写死地址、模型名或密钥；
- 接入方式：使用 OpenAI 兼容接口，`base_url` / `api_key` / `model` 取自 settings；
- 裁判调用使用 `temperature=0`，让同一份输入的打分尽量稳定；
- 配置缺失时直接报错退出，并说明缺少哪一项。

### 8.5.3 生成候选题（generate_testset.py）

1. 遍历 `docs/sample-documents`，用 `get_file_type` + `parse_document` 提取文字，跳过不支持的文件并打印跳过原因；
2. 转换成 RAGAS 的文档对象，文件名写进 metadata；
3. 调用 RAGAS 的测试集生成功能，默认生成 30 题，数量用命令行参数 `--size` 调整；
4. 要求生成的题目和答案使用中文（如果 RAGAS 提供 prompt 语言适配功能就用它；没有就在报告中说明生成结果的语言情况）；
5. 输出 `candidates.json`，每题字段：

```json
{
  "id": "c001",
  "type": "single_hop | multi_hop",
  "question": "……",
  "reference": "标准答案",
  "reference_contexts": ["答案依据的原文"],
  "source_files": ["员工手册.txt"]
}
```

`candidates.json` 已存在时，不加 `--force` 就不覆盖，避免误删人工整理过的结果。

### 8.5.4 正式评测集格式（testset.json）

由用户从候选题复制并补题。一条记录是一道“题组”，单题就是只有一问的题组：

```json
[
  {
    "id": "g01",
    "type": "single_hop | multi_hop | follow_up | no_answer",
    "turns": [
      {
        "question": "……",
        "reference": "标准答案；no_answer 题写“文档中无相关信息”",
        "reference_contexts": ["……"]
      }
    ]
  }
]
```

- `follow_up` 有 2–3 个 turns，其余类型只有 1 个；
- `no_answer` 的 `reference_contexts` 为空数组；
- 脚本读取时要检查格式（类型是否合法、turns 是否为空、字段是否齐全），出错时指出是哪一条，然后退出。

### 8.5.5 作答与打分（run_ragas.py）

**作答方式必须和真实使用一致，有 3 个坑：**

1. **不要用 `RAGPipeline.ask()`**：它会先查 Redis 语义缓存，命中后直接返回旧答案，并且 `search_results` 为空，打分就失真了。正确做法是调用 `pipeline.search(question)`，再自己生成回答；
2. **连续追问必须带历史**：真实对话走的是 `app/api/conversations.py` 里的 `_generate_with_history(question, chunks, history)`。评测时同一题组的历史要在内存中按顺序累积（构造带 `role` / `content` 的对象传进去），不写数据库，不创建会话，也不污染测试数据。单题也走同一个函数（历史为空），保证全部题目的回答逻辑一致；
3. **送给裁判的原文要用完整片段**：取 `pipeline.search_results_detail` 中每条的 `content`。不要用 `citations` 里的 `content_summary`，那只有前 100 字。

注意：`_generate_with_history` 以下划线开头，是私有函数。可以直接导入；如果改为公开函数，必须先问用户。另外，系统检索时只使用当前这一句问题，不带历史。所以“它指的是什么”这类追问可能检索不到内容，这是系统本身的行为，评测要如实反映，**不要在评测脚本里修补**。

**打分：**
- 每一问都计算第 5 节的 4 个指标；
- `no_answer` 题不计算 RAGAS 指标，改用关键词判断：回答中包含“未找到”“没有相关”“依据不足”“无法回答”等任一词就算通过（关键词列表写成常量，放在脚本顶部）；
- 通过规则：faithfulness ≥ 0.8 且 context_recall ≥ 0.8（阈值写成常量）；题组内每问都通过，题组才算通过；
- 某一问调用失败（超时、接口报错）时，记为“出错”而不是“不通过”，并在报告中单独列出，继续跑后面的题。

**报告：** 写入 `eval/reports/<YYYYMMDD-HHMM>.json` 和同名 `.md`：
- 开头：时间、模型名（来自 .env，**不能写密钥**）、通过数 / 总组数、是否达到 9/10；
- 每组：类型、每问的问题、回答、引用文件名、4 项分数、是否通过；
- 4 项指标的平均分。

**退出码：** 达到 9/10 时为 0，否则为 1。

### 8.5.6 测试

`backend/tests/test_eval_ragas_offline.py` 不联网、不连接数据库，覆盖以下内容：
- testset.json 格式校验（合法与非法各至少一例）；
- 题组通过判定（全部通过、一问不通过、出错、no_answer 关键词）；
- 达标判断（9/10、8/10）。

所以判定逻辑要写成不依赖网络的纯函数，方便测试。

### 8.5.7 验收方法

1. 上传 `docs/sample-documents` 中除 xlsx 外的文档，等待它们的状态变为 completed；
2. 运行 `python -m eval.generate_testset`，确认 candidates.json 是中文，且每题带来源文件；
3. 用户挑题，组成 testset.json（10 组）；
4. 运行 `python -m eval.run_ragas`，生成报告；
5. 运行 `pytest tests/test_eval_ragas_offline.py`，全部通过；
6. 按 CLAUDE.md 的流程：代码审查 → 测试 → 版本管理。

## 9. 不做的事

- 不改问答系统的业务逻辑；
- 不在前端增加评测页面；
- 不使用其他裁判模型，不新增环境变量；
- 不修改现有依赖的版本；
- 不修复评测中发现的系统问题（例如追问检索不到内容）：只记录到报告里，由用户另行决定。

## 10. 风险

- 每次生成题目和打分都要调用模型，会产生 API 费用；
- 自动生成的题目可能有错，需要人工把关；
- 同一个模型自己打分，结果可能偏宽松。
