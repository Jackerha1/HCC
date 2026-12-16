#!/usr/bin/env bash
# The procedure assistant pilot on HCC-BE, with data of its own:
#
#   database hcc_pilot, plugin daemon database dify_plugin_pilot (in HCC-BE's dev Postgres)
#   Weaviate volume hcc-pilot-weaviate, plugin storage volume hcc-pilot-plugin-daemon (compose.pilot.yaml)
#   Redis database 1 for HCC-BE, 3 for the agent backend
#
# The parity harness (HCC-BE/parity/stack) and HCC-FE's e2e runs keep hcc, dify_plugin, the shared volumes and Redis
# databases 0 and 2, so they never touch the pilot's data. The machine runs one stack at a time: stop the pilot before
# a parity or e2e run, and stop those before starting the pilot.
#
#   pilot-stack.sh start    HCC-BE's docker services, Weaviate and the plugin daemon on the pilot's data, then the API
#                           server (:8000), its Celery workers and the agent backend (:5050). Calls go straight to the
#                           plugin daemon (:5013), the sandbox (through the SSRF proxy, :8194) and the agent backend,
#                           never through the parity recorder.
#   pilot-stack.sh stop     the processes, then the Weaviate and plugin daemon containers are removed: the next
#                           `docker compose up` of the parity harness or the e2e runs creates them on the shared data
#                           again, and a plain `docker compose start` fails instead of running on the pilot's data
#   pilot-stack.sh status
#   pilot-stack.sh manage <command> [args]   HCC-BE's manage.py with the pilot's environment (database hcc_pilot, the
#                           legal knowledge base switches), for the legal_* commands and weaviate_backup
#
# The web console and chat: HCC-FE/e2e/backend/fe.sh start (:3100) once the backend is up.
# Logs and pid files: pilot-stack/.state/.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
HCC=$(cd "$HERE/../.." && pwd)
BE=$HCC/HCC-BE
STATE=$HERE/.state
PG=hcc-dev-postgres-1
PORT=8000
AGENT_PORT=5050
mkdir -p "$STATE"

compose() {
  HCC_INNER_API_URL=http://host.docker.internal:$PORT \
    docker compose -f "$BE/docker/compose.dev.yaml" -f "$HERE/compose.pilot.yaml" --profile full "$@"
}
# A value of HCC-BE's local-dev.vars (read here, never printed).
dev_var() { sed -n "s/^$1=//p" "$BE/local-dev.vars" | tail -1; }
listening() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
alive() { [[ -f "$1" ]] && kill -0 "$(cat "$1")" 2>/dev/null; }
has_db() { docker exec "$PG" psql -U postgres -At -c "select 1 from pg_database where datname='$1'" | grep -q 1; }
mounted() { docker inspect "$1" --format '{{range .Mounts}}{{.Name}} {{end}}' 2>/dev/null; }
plugin_db() { docker inspect hcc-dev-plugin_daemon-1 --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null |
                sed -n 's/^DB_DATABASE=//p'; }

backend_env() {
  export HCC_ENV_FILE=local-dev.vars DB_DATABASE=hcc_pilot REDIS_DB=1
  export PLUGIN_DAEMON_URL=http://localhost:5013 ENDPOINT_URL_TEMPLATE="http://localhost:5013/e/{hook_id}"
  export CODE_EXECUTION_ENDPOINT=http://127.0.0.1:8194 AGENT_BACKEND_BASE_URL=http://localhost:$AGENT_PORT
  export HOSTED_FETCH_APP_TEMPLATES_MODE=builtin HOSTED_FETCH_PIPELINE_TEMPLATES_MODE=builtin
  # the legal knowledge base workflow runs on the pilot only; the real knowledge base is never written by it
  export LEGAL_KB_ENABLED=true LEGAL_KB_PROTECTED_DATASET_IDS=c996d17c-dbf7-47ee-a316-49932bba2ca3
  export LEGAL_KB_GATE_REQUIRED_DATASET_IDS=
}

agent_env() {
  export AGENT_BACKEND_API_TOKEN AGENT_BACKEND_INNER_API_KEY AGENT_BACKEND_REDIS_URL
  AGENT_BACKEND_API_TOKEN=$(dev_var AGENT_BACKEND_API_TOKEN)
  AGENT_BACKEND_INNER_API_KEY=$(dev_var INNER_API_KEY)
  AGENT_BACKEND_REDIS_URL="redis://:$(dev_var REDIS_PASSWORD)@localhost:$(dev_var REDIS_PORT)/3"
  export AGENT_BACKEND_HCC_API_URL=http://localhost:$PORT AGENT_BACKEND_SANDBOX_URL=http://localhost:5004
  export AGENT_BACKEND_SANDBOX_TOKEN=hcc-dev-agent-sandbox
  export AGENT_BACKEND_STUB_URL_FOR_SANDBOX=http://host.docker.internal:$AGENT_PORT/agent-stub
  export AGENT_BACKEND_FILES_URL_FOR_SANDBOX=http://host.docker.internal:$PORT
}

wait_for() {  # wait_for SECONDS URL
  local i
  for ((i = 0; i < $1; i++)); do curl -sf -m 5 -o /dev/null "$2" && return 0; sleep 1; done
  return 1
}

services() {
  local volume db
  for volume in hcc-pilot-weaviate hcc-pilot-plugin-daemon; do
    docker volume inspect "$volume" >/dev/null 2>&1 || { echo "volume $volume is missing"; exit 1; }
  done
  # the other services as they are (the parity harness may run them with its own settings)
  compose up -d --no-recreate postgres redis minio sandbox ssrf_proxy agent_sandbox 2>&1 | grep -v -E "Running|Started|Created" || true
  for _ in $(seq 1 30); do docker exec "$PG" pg_isready -U postgres -q && break; sleep 1; done
  for db in hcc_pilot dify_plugin_pilot; do has_db "$db" || { echo "database $db is missing"; exit 1; }; done
  # Weaviate and the plugin daemon are created again when they ran on the shared data
  compose up -d weaviate plugin_daemon 2>&1 | grep -v -E "Running|Started|Created|Recreated|Waiting|Healthy|Exited" || true
  [[ " $(mounted hcc-dev-weaviate-1)" == *" hcc-pilot-weaviate "* ]] || { echo "weaviate is not on hcc-pilot-weaviate"; exit 1; }
  [[ " $(mounted hcc-dev-plugin_daemon-1)" == *" hcc-pilot-plugin-daemon "* ]] || { echo "plugin daemon is not on hcc-pilot-plugin-daemon"; exit 1; }
  [[ "$(plugin_db)" == dify_plugin_pilot ]] || { echo "plugin daemon is not on dify_plugin_pilot"; exit 1; }
  # Weaviate answers "ready" a minute or two after it has loaded its shards
  wait_for 240 http://localhost:8089/v1/.well-known/ready || { echo "weaviate is not ready"; exit 1; }
  wait_for 90 http://localhost:5013/health/check || { echo "plugin daemon does not answer"; exit 1; }
  # code runs in the sandbox behind the SSRF proxy: a proxy started before the sandbox answers 502 until restarted
  if ! wait_for 20 http://127.0.0.1:8194/health; then
    docker restart hcc-dev-ssrf_proxy-1 >/dev/null
    wait_for 40 http://127.0.0.1:8194/health || { echo "the sandbox does not answer through the SSRF proxy (:8194)"; exit 1; }
  fi
}

start() {
  local port
  if alive "$STATE/server.pid"; then echo "the pilot is running (server pid $(cat "$STATE/server.pid"))"; return 0; fi
  for port in $PORT $AGENT_PORT; do
    if listening "$port"; then
      echo "port $port is taken (the parity stack or the e2e backend?); stop it first:"; lsof -nP -iTCP:"$port" -sTCP:LISTEN
      exit 1
    fi
  done
  services
  (
    cd "$BE"
    unset VIRTUAL_ENV
    backend_env
    nohup uv run uvicorn config.asgi:application --port "$PORT" >"$STATE/server.log" 2>&1 </dev/null &
    echo $! >"$STATE/server.pid"
    nohup uv run celery -A config worker -l info -Q celery,workflow_team -c 6 \
      >"$STATE/worker.log" 2>&1 </dev/null &
    echo $! >"$STATE/worker.pid"
    # streaming runs of workflow and chatflow apps: a thread for each answer under way
    nohup uv run celery -A config worker -l info -Q workflow_based_app_execution -P threads -c 24 -n runs@%h \
      >"$STATE/worker-runs.log" 2>&1 </dev/null &
    echo $! >"$STATE/worker-runs.pid"
    agent_env
    nohup uv run uvicorn agent_backend.app:app --port "$AGENT_PORT" >"$STATE/agent.log" 2>&1 </dev/null &
    echo $! >"$STATE/agent.pid"
  )
  wait_for 90 "http://localhost:$PORT/health" || { echo "HCC-BE did not start; see $STATE/server.log"; exit 1; }
  echo "pilot up: HCC-BE :$PORT (database hcc_pilot), agent backend :$AGENT_PORT"
}

stop_pid() {
  local file=$1 pid
  alive "$file" || { rm -f "$file"; return 0; }
  pid=$(cat "$file")
  pkill -TERM -P "$pid" 2>/dev/null || true
  kill -TERM "$pid" 2>/dev/null || true
  for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
  if kill -0 "$pid" 2>/dev/null; then pkill -KILL -P "$pid" 2>/dev/null || true; kill -KILL "$pid" 2>/dev/null || true; fi
  rm -f "$file"
}

stop() {
  local name
  for name in server worker worker-runs agent; do stop_pid "$STATE/$name.pid"; done
  compose rm -s -f weaviate plugin_daemon plugin_daemon_permissions >/dev/null 2>&1 || true
  echo "pilot stopped (weaviate and plugin daemon containers removed; their data stays in the pilot's volumes)"
}

manage() {
  cd "$BE"
  unset VIRTUAL_ENV
  backend_env
  exec uv run --quiet python manage.py "$@"
}

status() {
  local name
  for name in server worker worker-runs agent; do
    if alive "$STATE/$name.pid"; then echo "$name pid $(cat "$STATE/$name.pid")"; else echo "$name not running"; fi
  done
  echo "weaviate volume: $(mounted hcc-dev-weaviate-1 | tr ' ' '\n' | grep -E 'weaviate$' || echo none)"
  echo "plugin daemon database: $(plugin_db || true)"
}

case ${1:-} in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  manage) shift; manage "$@" ;;
  *) sed -n '2,24p' "$0"; exit 2 ;;
esac
