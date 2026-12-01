# 企业 RAG 改造任务单 · P0

状态：待用户确认。确认后先派后端-备用执行第 1 项。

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
- [x] 已完成（后端-备用实现并自测；测试与代码审查按流程随后安排）。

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

## 2. 默认关闭 DEBUG

- **目标**：应用默认以 `DEBUG=False` 启动。
- **负责角色**：后端-备用。第 1 项交付后开始。
- **输入与文件范围**：`backend/app/core/config.py`、现有 DEBUG 与 SQL 日志配置、相关测试及本文件。
- **输出**：默认值调整、离线测试结果、一笔已推送提交。
- **验收**：未配置 DEBUG 时为关闭，SQL echo 默认关闭。本地显式开启 DEBUG 仍生效。
- [ ] 等待第 1 项。

## 3. 停用会话共用的答案缓存

- **目标**：普通和流式会话问答都不跨会话读写答案缓存。
- **负责角色**：后端-备用。第 2 项交付后开始。
- **输入与文件范围**：`backend/app/api/conversations.py` 与其直接依赖的缓存调用、相关测试及本文件。
- **输出**：会话缓存改动、离线测试结果、一笔已推送提交。
- **验收**：两个会话以不同历史提交同一句追问，普通与流式入口均使用各自上下文，预置的全局缓存答案不会被采纳，会话答案不会写回共享缓存。独立问答入口的既有缓存行为通过回归检查。
- [ ] 等待第 2 项。
