#!/bin/sh
# Prove the two properties that matter, against a real Postgres, then tear it down.
# 1. A session scoped to user A cannot read user B's rows, even with B's row id.
# 2. The stored bytes are ciphertext: the plaintext is not in the column.
set -eu
# The schema is read relative to this script, not to the caller's working directory: run from
# anywhere, it still finds it.
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
IMAGE=${IMAGE:-postgres:16-alpine}
NAME=${NAME:-wapsi-rls-$$}
KEY='synthetic-key-for-the-test'
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
# A killed run leaves its container behind, and Docker refuses a name until the old container is
# gone - so the name is cleared and waited for rather than assumed free. Without this, back-to-back
# runs collide with the previous container while it is still shutting down.
docker rm -f "$NAME" >/dev/null 2>&1 || true
for _ in $(seq 1 50); do
  docker ps -a --format '{{.Names}}' | grep -qx "$NAME" || break
  sleep 0.2
done
docker run -d --name "$NAME" -e POSTGRES_PASSWORD=test -e POSTGRES_DB=wapsi "$IMAGE" >/dev/null
# Ready means a query answers, not that the socket is listening. The entrypoint starts a temporary
# server to create POSTGRES_DB and stops it again, and pg_isready says yes to that one too: a run
# that trusted it got "FATAL: the database system is shutting down" from the first real psql.
# 240 half-seconds because a first run on a machine without the image has to pull it; both the
# count and the gap are knobs so a test can prove the retry without waiting two minutes for it.
READY_TRIES=${READY_TRIES:-240}
READY_SLEEP=${READY_SLEEP:-0.5}
ready=0
for _ in $(seq 1 "$READY_TRIES"); do
  if docker exec "$NAME" psql -U postgres -d wapsi -qtA -c 'select 1' >/dev/null 2>&1; then
    ready=1; break
  fi
  sleep "$READY_SLEEP"
done
if [ "$ready" -ne 1 ]; then
  echo "SMOKE_ERROR=the database did not become ready in 120s" >&2
  docker logs "$NAME" 2>&1 | tail -20 >&2 || true
  exit 1
fi
psql_run() { docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 -U postgres -d wapsi -qtA "$@"; }
# The application role owns nothing and is not a superuser, so the policies apply to it.
app_run() { docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 -U postgres -d wapsi -qtA -c "SET ROLE wapsi_app" -c "$@"; }
app_as() { docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 -U postgres -d wapsi -qtA -c "SET ROLE wapsi_app" -c "SET app.user_id = '$1'" -c "$2"; }
psql_run < "$DIR/schema.sql" >/dev/null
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
# The last line is a completion marker: a caller can tell "the checks all ran" from "the script
# died halfway and printed some of them".
echo "SMOKE_OK=1"
