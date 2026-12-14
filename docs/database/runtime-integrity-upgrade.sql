-- Review only for existing PostgreSQL installations. Run the check script first.
-- Execute only missing indexes, one statement at a time in autocommit mode.
-- Stop on any error. Never retry blindly after a failed concurrent build.
CREATE UNIQUE INDEX CONCURRENTLY uq_market_tool_name ON t_mcp_tool (name);
CREATE UNIQUE INDEX CONCURRENTLY uq_baize_tool_name ON t_mcp_baize_tool (tool_name);
CREATE UNIQUE INDEX CONCURRENTLY uq_market_binding ON t_mcp_tool_reference (server_id, tool_id);
CREATE INDEX CONCURRENTLY ix_t_mcp_tool_reference_tool_id ON t_mcp_tool_reference (tool_id);
CREATE INDEX CONCURRENTLY ix_t_mcp_baize_tool_app_id ON t_mcp_baize_tool (app_id);
