-- Allow previous releases to keep writing during a rolling upgrade.
-- Avoid ALTER (and its ownership requirement) on installations with the column.
DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 't_mcp_server'::regclass
          AND attname = 'normalized_endpoint' AND NOT attisdropped
    ) THEN
        ALTER TABLE t_mcp_server ADD COLUMN normalized_endpoint VARCHAR(255);
    END IF;
END
$migration$;
