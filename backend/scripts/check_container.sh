#!/usr/bin/env bash
# Run only on the disposable CI runner with the migrated service databases.
set -eu
cd "$(dirname "$0")/.."
[[ "$DATABASE_URL" == *@localhost:5433/* && "$REDIS_URL" == redis://localhost:* ]]
name="sru-check-$$"
volume=$(docker volume create)
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$volume" >/dev/null' EXIT
docker build --tag "$name" .
docker run --detach --name "$name" --network host --mount "source=$volume,target=/app/chroma_data" \
  -e PORT=18436 -e RENDER=true -e APP_DEBUG=false -e DATABASE_URL -e REDIS_URL \
  -e CHROMA_PERSIST_DIR=/app/chroma_data -e ANONYMIZED_TELEMETRY=False \
  --health-interval 3s --health-start-period 45s "$name"
ready() {
  for i in {1..40}; do
    if [ "$(docker inspect -f '{{.State.Health.Status}}' "$name")" = healthy ]; then return; fi
    sleep 3
  done
  echo "Container failed its health check" >&2
  exit 1
}
ready
docker exec "$name" sh -ec 'test "$(id -u)" != 0; test -w uploads; test -s chroma_data/chroma.sqlite3; touch chroma_data/probe'
python - <<'PY'
import json, urllib.request
def get(path):
    with urllib.request.urlopen("http://127.0.0.1:18436" + path, timeout=10) as response:
        return json.load(response)
assert "docs" not in get("/")
services = get("/health")["services"]
for service in ("database", "redis", "chromadb"):
    assert services[service].startswith("healthy"), service
print("Non-root, health probe, PostgreSQL, Redis and Chroma passed")
PY
docker stop --time 30 "$name"
test "$(docker inspect -f '{{.State.ExitCode}}' "$name")" != 137
docker start "$name"
ready
docker exec "$name" test -f /app/chroma_data/probe
echo "Volume retained after restart"
