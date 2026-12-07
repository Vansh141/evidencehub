-- Runs once when the Docker postgres volume is first created.
-- The main database is created from POSTGRES_DB; this adds the integration-test database.
CREATE DATABASE evidencehub_test;
