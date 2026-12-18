-- Row level security and encryption at rest for Wapsi's synthetic data.
--
-- Every table that holds a user's statement data is owned by exactly one user, and the
-- database enforces that rather than the application. The application sets
-- app.user_id for the session; a query that forgets to set it sees nothing at all.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS accounts (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id    text NOT NULL,
    label       text NOT NULL
);

CREATE TABLE IF NOT EXISTS statements (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id     uuid NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    owner_id       text NOT NULL,
    -- Ciphertext only: the plaintext never reaches a column, a log or a backup.
    payload        bytea NOT NULL,
    received_on    date NOT NULL DEFAULT current_date
);

CREATE INDEX IF NOT EXISTS statements_owner ON statements (owner_id);

ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE statements ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts FORCE ROW LEVEL SECURITY;
ALTER TABLE statements FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS accounts_owner ON accounts;
CREATE POLICY accounts_owner ON accounts
    USING (owner_id = current_setting('app.user_id', true))
    WITH CHECK (owner_id = current_setting('app.user_id', true));

DROP POLICY IF EXISTS statements_owner ON statements;
CREATE POLICY statements_owner ON statements
    USING (owner_id = current_setting('app.user_id', true))
    WITH CHECK (owner_id = current_setting('app.user_id', true));

-- The application role owns nothing and can bypass nothing.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wapsi_app') THEN
        CREATE ROLE wapsi_app NOLOGIN;
    END IF;
END
$$;
GRANT USAGE ON SCHEMA public TO wapsi_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON accounts, statements TO wapsi_app;

-- Encrypt on the way in, decrypt on the way out, with the key supplied per session.
CREATE OR REPLACE FUNCTION store_statement(p_account uuid, p_owner text, p_plaintext text, p_key text)
RETURNS uuid LANGUAGE sql SECURITY INVOKER AS $$
    INSERT INTO statements (account_id, owner_id, payload)
    VALUES (p_account, p_owner, pgp_sym_encrypt(p_plaintext, p_key))
    RETURNING id;
$$;

GRANT EXECUTE ON FUNCTION store_statement(uuid, text, text, text) TO wapsi_app;

CREATE OR REPLACE FUNCTION read_statement(p_id uuid, p_key text)
RETURNS text LANGUAGE sql SECURITY INVOKER AS $$
    SELECT pgp_sym_decrypt(payload, p_key) FROM statements WHERE id = p_id;
$$;

GRANT EXECUTE ON FUNCTION read_statement(uuid, text) TO wapsi_app;
