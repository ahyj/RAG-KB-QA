# 按模型角色统一配置

## 目标

把模型配置名从厂商名称改为调用角色名称。开发者只需在本机 `backend/.env` 配置 LLM、Embedding 和 Rerank 所需的密钥、模型名及接口地址。

## 配置约定

建议使用以下角色名，不在配置变量名中使用 `DEEPSEEK`、`DASHSCOPE` 等厂商名：

```dotenv
LLM_API_KEY=
LLM_MODEL=
LLM_BASE_URL=
EMBEDDING_API_KEY=
EMBEDDING_MODEL=
EMBEDDING_BASE_URL=
RERANK_API_KEY=
RERANK_MODEL=
RERANK_BASE_URL=
```

具体接口地址配置应符合现有服务协议。若某类模型无需独立配置接口地址，可沿用该服务当前固定地址，不增加无用配置项。模型名和密钥按调用角色分别配置，避免因更换厂商而更改配置变量名。

## 安全要求

- 真实模型 API Key 仅保存在本机 `backend/.env`，不得提交到版本控制。
- `backend/.env` 必须被 Git 忽略。若已被跟踪，应停止跟踪该文件，但不得读取、复制或输出其中的真实值。
- `backend/.env.example` 只提供空值或明确的占位符，不得放真实密钥。
- 代码、日志、文档、测试夹具及其他受版本控制文件不得包含真实 API Key。
- 配置缺失或调用失败时，错误信息可以指出缺失的角色配置名，但不得泄露密钥值。

## 实现范围

- 更新配置加载、LLM、Embedding 和 Rerank 调用方，统一使用角色命名。
- 更新 `backend/.env.example` 和相关配置文档。
- 保持 LLM 当前 OpenAI 兼容接口能力，保持 Embedding、Rerank 的请求协议、既有模型行为和向量维度约束。
- 不改数据库、认证或检索逻辑中与模型配置无关的部分。

## 验收标准

1. 三类模型配置均从本机 `backend/.env` 加载，配置变量名不依赖模型厂商。
2. 仓库示例、代码及其他受版本控制文件不含真实模型 API Key；`.env` 未被跟踪且被忽略。
3. 使用合成配置验证三类模型配置加载和对应请求参数，不访问真实模型服务。
4. 相关离线测试通过，配置缺失提示使用新的角色配置名且不泄露密钥。

## 状态

已完成：离线测试见 `backend/tests/test_model_role_config_offline.py`；本机 `.env` 已改用新变量名，并通过 RAGAS 评测实际跑通。
