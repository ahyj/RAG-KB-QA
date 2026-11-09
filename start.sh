#!/bin/bash
# ============================================
#  RAG 知识库问答系统 — 一键启动脚本
#
#  支持两种运行方式：
#    - WSL（PowerShell 里直接敲 bash start.sh 走的就是 WSL）
#    - Git Bash
#  注意：WSL 里直接访问不到 Windows 侧的 localhost 服务，所以端口/健康检查
#        统一交给 Windows 的 powershell.exe 来做。
#
#  端口约定（与 docker/docker-compose.yml、backend/.env 保持一致）：
#    - PostgreSQL: 宿主机 5433 → 容器 5432
#      （宿主机 5432 已被 Windows 服务 postgresql-x64-18 占用，不能再给 Docker 用）
#    - 后端: 8000
#    - 前端: 3000
# ============================================

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
FRONTEND_DIR="$PROJECT_DIR/frontend"
VENV_PYTHON="$PROJECT_DIR/.venv/Scripts/python.exe"
COMPOSE_FILE="docker/docker-compose.yml"

BACKEND_PORT=8000
FRONTEND_PORT=3000
DB_HOST_PORT=5433

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# 调 Windows PowerShell（WSL 和 Git Bash 都能用）
winps() {
    powershell.exe -NoProfile -Command "$1"
}

# 清理占用指定端口的遗留进程
#   用 Get-NetTCPConnection 而不是 netstat，能覆盖 LISTENING / ESTABLISHED 等所有状态
kill_port() {
    local port=$1 pids pid
    pids=$(winps "Get-NetTCPConnection -LocalPort ${port} -ErrorAction SilentlyContinue | Where-Object { \$_.OwningProcess -gt 0 } | Select-Object -ExpandProperty OwningProcess | Sort-Object -Unique" 2>/dev/null | tr -cd '0-9\n')
    for pid in $pids; do
        [ -z "$pid" ] && continue
        echo -e "  ${YELLOW}清理占用端口 $port 的遗留进程 (PID: $pid)${NC}"
        winps "taskkill /F /T /PID ${pid}" >/dev/null 2>&1
    done
}

# 端口能否建立 TCP 连接（从 Windows 侧探测）
#   注意：本机绑定 0.0.0.0 的监听端口在 TCP 状态表里显示不正常（会显示 CLOSED），
#   所以用"实际连一下"来判断，而不是查 LISTENING 状态
port_open() {
    winps "Test-NetConnection -ComputerName 127.0.0.1 -Port $1 -InformationLevel Quiet" 2>/dev/null | grep -qi 'true'
}

# 等待 HTTP 服务就绪（从 Windows 侧探测）
wait_http() {
    local url=$1 name=$2 tries=${3:-60} i
    for ((i = 1; i <= tries; i++)); do
        if winps "try { Invoke-WebRequest -UseBasicParsing -Uri '${url}' -TimeoutSec 3 | Out-Null; exit 0 } catch { exit 1 }" >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    echo -e "${RED}  ✗ $name 在 ${tries} 秒内没有就绪${NC}"
    return 1
}

cleanup() {
    echo -e "\n${YELLOW}正在关闭服务...${NC}"
    kill_port $BACKEND_PORT
    kill_port $FRONTEND_PORT
    kill_port 3001
    rm -f /tmp/rag_backend.pid /tmp/rag_frontend.pid
}

trap 'cleanup; exit 0' INT TERM

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  RAG 企业知识库问答系统 — 启动中...${NC}"
echo -e "${GREEN}========================================${NC}"

# ---------- 0. 环境检查 + 清理上次残留 ----------
docker.exe info >/dev/null 2>&1
if [ $? -ne 0 ]; then
    echo -e "${RED}  ✗ 无法连接 Docker，请先启动 Docker Desktop${NC}"
    exit 1
fi

kill_port $BACKEND_PORT
kill_port $FRONTEND_PORT
kill_port 3001
sleep 1

# 清理后端口必须真的空出来，否则后面会把旧服务的响应误判成新服务
if port_open $BACKEND_PORT; then
    echo -e "${RED}  ✗ 端口 ${BACKEND_PORT} 仍被其他程序占用，请先关闭它${NC}"
    exit 1
fi
if port_open $FRONTEND_PORT; then
    echo -e "${RED}  ✗ 端口 ${FRONTEND_PORT} 仍被其他程序占用，请先关闭它${NC}"
    exit 1
fi

# ---------- 1. 启动 Docker ----------
echo -e "\n${YELLOW}[1/3] 启动数据库和缓存...${NC}"
cd "$PROJECT_DIR" || exit 1
# 用相对路径传给 docker.exe：WSL 的 /mnt/e/... 绝对路径 Windows 侧不认
# --wait: 等 postgres / redis 的健康检查通过后再继续，避免后端连到还没就绪的数据库
docker.exe compose -f "$COMPOSE_FILE" up -d --wait --wait-timeout 120
if [ $? -ne 0 ]; then
    echo -e "${RED}  ✗ 数据库/缓存启动失败，请检查 Docker 状态和端口 ${DB_HOST_PORT} 是否被占用${NC}"
    exit 1
fi
echo -e "${GREEN}  ✓ 数据库和缓存已就绪 (PostgreSQL: localhost:${DB_HOST_PORT})${NC}"

# ---------- 2. 启动后端 ----------
echo -e "\n${YELLOW}[2/3] 启动后端服务...${NC}"
cd "$BACKEND_DIR" || exit 1
PYTHONUTF8=1 "$VENV_PYTHON" -m uvicorn app.main:app --host 0.0.0.0 --port $BACKEND_PORT &
BACKEND_PID=$!
if ! wait_http "http://localhost:${BACKEND_PORT}/health" "后端服务" 60; then
    echo -e "${RED}  ✗ 后端启动失败，请查看上面的报错${NC}"
    cleanup
    exit 1
fi
if ! port_open $BACKEND_PORT; then
    echo -e "${RED}  ✗ 后端没有正常监听 ${BACKEND_PORT} 端口，请查看上面的报错${NC}"
    cleanup
    exit 1
fi
echo -e "${GREEN}  ✓ 后端已启动 (PID: $BACKEND_PID) → http://localhost:${BACKEND_PORT}${NC}"

# ---------- 3. 启动前端 ----------
echo -e "\n${YELLOW}[3/3] 启动前端页面...${NC}"
cd "$FRONTEND_DIR" || exit 1
if [ ! -d "node_modules" ]; then
    echo "  首次运行，安装前端依赖..."
    npm install || { echo -e "${RED}  ✗ 前端依赖安装失败${NC}"; cleanup; exit 1; }
fi
# --strictPort: 3000 被占用时直接报错，而不是悄悄换到 3001
npm run dev -- --strictPort &
FRONTEND_PID=$!
if ! wait_http "http://localhost:${FRONTEND_PORT}/" "前端页面" 90; then
    echo -e "${RED}  ✗ 前端启动失败${NC}"
    cleanup
    exit 1
fi
if ! port_open $FRONTEND_PORT; then
    echo -e "${RED}  ✗ 前端没有正常监听 ${FRONTEND_PORT} 端口，请查看上面的报错${NC}"
    cleanup
    exit 1
fi
echo -e "${GREEN}  ✓ 前端已启动 (PID: $FRONTEND_PID) → http://localhost:${FRONTEND_PORT}${NC}"

# ---------- 完成 ----------
echo -e "\n${GREEN}========================================${NC}"
echo -e "${GREEN}  系统启动完成！${NC}"
echo -e "${GREEN}  浏览器打开: http://localhost:${FRONTEND_PORT}${NC}"
echo -e "${GREEN}  默认账号:   admin / 123456${NC}"
echo -e "${GREEN}========================================${NC}"
echo -e "\n${YELLOW}按 Ctrl+C 停止所有服务${NC}"

# 保存 PID 以便停止脚本使用
echo $BACKEND_PID > /tmp/rag_backend.pid
echo $FRONTEND_PID > /tmp/rag_frontend.pid

# 等待用户中断
wait
