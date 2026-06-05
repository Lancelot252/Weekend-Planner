#!/bin/bash

set -euo pipefail

API_PORT=3000
FRONTEND_PORT=5173
NO_INSTALL=0
SKIP_PYTHON_DEPS=0
NO_BROWSER=0
CHECK_ONLY=0

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVER_DIR="$ROOT_DIR/server"
FRONTEND_DIR="$ROOT_DIR/frontend"
CACHE_DIR="$ROOT_DIR/memory/npm-cache"
CONFIG_PATH="$ROOT_DIR/config.json"
LOCAL_CONFIG_PATH="$ROOT_DIR/quick-start.local.sh"
VENV_PYTHON="$ROOT_DIR/.venv/bin/python"

NODE_CMD=""
NPM_CMD=""
PYTHON_CMD=""
API_PORT_BUSY=0
FRONTEND_PORT_BUSY=0

print_section() {
  printf '\n==> %s\n' "$1"
}

usage() {
  cat <<'EOF'
Usage: ./quick-start.command [options]

Options:
  --api-port <port>         API port, default 3000
  --frontend-port <port>    Frontend port, default 5173
  --no-install              Skip npm/pip install
  --skip-python-deps        Skip Python dependency check/install
  --no-browser              Do not open browser automatically
  --check-only              Only print checks and commands, do not start services
  -h, --help                Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --api-port)
      API_PORT="${2:?missing value for --api-port}"
      shift 2
      ;;
    --frontend-port)
      FRONTEND_PORT="${2:?missing value for --frontend-port}"
      shift 2
      ;;
    --no-install)
      NO_INSTALL=1
      shift
      ;;
    --skip-python-deps)
      SKIP_PYTHON_DEPS=1
      shift
      ;;
    --no-browser)
      NO_BROWSER=1
      shift
      ;;
    --check-only)
      CHECK_ONLY=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ -f "$LOCAL_CONFIG_PATH" ]]; then
  # shellcheck disable=SC1090
  source "$LOCAL_CONFIG_PATH"
fi

resolve_cmd() {
  local configured="${1:-}"
  local name="$2"
  if [[ -n "$configured" ]]; then
    if [[ -x "$configured" ]]; then
      printf '%s\n' "$configured"
      return 0
    fi
    echo "Configured command is not executable: $configured" >&2
    exit 1
  fi

  if command -v "$name" >/dev/null 2>&1; then
    command -v "$name"
    return 0
  fi

  echo "Missing command '$name'." >&2
  exit 1
}

get_port_owner() {
  local port="$1"
  lsof -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | awk 'NR>1 {print $1 " PID=" $2}' | paste -sd ', ' -
}

is_port_busy() {
  local port="$1"
  lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
}

assert_llm_config() {
  if [[ ! -f "$CONFIG_PATH" ]]; then
    echo "Missing config.json. Copy config.example.json to config.json and fill llm.api_key before starting demo AI mode." >&2
    exit 1
  fi

  if ! grep -q '"api_key"' "$CONFIG_PATH"; then
    echo "config.json is missing llm.api_key." >&2
    exit 1
  fi

  if grep -Eq '"api_key"\s*:\s*(""|"YOUR_API_KEY_HERE")' "$CONFIG_PATH"; then
    echo "LLM is not configured. Fill llm.api_key in config.json; demo mode has no rule/mock plan fallback." >&2
    exit 1
  fi
}

ensure_node_deps() {
  local directory="$1"
  local label="$2"
  local install_needed=0

  if [[ "$NO_INSTALL" -eq 1 ]]; then
    echo "$label dependencies: OK"
    return 0
  fi

  if [[ ! -d "$directory/node_modules" ]]; then
    install_needed=1
  elif [[ "$directory/package-lock.json" -nt "$directory/node_modules/.package-lock.json" ]]; then
    install_needed=1
  elif [[ "$directory/package.json" -nt "$directory/node_modules/.package-lock.json" ]]; then
    install_needed=1
  fi

  if [[ "$install_needed" -eq 0 ]]; then
    echo "$label dependencies: OK"
    return 0
  fi

  print_section "Installing $label dependencies"
  mkdir -p "$CACHE_DIR"
  (
    cd "$directory"
    "$NPM_CMD" install --cache "$CACHE_DIR"
  )
}

ensure_python_deps() {
  if [[ "$SKIP_PYTHON_DEPS" -eq 1 || "$NO_INSTALL" -eq 1 ]]; then
    echo "Python dependency check: skipped"
    return 0
  fi

  if "$PYTHON_CMD" -c "import pydantic, httpx" >/dev/null 2>&1; then
    echo "Python dependencies: OK"
    return 0
  fi

  print_section "Installing Python dependencies"
  (
    cd "$ROOT_DIR"
    "$PYTHON_CMD" -m pip install -r requirements.txt
  )
}

wait_http_ready() {
  local url="$1"
  local label="$2"
  local timeout="${3:-45}"
  local elapsed=0

  while [[ "$elapsed" -lt "$timeout" ]]; do
    if curl -fsS "$url" >/dev/null 2>&1; then
      echo "$label ready: $url"
      return 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done

  echo "$label did not become reachable at $url within ${timeout} seconds." >&2
  exit 1
}

open_terminal_window() {
  local title="$1"
  local directory="$2"
  local command="$3"
  osascript - "$directory" "$title" "$command" <<'EOF' >/dev/null
on run argv
  set directoryPath to item 1 of argv
  set titleText to item 2 of argv
  set shellCommand to item 3 of argv
tell application "Terminal"
  activate
  do script "printf '\\e]1;%s\\a' " & quoted form of titleText & "; cd " & quoted form of directoryPath & "; " & shellCommand
end tell
end run
EOF
}

quote_shell() {
  printf "%q" "$1"
}

print_section "Checking tools"
NODE_CMD="$(resolve_cmd "${NODE_CMD:-}" node)"
NPM_CMD="$(resolve_cmd "${NPM_CMD:-}" npm)"
if [[ -x "$VENV_PYTHON" && -z "${PYTHON_CMD:-}" ]]; then
  PYTHON_CMD="$VENV_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_CMD="$(resolve_cmd "${PYTHON_CMD:-}" python3)"
else
  PYTHON_CMD="$(resolve_cmd "${PYTHON_CMD:-}" python)"
fi
echo "Node:   $NODE_CMD"
echo "npm:    $NPM_CMD"
echo "Python: $PYTHON_CMD"

print_section "Checking ports"
if is_port_busy "$API_PORT"; then
  API_PORT_BUSY=1
  echo "API port $API_PORT is already in use by $(get_port_owner "$API_PORT"); the script will reuse it."
else
  echo "API port $API_PORT is available."
fi
if is_port_busy "$FRONTEND_PORT"; then
  FRONTEND_PORT_BUSY=1
  echo "Frontend port $FRONTEND_PORT is already in use by $(get_port_owner "$FRONTEND_PORT"); the script will reuse it."
else
  echo "Frontend port $FRONTEND_PORT is available."
fi

print_section "Checking LLM config"
assert_llm_config
echo "LLM config: OK"

print_section "Checking dependencies"
ensure_python_deps
ensure_node_deps "$SERVER_DIR" "server"
ensure_node_deps "$FRONTEND_DIR" "frontend"

API_URL="http://127.0.0.1:$API_PORT"
FRONTEND_URL="http://127.0.0.1:$FRONTEND_PORT"
API_HEALTH_URL="$API_URL/api/demo-mock/summary"

PYTHON_QUOTED="$(quote_shell "$PYTHON_CMD")"
NODE_QUOTED="$(quote_shell "$NODE_CMD")"

API_COMMAND="PORT=$API_PORT FRONTEND_DEV_URL=$FRONTEND_URL PYTHON=$PYTHON_QUOTED $NODE_QUOTED $(quote_shell "$SERVER_DIR/node_modules/nodemon/bin/nodemon.js") index.js"
if [[ ! -f "$SERVER_DIR/node_modules/nodemon/bin/nodemon.js" ]]; then
  API_COMMAND="PORT=$API_PORT FRONTEND_DEV_URL=$FRONTEND_URL PYTHON=$PYTHON_QUOTED $NODE_QUOTED index.js"
fi

VITE_SCRIPT="$FRONTEND_DIR/node_modules/vite/bin/vite.js"
if [[ ! -f "$VITE_SCRIPT" ]]; then
  echo "Missing Vite entry script at $VITE_SCRIPT. Run without --no-install or run npm install in frontend/." >&2
  exit 1
fi
FRONTEND_COMMAND="VITE_USE_REAL_API=true VITE_API_BASE=$API_URL/api $NODE_QUOTED $(quote_shell "$VITE_SCRIPT") --host 127.0.0.1 --port $FRONTEND_PORT"

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  print_section "Check complete"
  echo "API command:       cd $SERVER_DIR; $API_COMMAND"
  echo "Frontend command:  cd $FRONTEND_DIR; $FRONTEND_COMMAND"
  echo "Frontend URL:      $FRONTEND_URL"
  exit 0
fi

print_section "Starting services"
if [[ "$API_PORT_BUSY" -eq 1 ]]; then
  echo "Skipping API start because port $API_PORT is already listening."
else
  open_terminal_window "Weekend Agent API" "$SERVER_DIR" "$API_COMMAND"
fi
if [[ "$FRONTEND_PORT_BUSY" -eq 1 ]]; then
  echo "Skipping frontend start because port $FRONTEND_PORT is already listening."
else
  open_terminal_window "Weekend Agent Frontend" "$FRONTEND_DIR" "$FRONTEND_COMMAND"
fi

print_section "Waiting for services"
wait_http_ready "$API_HEALTH_URL" "API"
wait_http_ready "$FRONTEND_URL" "Frontend"

print_section "Ready"
echo "API:      $API_URL"
echo "Frontend: $FRONTEND_URL"
echo "Terminal windows were opened only for services that were not already running."

if [[ "$NO_BROWSER" -eq 0 ]]; then
  open "$FRONTEND_URL"
fi
