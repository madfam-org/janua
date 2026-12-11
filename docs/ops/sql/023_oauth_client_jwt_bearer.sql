-- 023_oauth_client_jwt_bearer — owner-applied DDL for Janua (PostgreSQL).
--
-- WHY THIS FILE EXISTS. promote-to-prod does NOT run migrations (RFC 0001,
-- pattern B; docs/runbooks/ALEMBIC_CONVERGENCE.md). DDL is applied BY HAND,
-- through Enclii's migration adapter where one exists (record the gap where it
-- does not), and the ledger apps/api/alembic/PROD_ALEMBIC_STATE.json is then
-- refreshed in a separate, reviewed PR after reading the database back. This
-- file is object-for-object the same as
-- apps/api/alembic/versions/023_oauth_client_jwt_bearer.py (enforced by
-- apps/api/tests/unit/test_oauth_client_jwt_bearer_postgres.py, which applies
-- BOTH to scratch databases and compares the catalogs).
--
-- ORDER DOES NOT MATTER FOR AVAILABILITY. Only the jwt-bearer grant and its
-- admin routes (/api/v1/oauth/clients/{id}/jwt-bearer) read this table. An
-- image with revision 023 on a database without it refuses that one grant
-- (invalid_grant) and answers 503 on the admin routes; every other token flow
-- is unchanged. This table on a database whose image predates 023 is never
-- read. docs/jwt-bearer-grant.md has the rest.
--
-- HOW TO RUN (same shape as 022): in the data/postgres pod,
--   psql -U postgres -d janua -v ON_ERROR_STOP=1 -f 023_oauth_client_jwt_bearer.sql
-- One transaction. Idempotent: re-running it after success changes nothing and
-- still exits 0. It refuses (and rolls back everything) unless alembic_version
-- holds exactly one row reading 022_user_primary_organization or
-- 023_oauth_client_jwt_bearer.
--
-- WHAT IT DOES:
--   * creates oauth_client_jwt_bearer_bindings (owned by `enclii`, empty):
--       client_id         UUID PK -> oauth_clients(id) ON DELETE CASCADE
--       principal_user_id UUID NOT NULL UNIQUE -> users(id) ON DELETE RESTRICT
--       jwks              JSONB NOT NULL
--       created_by        UUID NOT NULL -> users(id) ON DELETE RESTRICT
--       created_at        TIMESTAMP NOT NULL
--       updated_at        TIMESTAMP NOT NULL
--     The foreign keys take short locks on oauth_clients and users; a new,
--     empty table means nothing to validate. lock_timeout bounds the wait; on
--     timeout everything rolls back and it can be re-run.
--   * grants the app role `janua` SELECT, INSERT, UPDATE (no DELETE: revoking a
--     key is an UPDATE of `jwks`, and the cascade runs as the table owner).
--   * no existing table, column, index or grant changes.
--   * moves alembic_version 022 -> 023.

\set ON_ERROR_STOP on

BEGIN;

SET LOCAL lock_timeout = '5s';
SET LOCAL ROLE enclii;

DO $$
DECLARE
  n integer;
  v text;
BEGIN
  SELECT count(*), min(version_num) INTO n, v FROM alembic_version;
  IF n <> 1 OR v NOT IN ('022_user_primary_organization', '023_oauth_client_jwt_bearer') THEN
    RAISE EXCEPTION 'expected alembic_version 022_user_primary_organization (or 023_oauth_client_jwt_bearer), found % row(s), %', n, v;
  END IF;
END
$$;

-- Constraint names are explicit and match what alembic emits, so the two
-- paths agree.
CREATE TABLE IF NOT EXISTS oauth_client_jwt_bearer_bindings (
  client_id UUID NOT NULL,
  principal_user_id UUID NOT NULL,
  jwks JSONB NOT NULL,
  created_by UUID NOT NULL,
  created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
  updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
  CONSTRAINT pk_oauth_client_jwt_bearer_bindings PRIMARY KEY (client_id),
  CONSTRAINT uq_oauth_client_jwt_bearer_bindings_principal_user_id UNIQUE (principal_user_id),
  CONSTRAINT fk_oauth_client_jwt_bearer_bindings_client_id_oauth_clients
    FOREIGN KEY (client_id) REFERENCES oauth_clients (id) ON DELETE CASCADE,
  CONSTRAINT fk_oauth_client_jwt_bearer_bindings_principal_user_id_users
    FOREIGN KEY (principal_user_id) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT fk_oauth_client_jwt_bearer_bindings_created_by_users
    FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE RESTRICT
);

GRANT SELECT, INSERT, UPDATE ON oauth_client_jwt_bearer_bindings TO janua;

UPDATE alembic_version
   SET version_num = '023_oauth_client_jwt_bearer'
 WHERE version_num = '022_user_primary_organization';

DO $$
BEGIN
  IF (SELECT count(*) FROM alembic_version WHERE version_num = '023_oauth_client_jwt_bearer') <> 1 THEN
    RAISE EXCEPTION 'alembic_version did not land on 023_oauth_client_jwt_bearer';
  END IF;
END
$$;

COMMIT;

-- Post-commit verification (read-only; paste the output into the ledger PR):
--   SELECT version_num FROM alembic_version;            -- 023_oauth_client_jwt_bearer
--   SELECT tableowner FROM pg_tables WHERE tablename = 'oauth_client_jwt_bearer_bindings';  -- enclii
--   SELECT column_name, data_type, is_nullable
--     FROM information_schema.columns
--    WHERE table_schema = 'public' AND table_name = 'oauth_client_jwt_bearer_bindings'
--    ORDER BY column_name;
--     -- client_id | uuid | NO
--     -- created_at | timestamp without time zone | NO
--     -- created_by | uuid | NO
--     -- jwks | jsonb | NO
--     -- principal_user_id | uuid | NO
--     -- updated_at | timestamp without time zone | NO
--   SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
--    WHERE conrelid = 'public.oauth_client_jwt_bearer_bindings'::regclass ORDER BY conname;
--     -- fk_oauth_client_jwt_bearer_bindings_client_id_oauth_clients | FOREIGN KEY (client_id) REFERENCES oauth_clients(id) ON DELETE CASCADE
--     -- fk_oauth_client_jwt_bearer_bindings_created_by_users | FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
--     -- fk_oauth_client_jwt_bearer_bindings_principal_user_id_users | FOREIGN KEY (principal_user_id) REFERENCES users(id) ON DELETE RESTRICT
--     -- pk_oauth_client_jwt_bearer_bindings | PRIMARY KEY (client_id)
--     -- uq_oauth_client_jwt_bearer_bindings_principal_user_id | UNIQUE (principal_user_id)
--   SELECT has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'SELECT'),
--          has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'INSERT'),
--          has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'UPDATE'),
--          has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'DELETE');  -- t, t, t, f
--   SELECT count(*) FROM oauth_client_jwt_bearer_bindings;    -- 0
--
-- scripts/alembic_converge.py --check only knows revisions 012-016, so it does
-- not verify this one: the queries above ARE the readback for 023 (as for
-- 017-022). Only after reading the database back: a reviewed PR moving
-- PROD_ALEMBIC_STATE.json to 023_oauth_client_jwt_bearer, with that output.
