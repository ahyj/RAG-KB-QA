# 企业 RAG 改造任务单 · P0

状态：第 1、2 项独立复验通过（真实 PostgreSQL 未核实）；第 3 项已实现并自测，待独立复验。

## 分支与交付

- 从项目当前本地 `master` 核对起点提交，确认后新建 `refactor/p0-security` 分支，在该分支完成改造。
- 一次只做一项。每项验证通过后更新本文件的状态和验证结果，单独提交并推送该分支。向项目经理交付提交 SHA、远端推送结果和测试证据，再开始下一项。
- 每项先由后端-备用实现并自测。交付后，项目经理按需依次安排测试和代码审查。涉及生产配置、凭据轮换或数据库结构的实际变更，单独请用户确认。

## 1. 移除固定认证凭据

- **目标**：要求显式配置 JWT 签名密钥。首次初始化管理员时要求显式提供初始密码。
- **负责角色**：后端-备用。
- **输入与文件范围**：现有配置、JWT 签发和验签、管理员初始化。主要涉及 `backend/app/core/config.py` 和 `backend/app/core/init_admin.py`，以及相关配置示例、测试和本文件。
- **输出**：配置与启动校验改动、离线测试结果、一笔已推送提交。
- **验收**：JWT 密钥缺失或仍为旧默认值时启动失败，提示不含密钥。已有管理员的环境可正常启动，首次初始化缺少有效密码时明确失败。有效配置能完成登录与验签。
- [x] 独立复验通过（`892cb0d`，31 项通过；真实 PostgreSQL 未核实）。

### 第 1 项交付记录（后端-备用）

- 分支：`refactor/p0-security`，起点 `e2021e51ebbe3151029a5d9971e0a8cf39cfea98`（派工时的本地 `master` HEAD）。
- 提交：本分支 HEAD 上的一笔提交，父提交为上迹起点。为避免自指涉，文件里不写死自身 SHA，提交 SHA 以交付报告和 `git log -1 --format=%H -- TASKS.md` 为准；已推送 `origin refactor/p0-security`。
- 改动文件：
  - `backend/app/core/config.py`：`JWT_SECRET_KEY`、`ADMIN_PASSWORD` 的可用默认值已删除（改为空串）；新增 `InsecureConfigError`、`validate_jwt_secret_key()`、`validate_first_admin_password()`；`get_settings()` 内对 JWT 密钥统一把关（仍为 `lru_cache` 单例，调用方式不变）。
  - `backend/app/core/init_admin.py`：只在“库里没有管理员”时校验 `ADMIN_PASSWORD`；已有管理员直接放行；创建日志只记用户名，不再输出密码。
  - `backend/.env.example`：`JWT_SECRET_KEY` / `ADMIN_PASSWORD` 改为空值，并注明必填条件与生成方式（`openssl rand -hex 32`）。
  - `backend/tests/test_auth_config.py`：新增 17 条离线测试。
  - `TASKS.md`：本条记录。
- 验证命令与实测结果（在 worktree 的 `backend/` 目录执行，python 为项目 `.venv`）：
  - `python -m pytest tests/test_auth_config.py -q` → **17 passed, 1 warning in 2.14s**。全程不连数据库、不连 Redis、不调外部模型接口（数据库会话用假替身）。
  - `python -m pytest tests -q --collect-only` → **72 tests collected in 3.60s**（原 55 条 + 新增 17 条）。
  - 启动校验人工验证（导入 `app.main`）：未配置 / 空串 / 旧固定默认值三种情况均抛 `InsecureConfigError`，报错只说“需要显式配置 JWT_SECRET_KEY”，不含密钥内容（连前缀也没有）；改为随机密钥后导入通过。
- 未实测 / 已知限制：
  - 本机 Docker 未启动，PostgreSQL 与 Redis 均连不上，**全量 `pytest tests` 未执行**（按预期跑不通），只做了 `--collect-only` 收集校验。
  - “已有管理员 + 未配置 `ADMIN_PASSWORD` 能正常启动”只在单测层用假数据库替身验证，未在真实数据库上做启动实测。
  - 登录接口端到端（真实登录请求）未实测，只验证了 `create_access_token` + `decode_access_token` 往返与换密钥后验签失败。
  - 现有 `shared_client` 相关用例依赖真实数据库，本次未跑，回归需等数据库可用后补。
  - `HANDOFF.md` 里仍写着“admin/123456 自动创建”和旧密钥说明，本次未改，待文档环节同步。

### 第 1 项返修记录（2026-12-01，独立复验通过）

- 后续独立复验：按协调者确认，提交 `892cb0d8724366ca519ea82692e4a0672cbddb9a` 的 31 项离线测试通过；真实 PostgreSQL 未核实。以下保留原交付时的自测证据与边界。

- 接手核验：独立工作区 `lookdown`，分支 `refactor/p0-security`，工作区干净；本地 HEAD 与 `git ls-remote origin refs/heads/refactor/p0-security` 均为 `dd12338571a72860eca231fa91296f72ec87c654`。
- 本次仅增加两处运行时代码防御：
  - `init_admin_user()` 对配置用户名对应的现有账号核对 `UserRole.ADMIN`；同名普通用户抛 `InsecureConfigError`，明确报告 `ADMIN_USERNAME` 配置冲突，不修改记录、密码哈希或角色。已有管理员仍免初始密码。
  - 异步 SQLAlchemy 引擎设置 `hide_parameters=True`，保留显式 `DEBUG=True` 的 SQL echo，但隐藏 SQL 日志和 SQLAlchemy 异常格式化中的绑定参数；不涉及第 2 项的默认 DEBUG。
- 测试使用合成配置，模块导入前也通过 `_env_file=None` 禁用 dotenv；未读取真实 `.env`，未连接生产、PostgreSQL、Redis 或模型服务。未改变数据库结构或删除数据。
- 回归证据：
  - 新增测试先在修复前运行：**3 failed, 17 passed**，分别复现普通用户误放行（空密码与有效密码两种）及引擎未隐藏参数。
  - 修复后运行 `E:/developProject/VSCode/RAG问答/.venv/Scripts/python.exe -m pytest tests/test_auth_config.py tests/test_auth_offline.py -q`（目录 `backend/`）：**31 passed, 2 warnings in 6.79s**。
  - 20 条配置测试覆盖空库创建与密码哈希验证、已有管理员免密码、同名普通用户拒绝且原记录保持、JWT 签发验签；SQL 测试拦截实际应用引擎构造参数，在显式 DEBUG 下驱动内存 SQLite，检查成功查询日志与失败 SQL 异常不出现合成绑定值。
  - `test_auth_offline.py` 复用原 `test_auth.py` 的 11 条用例，以内存 SQLite 和最小异步会话适配器运行真实认证路由及鉴权依赖，覆盖注册、重复注册、输入校验、登录、修改密码、获取当前用户和无令牌拒绝；不启动完整应用 lifespan。
- 待复验与边界：
  - 交付时待独立测试和代码审查；后续独立测试结果见本节开头。未做真实 PostgreSQL/asyncpg、完整应用启动或生产端到端验证，不能以 SQLite 替身结果替代这些验收。
  - `hide_parameters` 隐藏 SQLAlchemy 展示的绑定参数，不负责清洗 SQL 文本中的字面量、驱动自身错误正文或其他应用日志；生产日志仍需按真实驱动复验。
  - 两条现有弃用警告来自 Pydantic class-based config 与 pytest-asyncio 自定义 event_loop，未扩大范围修复。
  - 本次追加一笔提交并正常推送同一分支；具体提交 SHA 与远端 HEAD 核验以交付报告为准，不强推、不建 PR。

## 2. 默认关闭 DEBUG

- **目标**：应用默认以 `DEBUG=False` 启动。
- **负责角色**：后端-备用。第 1 项交付后开始。
- **输入与文件范围**：`backend/app/core/config.py`、现有 DEBUG 与 SQL 日志配置、相关测试及本文件。
- **输出**：默认值调整、离线测试结果、一笔已推送提交。
- **验收**：未配置 DEBUG 时为关闭，SQL echo 默认关闭。本地显式开启 DEBUG 仍生效。
- [x] 独立复验通过（`bd0f469`，32 项通过；真实 PostgreSQL 未核实）。

### 第 2 项交付记录（2026-12-01，独立复验通过）

- 后续独立复验：按协调者确认，提交 `bd0f469c8119846ffd80251bd73f106fed29c87d` 的 32 项离线测试通过；真实 PostgreSQL 未核实。以下保留原交付时的自测证据与边界。

- 起点核验：独立工作区 `lookdown`，分支 `refactor/p0-security`，工作区干净；本地 HEAD 和远端分支 HEAD 均为 `892cb0d8724366ca519ea82692e4a0672cbddb9a`。
- 最小运行时改动：`backend/app/core/config.py` 的 `Settings.DEBUG` 默认值从 `True` 改为 `False`；现有 SQL 引擎继续使用 `echo=settings.DEBUG` 和 `hide_parameters=True`，无需修改数据库模块。
- 配置示例检查：仓库跟踪的唯一环境配置示例为 `backend/.env.example`，未设置 DEBUG，不会覆盖本次默认值，因此不修改示例。显式环境变量 `DEBUG=true` 仍可开启；现有 `.env` 优先级不变，本次未读取或修改真实 `.env`。
- 回归测试：复用 `test_auth_config.py` 的 SQL 日志与异常脱敏测试，参数化覆盖 DEBUG 未设置与环境变量显式开启；两种情况下均核验实际应用引擎构造参数、SQLite 替身引擎 echo 和参数隐藏，以及 SQL 日志和异常 traceback 不含合成绑定值。
- 实测证据（在 `backend/`，使用项目 `.venv` Python）：
  - 修复前：`python -m pytest tests/test_auth_config.py -q -k debug` 得到 **1 failed, 1 passed, 19 deselected**，失败点为未设置 DEBUG 时仍为 `True`。
  - 修复后：`python -m pytest tests/test_auth_config.py tests/test_auth_offline.py -q` 得到 **32 passed, 2 warnings in 5.81s**，含第 1 项全部离线认证回归和新增默认关闭分支。
- 交付方式：在同一分支追加独立提交并正常推送，具体提交与远端核验 SHA 以交付报告为准；无强推、无 PR。
- 边界：测试均使用 `_env_file=None` 合成配置和隔离替身；未触达生产、未改数据库结构、未删数据、未处理会话缓存。真实 PostgreSQL/asyncpg、完整应用启动和生产端到端仍未核实；两条既有弃用警告未改，`hide_parameters` 对驱动错误正文和 SQL 字面量的限制仍适用。

## 3. 停用会话共用的答案缓存

- **目标**：普通和流式会话问答都不跨会话读写答案缓存。
- **负责角色**：后端-备用。第 2 项交付后开始。
- **输入与文件范围**：`backend/app/api/conversations.py` 与其直接依赖的缓存调用、相关测试及本文件。
- **输出**：会话缓存改动、离线测试结果、一笔已推送提交。
- **验收**：两个会话以不同历史提交同一句追问，普通与流式入口均使用各自上下文，预置的全局缓存答案不会被采纳，会话答案不会写回共享缓存。独立问答入口的既有缓存行为通过回归检查。
- [ ] 已实现并自测，待独立复验。

### 第 3 项交付记录（2026-12-01，待复验）

- 起点核验：独立工作区 `lookdown`，分支 `refactor/p0-security`，工作区干净；本地 HEAD 与远端分支 HEAD 均为 `bd0f469c8119846ffd80251bd73f106fed29c87d`。
- 运行时仅修改 `backend/app/api/conversations.py`：移除普通、流式会话入口的共享答案缓存读取及命中分支，移除流式生成后的 `pipeline.save_cache()`；删除因此不再使用的缓存导入。会话仍保存问题、读取该会话历史、检索、结合历史生成、保存回答与引用并提交；JSON 字段和 SSE 文本、引用事件、结束标记不变。
- 复用现有 `RAGPipeline.search()`；核对该方法仅进行重写、检索与重排序，不读写答案缓存。`qa.py`、`rag_pipeline.py` 与 `cache_service.py` 未修改，独立问答既有缓存行为保留；不新增缓存开关或会话专用缓存。
- 新增 `backend/tests/test_conversation_cache_offline.py`，合成配置通过 `_env_file=None` 禁止读取 dotenv；数据库、检索、缓存和 LLM 客户端使用隔离替身，执行真实 FastAPI 路由、历史消息组装、RAG 编排及响应序列化，不启动完整应用 lifespan。
- 实测证据（`backend/`，Python 为 `E:/developProject/VSCode/RAG问答/.venv/Scripts/python.exe`）：
  - 修复前：`python -m pytest tests/test_conversation_cache_offline.py -q` 得到 **4 failed, 3 passed, 4 warnings**，复现普通/流式会话直接采用预置共享答案，以及未命中时仍访问共享缓存；3 条独立问答缓存用例通过。
  - 修复后：`python -m pytest tests/test_conversation_cache_offline.py tests/test_auth_config.py tests/test_auth_offline.py -q` 得到 **39 passed, 5 warnings in 8.09s**，含全部 32 条认证与配置离线回归。
  - 会话 4 条参数化测试覆盖普通/流式入口和缓存预置/未命中两种状态；每条对不同历史的两个会话提交相同追问，核对 LLM 实际收到的双方历史、各自生成的不同回答、引用、消息 ID、SSE 事件及完成标记、消息保存与提交，断言共享缓存读写次数均为零。
  - 独立问答 3 条回归分别覆盖普通入口命中缓存不回写、未命中生成后回写，以及流式入口保持原先不读缓存但生成后回写；使用实际 RAG 缓存编排和隔离的读写替身。
- 交付：本项单独提交并正常推送原分支，提交及远端核验 SHA 见交付报告；不强推、不建 PR。
- 边界：未读取真实 `.env`、未触达生产、未清理实际缓存、未改数据库结构、未删数据。真实 PostgreSQL、Redis、模型服务及完整应用端到端未核实；该次交付时现存共享缓存条目仍保留且独立问答仍可读取，后续安全补丁见下。5 条警告来自已有 Pydantic class-based config 和 pytest-asyncio event_loop 弃用项，未扩大范围处理。

### 第 3 项安全补丁（2026-12-01，待独立复验）

- 起点核验：`lookdown` 的 `refactor/p0-security` 工作区干净，本地与远端 HEAD 均为 `ed9dfb75d03e56f3ac10a11169738b99b9ee4187`。
- 最小防御改动：`cache_service.py` 的统一答案缓存前缀由 `rag:cache` 改为 `rag:qa:cache:v2`。新前缀不是旧前缀的子空间，旧版本的 `rag:cache:*` 扫描也不匹配新缓存。
- 核对全部调用：独立问答普通入口经 `RAGPipeline.ask()` 调用 `search_cache()` / `save_to_cache()`，流式入口经 `save_cache()` 写入；键生成 `_make_cache_key()`、语义读取扫描与管理清理扫描均引用同一个新前缀，无历史键读取、双写或未命中回退。会话普通/流式入口维持零共享答案缓存读写，不修改响应契约。
- 新增 4 条隔离缓存测试：用内存字典与 Redis 异步方法替身执行真实缓存服务，验证仅有旧答案时不可见、新缓存不相似时不回退旧答案、新版本写入及不同问句同向量的语义命中、管理清理仅作用于新空间；后者仅清理合成字典中的条目，不连接或清理实际 Redis。旧合成条目始终保持不变。
- 实测（`backend/`，项目 `.venv` Python）：
  - 修复前：`python -m pytest tests/test_conversation_cache_offline.py -q -k 'namespace or legacy'` 得到 **4 failed, 7 deselected, 4 warnings**，证实旧答案仍可被读取及扫描/写入/清理范围尚未切换。
  - 修复后：`python -m pytest tests/test_conversation_cache_offline.py tests/test_auth_config.py tests/test_auth_offline.py -q` 得到 **43 passed, 5 warnings in 7.88s**，包含原会话上下文隔离、独立问答缓存行为与认证配置的全部离线回归。
- 发布与回滚约束：首次切换为冷缓存，旧条目不迁移、不清理，独立问答需重新生成缓存。新版本的清理功能也只清理新空间，不清除历史键。滚动发布或回滚不得把问答流量交给仍读取历史共享缓存的旧应用；旧应用必须同时保留会话禁用共享答案缓存及新命名空间隔离补丁，或先停用相关问答入口。不得恢复旧前缀或添加旧缓存回退，否则历史会话答案仍可能泄露。
- 另记待处理：`conversations.py` 既有流式异常分支引用 `describe_exception`，但模块缺少对应导入；本补丁不处理，异常路径待另项修复和验证。
- 交付与边界：仅修改缓存服务、必要离线测试及本任务单，单独提交并正常推送原分支，具体提交与远端核验 SHA 见报告；仍待独立复验。未读取真实 `.env` 或 Redis 条目，未访问生产、未清除或迁移实际缓存、未删实际数据、未改数据库结构，无强推、无 PR。真实 Redis/PostgreSQL/LLM、完整启动及实际发布/回滚未核实，既有弃用警告未处理。
