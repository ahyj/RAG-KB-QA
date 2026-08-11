# RAG-KB-QA 项目交接文档

> 写给下一个接手的新会话：请先完整阅读本文再动手操作。

---

## 一、项目概述

构建一个**企业级 RAG 知识库问答系统**（RAG-KB-QA）。

用户上传知识库文档（PDF/Word/TXT/Markdown/HTML），系统自动分段、向量化存入数据库；用户提问时，系统从知识库检索相关内容，用 DeepSeek 大模型生成带原文引用的回答，类似 ChatGPT 但基于企业自己的知识库。

## 二、用户是谁 & 怎么沟通

- **用户是产品经理，完全不懂技术** — 不要用技术术语
- **任何技术决策必须由你来提供多个方案**，用通俗语言解释利弊，**由用户做最终决定**，不能代劳
- **任何文件创建/修改/删除前，必须先向用户说明并获得明确同意**
- 用户描述需求时用语不专业，要以产品经理思维理解意图

## 三、当前进度总览

| 阶段 | 内容 | 状态 | Git Tag |
|------|------|------|---------|
| 阶段1 | 项目初始化（骨架、Docker、Git） | ✅ 完成 | v1.0 |
| 阶段2 | 用户系统（注册/登录/密码/权限） | ✅ 完成 | v2.0 |
| 阶段3 | 知识库管理（文档解析+分段+向量化） | ✅ 完成 | v0.3.0 |
| 阶段4 | 问答核心（检索+重排序+流式生成） | ✅ 完成 | v0.4.0 |
| 阶段5 | 会话管理（对话CRUD+历史+多轮） | ✅ 完成 | v0.5.0 |
| 阶段6 | 性能优化（缓存+查询重写+索引） | ⏳ 待开始 | - |
| 阶段7 | 最终完善（前端+联调+文档） | ⏳ 待开始 | - |

**当前状态**：后端 API 全部完成，49个测试全部通过。前端（Vue 3 + Element Plus）尚未开始。

## 四、技术栈速览

| 层 | 技术 | 关键信息 |
|----|------|----------|
| 后端 | Python FastAPI | 异步，app入口在 `backend/app/main.py` |
| 数据库 | PostgreSQL + pgvector | 业务数据和向量存在同一数据库 |
| 缓存 | Redis | 安装了但阶段6才真正用 |
| LLM | DeepSeek `deepseek-chat` | API Key 在 `.env` 里 |
| Embedding | 百炼 `text-embedding-v1` | **1536维**（不是1024！），API Key 在 `.env` |
| Rerank | 百炼 `gte-rerank-v2` | **当前返回403（权限问题），代码已做降级处理** |
| 前端 | Vue 3 + Element Plus | **还没开始写** |
| 部署 | Docker Compose | `docker/docker-compose.yml` |
| 版本管理 | Git + Gitee | 仓库 `ahyj159654/RAG-KB-QA` |

## 五、关键文件地图

```
RAG问答/
├── CLAUDE.md              ← 项目规范文档（必读！）
├── HANDOFF.md             ← 本文件
├── backend/
│   ├── .env               ← API Key + 数据库密码（敏感！）
│   ├── requirements.txt   ← Python 依赖
│   ├── app/
│   │   ├── main.py        ← FastAPI 入口，注册路由，lifespan
│   │   ├── api/           ← API 路由层
│   │   │   ├── auth.py           ← 注册/登录/改密
│   │   │   ├── knowledge.py      ← 文档上传/列表/删除
│   │   │   ├── qa.py             ← 问答 /ask /stream
│   │   │   └── conversations.py  ← 会话 CRUD + 会话内问答
│   │   ├── core/
│   │   │   ├── config.py   ← 所有配置（环境变量）
│   │   │   ├── database.py ← 数据库连接/初始化
│   │   │   ├── security.py ← JWT + 密码哈希
│   │   │   ├── auth_deps.py← get_current_user / require_admin
│   │   │   └── init_admin.py← admin/123456 自动创建
│   │   ├── models/         ← 数据模型
│   │   │   ├── user.py            ← User (admin/user角色)
│   │   │   ├── document.py        ← Document + DocumentChunk (含向量)
│   │   │   └── conversation.py    ← Conversation + Message
│   │   ├── schemas/        ← Pydantic 请求/响应模型
│   │   └── services/       ← 业务逻辑层
│   │       ├── document_parser.py    ← PDF/Word/TXT/MD/HTML 解析
│   │       ├── embedding_service.py  ← 百炼 Embedding API
│   │       ├── knowledge_service.py  ← 分段+文档处理Pipeline
│   │       ├── search_service.py     ← 混合检索(向量+BM25+RRF)
│   │       ├── rerank_service.py     ← 重排序(当前403，已降级)
│   │       ├── llm_service.py        ← DeepSeek 流式/非流式
│   │       ├── rag_pipeline.py       ← RAG 编排器
│   │       └── conversation_service.py← 会话+消息管理
│   ├── tests/
│   │   ├── conftest.py         ← pytest 配置（共享client等）
│   │   ├── test_auth.py        ← 11个测试
│   │   ├── test_knowledge.py   ← 18个测试
│   │   ├── test_qa.py          ← 8个测试
│   │   └── test_conversations.py← 12个测试
│   └── uploads/                ← 上传的文档存放处
├── frontend/                   ← Vue 3前端（空骨架，未开发）
└── docker/
    └── docker-compose.yml      ← PostgreSQL+pgvector + Redis
```

## 六、开发和测试命令

```bash
# 进入项目目录
cd "e:/developProject/VSCode/RAG问答"

# 激活虚拟环境（位于项目根目录 .venv）
.venv/Scripts/activate

# 跑全部测试（从项目根运行）
PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/ -v

# 跑单个测试文件
PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_qa.py -v

# 跑特定测试（用 -k 过滤）
PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/ -v -k "not (upload or stream)"

# 手动跑 Python 脚本
PYTHONUTF8=1 PYTHONPATH="e:/developProject/VSCode/RAG问答/backend" .venv/Scripts/python.exe -c "..."
```

**重要：** 测试必须从项目根目录 `e:/developProject/VSCode/RAG问答` 运行，PYTHONPATH 需要指向 backend 目录。

## 七、踩过的坑（绝对不要再踩）

### 坑1：向量维度 1024 ≠ 1536
- **问题**：.env 里配的 `VECTOR_DIMENSION=1024`，但百炼 `text-embedding-v1` 实际返回 **1536维** 向量
- **结果**：向量写入数据库时报错 `expected 1024 dimensions, not 1536`
- **教训**：改了 `config.py` 中的 `VECTOR_DIMENSION` 和数据库表结构。**永远不要假设向量维度，以 API 实际返回为准。**

### 坑2：bcrypt 版本必须为 4.x
- **问题**：`requirements.txt` 里如果写 `bcrypt>=4.0`，pip 会装 5.x，但 `passlib 1.7.4` 不兼容 bcrypt 5.x
- **结果**：`AttributeError: module 'bcrypt' has no attribute '__about__'`
- **正确写法**：`bcrypt==4.2.1`（精确锁定版本！）

### 坑3：Windows 异步事件循环
- **问题**：Windows 默认使用 `ProactorEventLoop`，与 asyncpg 不兼容
- **结果**：测试全挂，`Event loop is closed` 错误
- **解决**：`conftest.py` 里设置了 `WindowsSelectorEventLoopPolicy`，且 `event_loop` 和 `shared_client` 都是 session 级别的 fixture

### 坑4：.env 路径问题
- **问题**：`config.py` 里 `env_file = ".env"` 是相对路径，测试从项目根运行时会找不到 `backend/.env`
- **解决**：改为基于 `__file__` 计算绝对路径（见 `config.py` 顶部 `_BACKEND_DIR` 计算）

### 坑5：管理员未写入数据库
- **问题**：lifespan 中 `init_admin_user()` 创建了 admin 但没 commit，导致 admin 登录返回 401
- **解决**：lifespan 中加了 `await db.commit()`

### 坑6：pgvector 传参格式
- **问题**：Python list 直接传给 SQL 的 `:query_vector` 参数会报错 `expected str, got list`
- **解决**：向量必须转成字符串格式：`"[" + ",".join(str(v) for v in query_vector) + "]"`

### 坑7：重排序 API 返回 403
- **问题**：百炼 `gte-rerank-v2` 返回 `AccessDenied`，可能该账号没有重排序权限
- **解决**：RAG Pipeline 里加重排序失败降级——检索结果直接用于生成

### 坑8：get_current_user 返回 dict 不是 User 对象
- **问题**：`auth_deps.py` 的 `get_current_user` 返回的是 dict（`{"user_id": ..., "username": ...}`），不是 SQLAlchemy User 对象
- **结果**：新写的代码用 `user.id` 时报 `'dict' object has no attribute 'id'`
- **正确用法**：用 `user["user_id"]`、`user["username"]`

### 坑9：SQLAlchemy 懒加载在异步下报错
- **问题**：异步 session 中访问未预加载的关系（如 `conv.messages`）会触发懒加载查询，导致 `MissingGreenlet` 错误
- **解决**：用 `selectinload()` 预加载关联数据

## 八、下一步：阶段6 计划

阶段6 需要做这些事（按优先级）：

1. **Redis 语义缓存**：相似问题直接返回缓存答案，减少 API 调用成本
2. **数据库索引优化**：给常用查询字段加索引，提升检索速度
3. **查询重写**：用 LLM 把用户口语化问题转成更精准的检索查询
4. **前端开发**：Vue 3 + Element Plus，实现知识库管理页面、问答页面、会话列表页面

**开始前需要做的事：**
- 确保 Docker 容器在运行（`docker compose -f docker/docker-compose.yml up -d`）
- 确保 `.env` 里的 API Key 有效
- 跑一次全部测试确认环境正常

## 九、Git 仓库信息

- **平台**：Gitee
- **仓库**：`ahyj159654/RAG-KB-QA`
- **远程地址**：`https://gitee.com/ahyj159654/RAG-KB-QA.git`
- **当前分支**：`master`
- **最新 tag**：`v0.5.0`
- **最新 commit**：`3a8fd3c`

## 十、API Key 信息

| Key | 用途 | 状态 |
|-----|------|------|
| `DASHSCOPE_API_KEY` | 百炼 Embedding + Rerank | ✅ Embedding 可用，Rerank 403 |
| `DEEPSEEK_API_KEY` | DeepSeek LLM 对话 | ✅ 可用 |

两个 Key 都在 `backend/.env` 里，**不要泄露到公开仓库**。
