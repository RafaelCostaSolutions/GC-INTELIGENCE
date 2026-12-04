-- Development-only roles. Production credentials must be provisioned by the platform operator.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gc_app') THEN
        CREATE ROLE gc_app LOGIN PASSWORD 'gc_app_dev_only'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

GRANT CONNECT ON DATABASE gc_intelligence TO gc_app;
GRANT USAGE ON SCHEMA public TO gc_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gc_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gc_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO gc_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO gc_app;
