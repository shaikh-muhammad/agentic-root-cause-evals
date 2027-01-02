# Load in every new terminal, from the project folder:
#   source scripts/env.sh
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
outside="$HOME/.cache/agentic-root-cause-evals"

export TMPDIR="$root/.cache/tmp"
export PIP_CACHE_DIR="$root/.cache/pip"
export npm_config_cache="$root/.cache/npm"
export PYTEST_ADDOPTS="--basetemp=$outside/pytest"
# Claude Code must stay at the version in agent/setup.json.
export DISABLE_AUTOUPDATER=1

mkdir -p "$TMPDIR" "$PIP_CACHE_DIR" "$npm_config_cache" "$outside"
unset root outside
echo "Project environment loaded"
