-- Prints the migration version and the exact number of rows of every table, to compare two databases.
-- Shows table names and numbers only, no user data.
select 'alembic_version = ' || version_num from alembic_version;
select table_name || ' = ' || (xpath('/row/n/text()',
  query_to_xml(format('select count(*) as n from %I.%I', table_schema, table_name), false, true, '')))[1]::text
from information_schema.tables
where table_schema = 'public' and table_type = 'BASE TABLE'
order by table_name;
