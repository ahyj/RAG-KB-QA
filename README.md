# RAG 企业知识库问答系统

## 这是什么？

一个基于企业自有知识库的智能问答系统。你可以把公司的各种文档（规章制度、产品手册、技术文档等）上传进去，然后像聊天一样向它提问，它会根据文档内容给出带引用来源的回答。

**通俗理解**：一个只回答"你公司内部知识"的 ChatGPT。

---

## 能做什么？

| 功能 | 说明 |
|------|------|
| 📄 **知识库管理** | 上传 PDF/Word/TXT/Markdown/HTML 文档，系统自动分析、分段、存入数据库 |
| 💬 **智能问答** | 输入问题，AI 根据知识库内容生成回答，并标注引用了哪个文档的哪一段 |
| ⚡ **流式输出** | 回答像 ChatGPT 一样逐字显示，不用等 |
| 🔍 **混合检索** | 同时用"意思相近"和"关键词匹配"两种方式搜索，确保找到最相关的内容 |
| 💾 **语义缓存** | 相似问题自动复用之前的答案，省时省钱 |
| 📝 **会话管理** | 多轮对话，支持对话历史，可以随时回看之前的问答 |
| 👤 **用户系统** | 注册/登录，管理员和普通用户权限分离 |

---

## 怎么用？

### 1. 启动系统

确保电脑上装了 Docker，然后：

```
docker compose -f docker/docker-compose.yml up -d
```

这会启动数据库（PostgreSQL）和缓存（Redis）。

### 2. 启动后端

```
cd backend
cp .env.example .env   # 按注释填写模型密钥、JWT_SECRET_KEY、ADMIN_PASSWORD
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 3. 启动前端

```
cd frontend
npm install
npm run dev
```

然后浏览器打开 `http://localhost:3000` 就能看到界面了。

### 4. 开始使用

1. 注册账号并登录
2. 在"知识库管理"页面上传公司文档
3. 在"智能问答"页面输入问题
4. 查看 AI 回答和引用来源

管理员账号：`admin`，密码为 `.env` 中 `ADMIN_PASSWORD` 设置的值（不再提供固定默认密码）。

---

## 技术构成

| 层 | 用什么 |
|----|--------|
| 后端 | Python FastAPI |
| 前端 | Vue 3 + Element Plus |
| 数据库 | PostgreSQL（带向量扩展） |
| 缓存 | Redis |
| AI 对话 / 文本向量 / 重排序 | 任意 OpenAI 兼容接口，在 `backend/.env` 中配置（示例见 `backend/.env.example`） |
| 回答质量评测 | RAGAS（见 `backend/eval/README.md`） |

---

## 项目结构

```
RAG问答/
├── backend/          # 后端代码
│   ├── app/
│   │   ├── api/      # 接口层
│   │   ├── services/ # 业务逻辑（RAG引擎、文档处理等）
│   │   ├── models/   # 数据表定义
│   │   └── core/     # 配置和基础设置
│   ├── eval/         # RAGAS 回答质量评测
│   └── tests/        # 测试（174 个）
├── frontend/         # 前端代码
│   └── src/
│       ├── views/    # 页面
│       ├── components/ # 组件
│       └── api/      # 接口调用
├── docker/           # Docker 配置
└── docs/
    ├── HANDOFF.md        # 交接文档（开发命令、踩坑记录）
    ├── prd/              # 功能需求文档
    └── sample-documents/ # 公开示例文档
```

---

## 当前版本

**v0.8.3** — 前后端功能完整；新增 RAGAS 回答质量评测，样例文档基础套 10 组自动判定 9/10（人工核对 10/10）。
