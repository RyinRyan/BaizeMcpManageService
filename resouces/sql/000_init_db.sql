CREATE TABLE IF NOT EXISTS t_mcp_tool (
    id UUID NOT NULL,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(255) NOT NULL,
    base_url VARCHAR(255) NOT NULL,
    path VARCHAR(255) NOT NULL,
    method VARCHAR(7) NOT NULL,
    author VARCHAR(30) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    route JSON NOT NULL,
    input_schema JSON NOT NULL,
    output_schema JSON NOT NULL,
    pv INTEGER NOT NULL,
    uv INTEGER NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_market_tool_name UNIQUE (name),
    CONSTRAINT uq_base_url_path_method UNIQUE (base_url, path, method)
);

CREATE TABLE IF NOT EXISTS t_mcp_server (
    id UUID NOT NULL,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(255),
    endpoint VARCHAR(255) NOT NULL,
    normalized_endpoint VARCHAR(255),
    author VARCHAR(255),
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    pv INTEGER NOT NULL,
    uv INTEGER NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (endpoint)
);

CREATE TABLE IF NOT EXISTS t_mcp_market_usage (
    id UUID NOT NULL,
    user_id VARCHAR(255) NOT NULL,
    type VARCHAR(255) NOT NULL,
    server_id VARCHAR(255),
    tool_name VARCHAR(255),
    create_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS t_mcp_tool_reference (
    id UUID NOT NULL,
    tool_id UUID,
    server_id UUID,
    PRIMARY KEY (id),
    CONSTRAINT uq_market_binding UNIQUE (server_id, tool_id)
);

CREATE INDEX IF NOT EXISTS ix_t_mcp_tool_reference_tool_id ON t_mcp_tool_reference (tool_id);

CREATE TABLE IF NOT EXISTS t_mcp_baize_tool (
    id UUID NOT NULL,
    agent_name TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    tool_openapi TEXT NOT NULL,
    app_id TEXT NOT NULL,
    author VARCHAR(30) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    pv INTEGER NOT NULL,
    uv INTEGER NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_baize_tool_name UNIQUE (tool_name)
);

CREATE INDEX IF NOT EXISTS ix_t_mcp_baize_tool_app_id ON t_mcp_baize_tool (app_id);

CREATE TABLE IF NOT EXISTS t_mcp_baize_usage (
    id UUID NOT NULL,
    user_id VARCHAR(255) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    type VARCHAR(255) NOT NULL,
    tool_name VARCHAR(255),
    PRIMARY KEY (id)
);
