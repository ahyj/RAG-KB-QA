#!/bin/bash
# ============================================
#  RAG 知识库问答系统 — 一键停止脚本
# ============================================

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "正在关闭 RAG 知识库问答系统..."

# 关闭后台进程
if [ -f /tmp/rag_backend.pid ]; then
    kill $(cat /tmp/rag_backend.pid) 2>/dev/null && echo "✓ 后端已关闭"
    rm /tmp/rag_backend.pid
fi
if [ -f /tmp/rag_frontend.pid ]; then
    kill $(cat /tmp/rag_frontend.pid) 2>/dev/null && echo "✓ 前端已关闭"
    rm /tmp/rag_frontend.pid
fi

# 关闭 Docker 容器
cd "$PROJECT_DIR"
docker.exe compose -f docker/docker-compose.yml down 2>/dev/null && echo "✓ 数据库和缓存已关闭"

echo "系统已关闭。"
