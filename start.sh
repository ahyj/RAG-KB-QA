#!/bin/bash
# ============================================
#  RAG 知识库问答系统 — 一键启动脚本
# ============================================

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
FRONTEND_DIR="$PROJECT_DIR/frontend"
VENV_PYTHON="$PROJECT_DIR/.venv/Scripts/python.exe"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  RAG 企业知识库问答系统 — 启动中...${NC}"
echo -e "${GREEN}========================================${NC}"

# ---------- 1. 启动 Docker ----------
echo -e "\n${YELLOW}[1/3] 启动数据库和缓存...${NC}"
cd "$PROJECT_DIR"
docker compose -f docker/docker-compose.yml up -d 2>&1
if [ $? -eq 0 ]; then
    echo -e "${GREEN}  ✓ 数据库和缓存已启动${NC}"
else
    echo -e "${RED}  ✗ Docker 启动失败，请检查 Docker 是否已安装${NC}"
    exit 1
fi

# 等待数据库就绪
sleep 3

# ---------- 2. 启动后端 ----------
echo -e "\n${YELLOW}[2/3] 启动后端服务...${NC}"
cd "$PROJECT_DIR"
PYTHONUTF8=1 PYTHONPATH="$BACKEND_DIR" "$VENV_PYTHON" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
echo -e "${GREEN}  ✓ 后端已启动 (PID: $BACKEND_PID) → http://localhost:8000${NC}"

# 等待后端就绪
sleep 2

# ---------- 3. 启动前端 ----------
echo -e "\n${YELLOW}[3/3] 启动前端页面...${NC}"
cd "$FRONTEND_DIR"
if [ ! -d "node_modules" ]; then
    echo "  首次运行，安装前端依赖..."
    npm install
fi
npm run dev &
FRONTEND_PID=$!
echo -e "${GREEN}  ✓ 前端已启动 (PID: $FRONTEND_PID) → http://localhost:3000${NC}"

# ---------- 完成 ----------
echo -e "\n${GREEN}========================================${NC}"
echo -e "${GREEN}  系统启动完成！${NC}"
echo -e "${GREEN}  浏览器打开: http://localhost:3000${NC}"
echo -e "${GREEN}  默认账号:   admin / 123456${NC}"
echo -e "${GREEN}========================================${NC}"
echo -e "\n${YELLOW}按 Ctrl+C 停止所有服务${NC}"

# 保存 PID 以便停止脚本使用
echo $BACKEND_PID > /tmp/rag_backend.pid
echo $FRONTEND_PID > /tmp/rag_frontend.pid

# 等待用户中断
trap "echo -e '\n${YELLOW}正在关闭服务...${NC}'; kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit 0" INT
wait
