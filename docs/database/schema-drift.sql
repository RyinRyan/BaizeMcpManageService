-- Read only. Use the service search_path. Empty result means matching columns.
WITH expected(rel, col, typ, required) AS (VALUES
    ('t_mcp_market_usage', 'id', 'uuid', true),
    ('t_mcp_market_usage', 'user_id', 'character varying(255)', true),
    ('t_mcp_market_usage', 'type', 'character varying(255)', true),
    ('t_mcp_market_usage', 'server_id', 'character varying(255)', false),
    ('t_mcp_market_usage', 'tool_name', 'character varying(255)', false),
    ('t_mcp_market_usage', 'create_at', 'timestamp with time zone', false),
    ('t_mcp_server', 'id', 'uuid', true),
    ('t_mcp_server', 'name', 'character varying(255)', true),
    ('t_mcp_server', 'description', 'character varying(255)', false),
    ('t_mcp_server', 'endpoint', 'character varying(255)', true),
    ('t_mcp_server', 'normalized_endpoint', 'character varying(255)', false),
    ('t_mcp_server', 'author', 'character varying(255)', false),
    ('t_mcp_server', 'created_at', 'timestamp without time zone', true),
    ('t_mcp_server', 'updated_at', 'timestamp without time zone', true),
    ('t_mcp_server', 'pv', 'integer', true),
    ('t_mcp_server', 'uv', 'integer', true),
    ('t_mcp_tool', 'id', 'uuid', true),
    ('t_mcp_tool', 'name', 'character varying(255)', true),
    ('t_mcp_tool', 'description', 'character varying(255)', true),
    ('t_mcp_tool', 'base_url', 'character varying(255)', true),
    ('t_mcp_tool', 'path', 'character varying(255)', true),
    ('t_mcp_tool', 'method', 'character varying(7)', true),
    ('t_mcp_tool', 'author', 'character varying(30)', true),
    ('t_mcp_tool', 'created_at', 'timestamp without time zone', true),
    ('t_mcp_tool', 'updated_at', 'timestamp without time zone', true),
    ('t_mcp_tool', 'route', 'json', true),
    ('t_mcp_tool', 'input_schema', 'json', true),
    ('t_mcp_tool', 'output_schema', 'json', true),
    ('t_mcp_tool', 'pv', 'integer', true),
    ('t_mcp_tool', 'uv', 'integer', true),
    ('t_mcp_tool_reference', 'id', 'uuid', true),
    ('t_mcp_tool_reference', 'tool_id', 'uuid', false),
    ('t_mcp_tool_reference', 'server_id', 'uuid', false),
    ('t_mcp_baize_tool', 'id', 'uuid', true),
    ('t_mcp_baize_tool', 'agent_name', 'text', true),
    ('t_mcp_baize_tool', 'tool_name', 'text', true),
    ('t_mcp_baize_tool', 'tool_openapi', 'text', true),
    ('t_mcp_baize_tool', 'app_id', 'text', true),
    ('t_mcp_baize_tool', 'author', 'character varying(30)', true),
    ('t_mcp_baize_tool', 'created_at', 'timestamp without time zone', true),
    ('t_mcp_baize_tool', 'pv', 'integer', true),
    ('t_mcp_baize_tool', 'uv', 'integer', true),
    ('t_mcp_baize_usage', 'id', 'uuid', true),
    ('t_mcp_baize_usage', 'user_id', 'character varying(255)', true),
    ('t_mcp_baize_usage', 'created_at', 'timestamp without time zone', true),
    ('t_mcp_baize_usage', 'type', 'character varying(255)', true),
    ('t_mcp_baize_usage', 'tool_name', 'character varying(255)', false)
), actual AS (
    SELECT c.relname::text AS rel, a.attname::text AS col,
           format_type(a.atttypid, a.atttypmod) AS typ, a.attnotnull AS required,
           a.atthasdef OR a.attidentity <> '' OR a.attgenerated <> '' AS supplied
    FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
    WHERE c.relname IN (SELECT rel FROM expected) AND pg_table_is_visible(c.oid)
      AND a.attnum > 0 AND NOT a.attisdropped
)
SELECT rel, col, e.typ AS expected_type, a.typ AS actual_type,
       e.required AS expected_required, a.required AS actual_required,
       CASE WHEN a.col IS NULL THEN 'missing column'
            WHEN e.col IS NULL AND a.required AND NOT a.supplied THEN 'check insert or trigger'
            WHEN e.col IS NULL THEN 'extra column'
            ELSE 'review type or nullability' END AS finding
FROM expected e FULL JOIN actual a USING (rel, col)
WHERE e.typ IS DISTINCT FROM a.typ OR e.required IS DISTINCT FROM a.required
ORDER BY rel, col;
