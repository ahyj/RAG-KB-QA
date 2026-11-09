#!/bin/bash
# ============================================
#  RAG 知识库问答系统 — 一键停止脚本
#  支持 WSL 和 Git Bash：按端口清理 Windows 侧进程
# ============================================

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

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
        echo -e "✓ 已关闭占用端口 $port 的进程 (PID: $pid)"
        winps "taskkill /F /T /PID ${pid}" >/dev/null 2>&1
    done
}

echo "正在关闭 RAG 知识库问答系统..."

kill_port 8000
kill_port 3000
kill_port 3001

rm -f /tmp/rag_backend.pid /tmp/rag_frontend.pid

# 关闭 Docker 容器
cd "$PROJECT_DIR" || exit 1
docker.exe compose -f docker/docker-compose.yml down 2>/dev/null && echo "✓ 数据库和缓存已关闭"

echo "系统已关闭。"
