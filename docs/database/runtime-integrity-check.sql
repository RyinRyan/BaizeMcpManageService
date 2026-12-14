-- Read only. Confirm schema and review all existing index definitions first.
SELECT current_database(), current_schema();
SELECT idx.indrelid::regclass, idx.indisvalid, pg_get_indexdef(idx.indexrelid)
FROM pg_index idx
WHERE idx.indrelid IN ('t_mcp_tool'::regclass, 't_mcp_tool_reference'::regclass, 't_mcp_baize_tool'::regclass);
SELECT name, count(*) FROM t_mcp_tool GROUP BY name HAVING count(*) > 1;
SELECT tool_name, count(*) FROM t_mcp_baize_tool GROUP BY tool_name HAVING count(*) > 1;
SELECT server_id, tool_id, count(*) FROM t_mcp_tool_reference GROUP BY server_id, tool_id HAVING count(*) > 1;
SELECT count(*) AS orphan_bindings FROM t_mcp_tool_reference r
LEFT JOIN t_mcp_tool t ON r.tool_id = t.id
LEFT JOIN t_mcp_server s ON r.server_id = s.id
WHERE s.id IS NULL OR t.id IS NULL;
