# RAG-KB-QA 项目交接文档

> 写给下一个接手的新会话：请先完整阅读本文再动手操作。

---

## 一、项目概述

构建一个**企业级 RAG 知识库问答系统**（RAG-KB-QA）。

用户上传知识库文档（PDF/Word/TXT/Markdown/HTML），系统自动分段、向量化存入数据库；用户提问时，系统从知识库检索相关内容，用 DeepSeek 大模型生成带原文引用的回答，类似 ChatGPT 但基于企业自己的知识库。

---

## 二、用户是谁 & 怎么沟通

- 用户目标、贡献边界和沟通方式以根目录 `CLAUDE.md` 为准（汇报用通俗语言）
- **任何技术决策必须由你来提供多个方案**，用通俗语言解释利弊，**由用户做最终决定**，不能代劳
- **任何文件创建/修改/删除前，必须先向用户说明并获得明确同意**
- 用户描述需求时用语不专业，要以产品经理思维理解意图

---

## 三、当前进度总览

| 阶段 | 内容 | 状态 | Git Tag |
|------|------|------|---------|
| 阶段1 | 项目初始化（骨架、Docker、Git） | ✅ 完成 | v1.0 |
| 阶段2 | 用户系统（注册/登录/密码/权限） | ✅ 完成 | v2.0 |
| 阶段3 | 知识库管理（文档解析+分段+向量化） | ✅ 完成 | v0.3.0 |
| 阶段4 | 问答核心（检索+重排序+流式生成） | ✅ 完成 | v0.4.0 |
| 阶段5 | 会话管理（对话CRUD+历史+多轮） | ✅ 完成 | v0.5.0 |
| 阶段6 | 性能优化（缓存+查询重写+索引） | ✅ 完成 | v0.6.0 |
| 阶段7 | 前端开发（Vue3+页面+联调） | ✅ 完成 | v0.7.0 |
| 阶段8 | 知识库管理优化（去重+源文档查看+安全修复） | ✅ 完成 | v0.7.1 |
| — | 更换向量/重排序模型、异常处理统一 | ✅ 完成 | v0.7.2 |
| — | 模型配置按角色命名（LLM/EMBEDDING/RERANK）、前端新版界面 | ✅ 完成 | （master 合并，未打 tag） |
| 阶段9 | RAGAS 回答质量评测（出题/作答/打分/报告） | ✅ 完成 | v0.8.0–v0.8.3 |

**近期修复（v0.7.1）**：
- 知识库文档列表：按 ID 升序排列，同名文件去重（每文件只保留最新版本）
- 新增查看源文档功能：PDF 用浏览器预览、HTML 渲染展示、TXT/MD/DOCX 原格式文本
- 新增数据库去重清理脚本 `backend/cleanup_duplicates.py`
- Element Plus 中文语言包配置（修复删除弹窗确认/取消乱码、分页文字显示问题）
- 启动脚本 `start.sh` / `stop.sh`：docker 改为 docker.exe，修复 WSL bash 下找不到 docker 的问题
- 安全修复：上传文件名路径遍历防护、HTML 文档查看 iframe sandbox 限制
- 上传查重覆盖所有状态（不再排除处理失败的文档）

**当前状态**：项目主体已全部完成，共 174 个测试。RAGAS 评测基础套连续两次 9/10（人工核对 10/10），详见 `backend/eval/README.md`；需求见 `docs/prd/ragas-evaluation-set.md`。

---

## 四、技术栈速览

| 层 | 技术 | 关键信息 |
|----|------|----------|
| 后端 | Python FastAPI | 异步，app入口在 `backend/app/main.py` |
| 数据库 | PostgreSQL + pgvector | 业务数据和向量存在同一数据库 |
| 缓存 | Redis | **阶段6已启用**，语义缓存+会话缓存 |
| LLM | 当前 `GLM-5.3-Flash`（智谱，OpenAI 兼容） | `LLM_*`，在 `backend/.env` |
| Embedding | 当前本地 `text-embedding-bge-m3`（`127.0.0.1:1234`） | `EMBEDDING_*`；**1024 维**，与数据库列一致 |
| Rerank | 当前 `BAAI/bge-reranker-v2-m3`（硅基流动 `/v1/rerank`） | `RERANK_*` |
| 评测 | `ragas==0.3.1` + `rapidfuzz` | 裁判复用 `LLM_*` / `EMBEDDING_*` |
| 前端 | Vue 3 + Element Plus | 4 个页面（登录/注册/知识库/会话），问答在会话详情页 |
| 部署 | Docker Compose | `docker/docker-compose.yml` |
| 版本管理 | Git + Gitee | 仓库 `ahyj159654/RAG-KB-QA` |

---

## 五、关键文件地图

```
RAG问答/
├── CLAUDE.md              ← 项目规范文档（必读！）
├── README.md              ← 项目说明（给非技术人员看）
├── start.sh / stop.sh     ← 本机一键启停脚本（已被 .gitignore 忽略，不在仓库里）
├── backend/
│   ├── .env               ← API Key + 数据库密码（敏感！不提交）
│   ├── .env.example       ← 配置示例
│   ├── requirements.txt   ← Python 依赖
│   ├── cleanup_duplicates.py ← 数据库去重清理脚本（v0.7.1新增）
│   ├── eval_retrieval.py  ← 纯检索评测脚本
│   ├── eval/              ← RAGAS 回答质量评测（说明见 eval/README.md）
│   ├── app/
│   │   ├── main.py        ← FastAPI 入口，注册路由，lifespan
│   │   ├── api/           ← API 路由层
│   │   │   ├── auth.py           ← 注册/登录/改密
│   │   │   ├── knowledge.py      ← 文档上传/列表/删除/内容查看/文件下载
│   │   │   ├── qa.py             ← 问答 /ask /stream（含缓存保存）
│   │   │   └── conversations.py  ← 会话 CRUD + 会话内问答（含缓存）
│   │   ├── core/
│   │   │   ├── config.py   ← 所有配置（环境变量）
│   │   │   ├── database.py ← 数据库连接/初始化（含阶段6新增索引）
│   │   │   ├── security.py ← JWT + 密码哈希
│   │   │   ├── auth_deps.py← get_current_user / require_admin
│   │   │   └── init_admin.py← admin/123456 自动创建
│   │   ├── models/         ← 数据模型
│   │   │   ├── user.py            ← User (admin/user角色)
│   │   │   ├── document.py        ← Document + DocumentChunk (含向量，含新索引)
│   │   │   └── conversation.py    ← Conversation + Message (含新索引)
│   │   ├── schemas/        ← Pydantic 请求/响应模型
│   │   │   └── qa.py             ← 含 from_cache 字段
│   │   └── services/       ← 业务逻辑层
│   │       ├── document_parser.py    ← PDF/Word/TXT/MD/HTML 解析
│   │       ├── embedding_service.py  ← 百炼 Embedding API
│   │       ├── knowledge_service.py  ← 分段+文档处理Pipeline+去重
│   │       ├── search_service.py     ← 混合检索(向量+BM25+RRF)
│   │       ├── rerank_service.py     ← 重排序（失败时降级为直接用检索结果）
│   │       ├── llm_service.py        ← DeepSeek + 查询重写
│   │       ├── rag_pipeline.py       ← RAG 编排器（含缓存+重写）
│   │       ├── cache_service.py      ← Redis 语义缓存（阶段6新增）
│   │       └── conversation_service.py← 会话+消息管理
│   ├── tests/                  ← 共 174 个测试（含 *_offline.py 离线测试，不需联网）
│   └── uploads/                ← 上传的文档存放处
├── frontend/                   ← **Vue 3 前端（阶段7完成）**
│   ├── package.json
│   ├── vite.config.js          ← Vite 配置（含 /api 代理到 8000）
│   └── src/
│       ├── main.js             ← 入口：挂载 ElementPlus+中文语言包+Pinia+Router
│       ├── App.vue
│       ├── router/index.js     ← 路由+登录守卫
│       ├── stores/user.js      ← 用户状态（Pinia）
│       ├── api/                ← 后端接口封装
│       │   ├── index.js        ← Axios 实例（Token注入+401拦截）
│       │   ├── auth.js         ← 登录/注册/改密 API
│       │   ├── knowledge.js    ← 文档上传/列表/内容/文件/删除 API
│       │   ├── qa.js           ← 问答（非流式+流式SSE）API
│       │   └── conversations.js← 会话 CRUD + 会话内问答 API
│       ├── components/
│       │   └── AppLayout.vue   ← 侧边栏布局（导航+用户菜单+改密）
│       └── views/
│           ├── Login.vue       ← 登录页
│           ├── Register.vue    ← 注册页
│           ├── Knowledge.vue   ← 知识库管理（含查看源文档弹窗）
│           ├── Conversations.vue← 会话列表（新建/重命名/删除/分页）
│           └── ConversationDetail.vue← 会话详情/智能问答（首页 /qa 也指向它）
├── docs/
│   ├── HANDOFF.md              ← 本文件
│   ├── prd/                    ← 功能需求文档
│   └── sample-documents/       ← 公开示例文档（随仓库提交，评测用；xlsx 系统不支持）
│       ├── 员工手册.txt             ← TXT：入职/考勤/假期/薪酬
│       ├── 信息安全管理制度.txt     ← TXT：密码/数据/网络/安全事件
│       ├── 费用报销管理办法.txt     ← TXT：差旅/报销/审批
│       ├── 项目管理制度.md          ← Markdown：项目立项/执行/考核
│       ├── 会议纪要模板.html        ← HTML：Q3产品规划会议纪要
│       ├── 产品目录与价格表.xlsx    ← Excel：12款产品+价格说明
│       ├── 智能客服系统V3_产品需求文档.docx ← Word：完整PRD
│       └── 2026年度培训计划报告.pdf ← PDF：含页眉页脚+表格
└── docker/
    └── docker-compose.yml      ← PostgreSQL+pgvector + Redis
```

---

## 六、开发和测试命令

### 一键启动/停止

```bash
# 启动整个项目（Docker → 后端 → 前端）
bash start.sh

# 停止所有服务
bash stop.sh
```

### 后端

```bash
# 进入项目目录
cd "e:/developProject/VSCode/RAG问答"

# 激活虚拟环境（位于项目根目录 .venv）
.venv/Scripts/activate

# 启动后端（开发模式）
PYTHONUTF8=1 PYTHONPATH="e:/developProject/VSCode/RAG问答/backend" .venv/Scripts/python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 跑全部测试（从项目根运行）
PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/ -v

# 跑单个测试文件
PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_qa.py -v

# 跑特定测试（用 -k 过滤）
PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/ -v -k "not (upload or stream)"

# 数据库去重清理
PYTHONUTF8=1 PYTHONPATH="e:/developProject/VSCode/RAG问答/backend" .venv/Scripts/python.exe backend/cleanup_duplicates.py

# 手动跑 Python 脚本
PYTHONUTF8=1 PYTHONPATH="e:/developProject/VSCode/RAG问答/backend" .venv/Scripts/python.exe -c "..."
```

**重要：** 测试必须从项目根目录 `e:/developProject/VSCode/RAG问答` 运行，PYTHONPATH 需要指向 backend 目录。

### 前端

```bash
# 进入前端目录
cd "e:/developProject/VSCode/RAG问答/frontend"

# 安装依赖（首次）
npm install

# 启动开发服务器（浏览器打开 http://localhost:3000）
npm run dev

# 生产构建
npm run build
```

前端开发服务器会自动把 `/api` 请求代理到后端 `http://localhost:8000`（配置在 `vite.config.js` 里）。

### Docker

```bash
# 启动数据库和缓存
docker compose -f docker/docker-compose.yml up -d

# 查看运行状态
docker ps

# 停止
docker compose -f docker/docker-compose.yml down
```

### 查看数据库内容

```bash
# 命令行方式（用户名为 ragbkb，非 postgres）
docker exec -it ragkb-postgres psql -U ragbkb -d rag_kb_qa

# 进去后可以跑 SQL，例如：
SELECT id, filename, status FROM documents ORDER BY id;
```

也可以用 VS Code 的 Database Client 插件连接 `localhost:5433`，用户名 `ragbkb`，密码在 `backend/.env` 的 `DB_PASSWORD` 字段。

> 注意：宿主机 5432 端口被本机 PostgreSQL 18 服务（`postgresql-x64-18`）占用，所以 Docker 里的 PostgreSQL 映射到 **5433**，不要改回 5432。

---

## 七、踩过的坑（绝对不要再踩）

### 坑1：向量维度必须与模型实际输出一致
- **问题**：项目最初按 1536 维建库并请求 `dimensions=1536`，换成 `qwen3.7-text-embedding-flash` 后发现该模型最大只支持 **1024 维**（请求 1536 也只返回 1024）
- **结果**：上传文档时报错 `expected 1536 dimensions, not 1024`
- **解决**：`VECTOR_DIMENSION` 改为 1024，数据库 `document_chunks.embedding` 改为 `vector(1024)`，请求参数跟随配置；`init_db()` 会在启动时自动把老库的列维度改成当前配置（表里已有向量数据时会报错提示先清空）
- **教训**：**永远不要假设向量维度，以 API 实际返回为准；换 embedding 模型型号时先确认维度上限。**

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

### 坑7：重排序 API 返回 403（历史问题，已换模型解决，降级逻辑保留）
- **问题**：百炼 `gte-rerank-v2` 返回 `AccessDenied`，可能该账号没有重排序权限
- **解决**：RAG Pipeline 里加重排序失败降级——检索结果直接用于生成

### 坑8：get_current_user 返回 dict 不是 User 对象
- **问题**：`auth_deps.py` 的 `get_current_user` 返回的是 dict（`{"user_id": ..., "username": ...}`），不是 SQLAlchemy User 对象
- **结果**：新写的代码用 `user.id` 时报 `'dict' object has no attribute 'id'`
- **正确用法**：用 `user["user_id"]`、`user["username"]`

### 坑9：SQLAlchemy 懒加载在异步下报错
- **问题**：异步 session 中访问未预加载的关系（如 `conv.messages`）会触发懒加载查询，导致 `MissingGreenlet` 错误
- **解决**：用 `selectinload()` 预加载关联数据

### 坑10：数据库加索引后 create_all 不会更新已有表（阶段6新增）
- **问题**：SQLAlchemy 的 `create_all` 只能创建新表，对已有表加索引无效
- **解决**：在 `database.py` 的 `init_db()` 中用 `CREATE INDEX IF NOT EXISTS` 手动创建索引，确保幂等

### 坑11：Redis KEYS 命令在生产环境有性能风险（阶段6新增）
- **问题**：`cache_service.py` 中用 `KEYS rag:cache:*` 遍历所有缓存条目，大数据量下会阻塞 Redis
- **现状**：当前缓存量小，可接受。后续用户多了建议改用 `SCAN` 命令

### 坑12：前端 SSE 解析中引用 JSON 和文本数据混在同一个 data 流里（阶段7新增）
- **问题**：后端 SSE 推送引用数据时格式为 `data: [{...}]`，前端如果先匹配 `data:` 前缀就把 JSON 当成了回答文本显示
- **解决**：先尝试 `JSON.parse`，成功且是数组则当引用处理，失败才当文本追加到回答

### 坑13：axios 手动设置 multipart/form-data header（阶段7新增）
- **问题**：上传文件时手动设置 `Content-Type: multipart/form-data` 缺少 boundary 参数，后端无法解析
- **解决**：删掉手动设置，让 axios/浏览器自动添加正确的 Content-Type 含 boundary

### 坑14：前端 API 路径与后端路由不匹配（阶段7修复）
- **问题**：`knowledge.js` 中获取文档列表调用 `/knowledge`，但后端路由是 `/api/knowledge/list`，导致 404 Not Found
- **解决**：前端改为 `/knowledge/list`，与后端 `@router.get("/list")` 一致

### 坑15：重启后端才能加载新代码
- **问题**：修改 Python 代码后，如果不重启 uvicorn，旧代码仍在内存中运行，改动不生效
- **教训**：每次修改后端代码后必须重启后端进程。如果不确定，用 `--reload` 参数启动可自动重载

### 坑16：WSL bash 找不到 docker（v0.7.1新增）
- **问题**：Windows 上从 PowerShell 运行 `bash start.sh` 时，WSL Ubuntu 里没有 Docker Desktop 集成
- **解决**：脚本里改用 `docker.exe`（Windows 可执行文件），从 WSL 调用 Windows 端的 Docker

### 坑17：Element Plus 未配置中文语言包（v0.7.1新增）
- **问题**：`main.js` 中 `locale: { el: {} }` 传了空对象，ElMessageBox 确认/取消按钮显示原始 key，分页组件显示 "el.pagination.total"
- **解决**：引入 `element-plus/dist/locale/zh-cn.mjs`，配置 `locale: zhCn`

### 坑18：数据库测试数据残留导致上传去重测试失败（v0.7.1新增）
- **问题**：测试上传的文件名（如 `考勤制度.txt`）在数据库中已有记录，去重校验返回 409
- **解决**：测试前需清理数据库中与测试文件名冲突的记录，或在测试 fixture 中添加 teardown 逻辑

### 坑19：Windows 系统代理导致所有外网调用失败，且日志是空的（v0.7.2新增）
- **问题**：电脑开了 Clash 等系统代理（注册表 `ProxyEnable=1`，`127.0.0.1:7897`）后，httpx / openai SDK 默认 `trust_env=True`，会把系统代理当成 **https 代理**去建 TLS 连接，握手直接失败；抛出的 `httpx.ConnectError` **`str(e)` 是空字符串**，日志里只显示 `向量化异常: `，完全看不出原因
- **解决**：embedding / rerank / DeepSeek LLM 三个客户端统一加 `trust_env=False` 直连（百炼和 DeepSeek 都是境内服务，不需要代理）
- **教训**：Windows 上排查"外网调用突然全挂"，先看系统代理；另外日志里不要只写 `{e}`

### 坑20：异常处理约定（v0.7.2新增，后续代码都按这个来）
- **问题**：之前大量 `logger.error(f"xxx: {e}")`，遇到 `str(e)` 为空的异常（网络、SSL、部分第三方库）时日志只剩一个冒号，根本无法排查
- **解决**：统一使用 `app/core/errors.py`：
  - `describe_exception(e)`：拼出"异常类型 + 消息 + 最底层原因"，消息为空时显示"（无错误信息）"
  - `ExternalServiceError` / `DocumentProcessingError`：业务异常，message 写成人能看懂的中文（谁、做了什么、失败原因）
  - 重新抛异常必须 `raise ... from e` 保留异常链
- **约定**：
  1. 日志禁止只写 `f"...{e}"`，改用 `logger.error("...：%s", describe_exception(e), exc_info=True)`
  2. 对外 API 的错误信息要包含可读原因（如 `文档处理失败：调用百炼 embedding 接口失败（模型 xxx）：ConnectError…`）
  3. 非关键链路（缓存、重排序）失败要降级并记 warning，关键链路（embedding、LLM）失败要抛出可读异常

### 坑21：系统环境变量覆盖 .env，改了 .env 还报 401（v0.7.2新增）
- **问题**：Windows 系统里残留了 `DEEPSEEK_API_KEY`（当时的变量名，现为 `LLM_API_KEY`；旧 Key，以前可能 `setx` 过）。pydantic-settings 默认优先级是"环境变量 > .env"，所以后端实际用的是**旧 Key**，去请求新的百炼地址，百炼返回 `401 Invalid API-key provided`，看起来像"改了配置没生效"
- **排查方法**：
  1. 分别查系统级和用户级：`[Environment]::GetEnvironmentVariable('DEEPSEEK_API_KEY','Machine')` / `'User'`
  2. 看后端启动日志：现在启动时会打印 `LLM 配置: base_url=... | model=... | key=xxxxxx***`
- **解决**：
  1. `config.py` 用 `settings_customise_sources` 把优先级改成 **.env > 系统环境变量 > 默认值**，冲突时启动日志会打 warning
  2. 建议顺手删掉系统里的旧环境变量（系统属性 → 环境变量；管理员命令行 `setx DEEPSEEK_API_KEY "" /M`）
- **教训**：**"改了 .env 不生效" 第一件事先查系统环境变量**；代码里不要写死真实 Key（仓库是公开的）

---

## 八、Agent 说明

CLAUDE.md 中提到的 code-reviewer、tester、version-manager、doc-writer 并不是独立存在的子代理类型。实际开发中是通过 **general-purpose Agent** 临时扮演这些角色来完成审查、测试、版本管理任务的。使用时给 general-purpose Agent 指定对应的审查/测试/版本管理 prompt 即可。

三步走流程（代码审查→测试→版本管理）是必须遵守的，但执行方式是手动调用通用 Agent。

---

## 九、后续可以做什么

项目主体功能已全部完成，以下是可选的改进方向：

1. **前端体验优化**：添加 Element Plus 中文语言包（✅ v0.7.1已完成）、美化空状态和加载骨架
2. **追问检索不带历史**：评测发现"它指什么"类追问检索召回低（见 `backend/eval/README.md` 第六节），是否修复由用户决定
3. **Redis 优化**：将 `KEYS *` 改为 `SCAN` 迭代，避免大数据量性能问题
4. **移动端适配**：前端加响应式布局，支持手机浏览器访问
5. **监控与日志**：加 API 调用统计、缓存命中率监控
6. **测试完善**：conftest.py 加测试数据自动清理逻辑，避免残留数据影响测试

---

## 十、Git 仓库信息

- **平台**：Gitee
- **仓库**：`ahyj159654/RAG-KB-QA`
- **远程地址**：`https://gitee.com/ahyj159654/RAG-KB-QA.git`
- **最新 tag**：`v0.8.3`（RAGAS 评测，在 `feature/ragas-evaluation-set` 分支，尚未合并到 master）
- 实时状态请用 `git log --oneline -5` / `git tag` 查看，本文不再记录 commit 号

---

## 十一、API Key 信息

| Key | 用途 | 状态 |
|-----|------|------|
| `LLM_API_KEY` | LLM 对话（OpenAI 兼容接口） | 已用新变量名跑通评测 |
| `EMBEDDING_API_KEY` | 文本向量化 | 已用新变量名跑通评测 |
| `RERANK_API_KEY` | 检索重排序 | 已用新变量名跑通评测 |

配置变量按调用角色命名（`LLM_*` / `EMBEDDING_*` / `RERANK_*`，各含 `API_KEY`、`MODEL`、`BASE_URL`），完整示例见 `backend/.env.example`。旧的 `DEEPSEEK_*`、`DASHSCOPE_*` 已不再读取，本机 `backend/.env` 需按新名称改写。Key 只放在 `backend/.env` 里，**不要泄露到公开仓库**。
