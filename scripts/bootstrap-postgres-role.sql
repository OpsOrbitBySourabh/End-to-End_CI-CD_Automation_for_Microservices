-- Run once from a host with private VNet connectivity to the Flexible Server.
-- psql prompts silently for the app password stored as postgres-app-password in Key Vault.
SELECT 'CREATE ROLE shopapp LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'shopapp')
\gexec

\prompt -s app_password 'Paste postgres-app-password from Key Vault: '
ALTER ROLE shopapp PASSWORD :'app_password';
GRANT CONNECT ON DATABASE shop TO shopapp;
\connect shop
GRANT USAGE, CREATE ON SCHEMA public TO shopapp;
