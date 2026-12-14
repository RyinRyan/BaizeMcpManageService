"""SQLAlchemy models of the market tables t_mcp_tool, t_mcp_server, t_mcp_tool_reference and t_mcp_market_usage."""
import uuid

from sqlalchemy import UUID, String, DateTime, func, JSON, UniqueConstraint, Integer
from sqlalchemy.orm import declarative_base
from sqlalchemy import Column

Base = declarative_base()


class McpTool(Base):
    __tablename__ = "t_mcp_tool"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    description = Column(String(255), nullable=False)
    base_url = Column(String(255), nullable=False)
    path = Column(String(255), nullable=False)
    method = Column(String(7), nullable=False)
    author = Column(String(30), nullable=False)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), nullable=False)
    route = Column(JSON, nullable=False)
    input_schema = Column(JSON, nullable=False)
    output_schema = Column(JSON, nullable=False)
    pv = Column(Integer, nullable=False, default=0)
    uv = Column(Integer, nullable=False, default=0)

    __table_args__ = (
        UniqueConstraint("name", name="uq_market_tool_name"),
        UniqueConstraint("base_url", "path", "method", name="uq_base_url_path_method"),
    )


class McpServer(Base):
    __tablename__ = "t_mcp_server"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    description = Column(String(255), nullable=True)
    endpoint = Column(String(255), unique=True, nullable=False)
    author = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), nullable=False)
    pv = Column(Integer, nullable=False, default=0)
    uv = Column(Integer, nullable=False, default=0)


class McpMarketUsage(Base):
    __tablename__ = "t_mcp_market_usage"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(String(255), nullable=False)
    type = Column(String(255), nullable=False)
    server_id = Column(String(255))
    tool_name = Column(String(255))
    create_at = Column(DateTime(timezone=True), default=func.now())


class McpToolReference(Base):
    __tablename__ = "t_mcp_tool_reference"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tool_id = Column(UUID(as_uuid=True), index=True)
    __table_args__ = (UniqueConstraint("server_id", "tool_id", name="uq_market_binding"),)
    server_id = Column(UUID(as_uuid=True))
