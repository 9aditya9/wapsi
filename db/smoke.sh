#!/bin/sh
# Prove the two properties that matter, against a real Postgres, then tear it down.
# 1. A session scoped to user A cannot read user B's rows, even with B's row id.
# 2. The stored bytes are ciphertext: the plaintext is not in the column.
set -eu
IMAGE=${IMAGE:-postgres:16-alpine}
NAME=${NAME:-wapsi-rls-$$}
KEY='synthetic-key-for-the-test'
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker run -d --name "$NAME" -e POSTGRES_PASSWORD=test -e POSTGRES_DB=wapsi "$IMAGE" >/dev/null
for _ in $(seq 1 40); do
  docker exec "$NAME" pg_isready -U postgres -d wapsi >/dev/null 2>&1 && break
  sleep 0.5
done
psql_run() { docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 -U postgres -d wapsi -qtA "$@"; }
# The application role owns nothing and is not a superuser, so the policies apply to it.
app_run() { docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 -U postgres -d wapsi -qtA -c "SET ROLE wapsi_app" -c "$@"; }
app_as() { docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 -U postgres -d wapsi -qtA -c "SET ROLE wapsi_app" -c "SET app.user_id = '$1'" -c "$2"; }
psql_run < db/schema.sql >/dev/null
psql_run <<SQL
INSERT INTO accounts (id, owner_id, label) VALUES
  ('11111111-1111-1111-1111-111111111111', 'user-a', 'A savings'),
  ('22222222-2222-2222-2222-222222222222', 'user-b', 'B savings');
SQL
A_STATEMENT=$(psql_run <<SQL
SET app.user_id = 'user-a';
SELECT store_statement('11111111-1111-1111-1111-111111111111', 'user-a', 'A private statement text', '$KEY');
SQL
)
B_STATEMENT=$(psql_run <<SQL
SET app.user_id = 'user-b';
SELECT store_statement('22222222-2222-2222-2222-222222222222', 'user-b', 'B private statement text', '$KEY');
SQL
)
echo "A_STATEMENT=$A_STATEMENT"
echo "B_STATEMENT=$B_STATEMENT"

echo "A_SEES=$(app_as user-a 'SELECT count(*) FROM statements')"
echo "A_SEES_OWN=$(app_as user-a "SELECT count(*) FROM statements WHERE owner_id = 'user-a'")"
echo "A_READS_B_BY_ID=$(app_as user-a "SELECT count(*) FROM statements WHERE id = '$B_STATEMENT'")"
echo "A_DECRYPTS_B=$(app_as user-a "SELECT coalesce(read_statement('$B_STATEMENT', '$KEY'), 'nothing')")"
echo "A_DECRYPTS_OWN=$(app_as user-a "SELECT read_statement('$A_STATEMENT', '$KEY')")"
echo "A_ACCOUNTS=$(app_as user-a "SELECT string_agg(label, ',') FROM accounts")"
echo "NO_SESSION=$(app_run 'SELECT count(*) FROM statements')"
# A control: the same query as the superuser sees everything, which is why the test runs
# as the application role and why this line exists.
echo "SUPERUSER_SEES=$(psql_run -c 'SELECT count(*) FROM statements')"
echo "PLAINTEXT_IN_COLUMN=$(app_as user-a "SELECT count(*) FROM statements WHERE encode(payload, 'escape') LIKE '%private statement%'")"
echo "WRONG_KEY=$(app_as user-a "SELECT coalesce(read_statement('$A_STATEMENT', 'not-the-key'), 'refused')" 2>/dev/null || echo refused)"
