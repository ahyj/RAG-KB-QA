# RAG 企业知识库问答系统（RAG-KB-QA）

基于企业自有知识库的智能问答系统：上传公司文档（PDF/Word/TXT/Markdown/HTML），像聊天一样提问，系统基于文档内容生成回答，并逐条标注引用原文。可以理解为一个只回答「你公司内部知识」的 ChatGPT。

## ✨ 核心功能

- **知识库管理**：上传 PDF/Word/TXT/Markdown/HTML，自动解析、分段、向量化入库；同名文件去重，可在线查看源文档原文
- **智能问答**：基于知识库内容生成回答，逐条标注引用了哪个文档的哪一段，引用可点开核对原文
- **流式输出**：回答逐字显示，体验与主流 AI 聊天一致
- **混合检索**：向量语义检索 + BM25 关键词检索 + RRF 融合，再经重排序模型精排
- **语义缓存**：相似问题命中缓存直接返回，省时省模型费用
- **多轮会话**：支持连续追问，自动做查询重写补全上下文；会话可重命名、删除、分页
- **用户系统**：注册/登录（JWT），管理员与普通用户权限分离
- **质量评测**：内置 RAGAS 评测模块（自动出题 → 作答 → 打分 → 报告）

## 🛠 技术栈

| 分类 | 技术 |
| --- | --- |
| 前端 | Vue 3 + Element Plus + Pinia + Vite |
| 后端 | Python FastAPI（异步）+ SQLAlchemy |
| 数据库 | PostgreSQL + pgvector（业务数据与向量同库） |
| 缓存 | Redis（语义缓存、会话缓存） |
| AI | LLM 对话 / Embedding 向量化 / Rerank 重排序，均为 OpenAI 兼容接口，通过 `backend/.env` 按角色配置，换厂商不改代码 |
| 评测 | RAGAS |
| 部署 | Docker Compose |

## 🏗 系统架构

```mermaid
graph LR
    U[用户浏览器] --> F[Vue 3 前端]
    F -->|/api 代理| B[FastAPI 后端]
    subgraph AI["AI 服务（OpenAI 兼容接口，.env 可配）"]
        LLM[LLM 对话]
        E[Embedding]
        R[Rerank]
    end
    B --> LLM
    B --> E
    B --> R
    B -->|业务数据 + 向量| PG[(PostgreSQL + pgvector)]
    B -->|语义/会话缓存| RD[(Redis)]
```

## 🔬 核心技术实现

**1. 混合检索 + RRF 融合 + 重排序降级**

```mermaid
graph TD
    Q[用户提问] --> C{语义缓存命中?}
    C -->|是| A[直接返回缓存答案]
    C -->|否| RW[查询重写<br/>多轮对话补全指代]
    RW --> V[向量语义检索<br/>pgvector 余弦相似度]
    RW --> K[BM25 关键词检索]
    V --> F[RRF 融合排序 k=60]
    K --> F
    F --> RR[重排序模型精排<br/>失败自动降级用融合结果]
    RR --> G[LLM 生成回答]
    G --> CT[提取引用来源 → 流式输出 → 写缓存]
```

- 语义检索解决「意思相近」，BM25 解决「精确匹配」（搜「工资」不会漏掉含「薪酬」的内容），RRF 公平合并两路结果
- 重排序接口不可用时不报错，降级直接用融合结果，保证问答始终可用

**2. 语义缓存 + 查询重写（Redis）**

- 提问先做查询重写：把「那实习生呢？」这类追问改写成「实习生的报销标准是什么？」这样的独立问题
- 缓存按「语义相似度」命中而非全文一致，相似问题复用答案并标记 `from_cache`

**3. 引用提取与源文档回看**

- 回答中的每条引用对应具体的文档分块（chunk），前端展示文档名 + 段落原文
- 知识库页面可回看源文档：PDF 浏览器预览、HTML 渲染、TXT/MD/DOCX 原文（iframe sandbox 限制，防脚本注入）

## 🚀 快速启动

**环境要求**：Docker、Python 3.10+、Node.js 16+

```bash
# 1. 启动数据库和缓存
docker compose -f docker/docker-compose.yml up -d

# 2. 启动后端
cd backend
cp .env.example .env    # 按注释填写模型密钥、JWT_SECRET_KEY、ADMIN_PASSWORD
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 3. 启动前端
cd frontend
npm install
npm run dev
```

浏览器打开 **http://localhost:3000**，注册账号登录后即可使用；管理员账号为 `admin`（密码为 `.env` 中 `ADMIN_PASSWORD`）。

## 📋 项目说明

**测试情况**：后端 174 个自动化测试（含不联网的离线测试）；RAGAS 回答质量评测使用 `docs/sample-documents/` 样例文档，10 组题连续两次自动判定 9/10、人工核对 10/10，5 组加强题 4/5（详见 `backend/eval/README.md`）。

**当前完成度**：v0.8.3，前后端功能完整（文档入库 → 检索 → 带引用回答 → 连续追问 → 评测），处于本机演示与验收阶段。

**已知限制**：

- Excel（xlsx）暂不支持上传解析
- 向量维度固定 1024，更换不同维度的 Embedding 模型需清空已有向量数据
- 面向本机演示，未做生产环境的性能与安全加固
