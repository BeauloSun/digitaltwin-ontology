SELECT table_schema, table_name,
       (xpath('/row/cnt/text()',
              query_to_xml(format('SELECT count(*) AS cnt FROM %I.%I', table_schema, table_name),
                           false, true, '')))[1]::text::bigint AS row_count
FROM information_schema.tables
WHERE table_type = 'BASE TABLE'
  AND (table_schema LIKE 'source_bank_%' OR table_schema LIKE 'source_cement_%')
ORDER BY row_count DESC, table_schema;