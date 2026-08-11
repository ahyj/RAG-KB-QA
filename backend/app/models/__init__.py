"""数据库模型模块（导入所有模型以确保建表时包含）"""
from app.models.user import User
from app.models.document import Document, DocumentChunk
from app.models.conversation import Conversation, Message
