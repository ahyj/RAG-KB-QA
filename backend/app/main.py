"""
RAG-KB-QA 企业知识库问答系统 - FastAPI 应用入口
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="RAG-KB-QA",
    description="企业级 RAG 知识库问答系统",
    version="0.1.0",
)

# CORS 跨域配置（开发环境允许前端 Vite 开发服务器访问）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    """根路径 - 健康检查"""
    return {"message": "RAG-KB-QA 服务运行中", "version": "0.1.0"}


@app.get("/health")
async def health_check():
    """健康检查接口"""
    return {"status": "ok"}
