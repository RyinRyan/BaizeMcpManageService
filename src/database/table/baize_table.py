"""SQLAlchemy models of the Baize tables t_mcp_baize_tool and t_mcp_baize_usage."""
import uuid

from sqlalchemy import Column, Text, UUID, String, DateTime, func, Integer, UniqueConstraint
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class BaizeTool(Base):
    __tablename__ = "t_mcp_baize_tool"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_name = Column(Text, nullable=False)
    tool_name = Column(Text, nullable=False)
    tool_openapi = Column(Text, nullable=False)
    app_id = Column(Text, nullable=False, index=True)
    __table_args__ = (UniqueConstraint("tool_name", name="uq_baize_tool_name"),)
    author = Column(String(30), nullable=False)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    pv = Column(Integer, nullable=False, default=0)
    uv = Column(Integer, nullable=False, default=0)


class BaizeServerUsage(Base):
    __tablename__ = "t_mcp_baize_usage"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    type = Column(String(255), nullable=False)
    tool_name = Column(String(255))
