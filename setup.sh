#!/usr/bin/env bash
# Install the local workbench without changing system packages.
set -euo pipefail
cd "$(dirname "$0")"
if [[ ${TRUSTED_LOCAL:-} == 1 ]]; then
  echo "Unset TRUSTED_LOCAL before setup. The workbench requires a protected runner." >&2
  exit 1
fi
if [[ $(uname -sm) != 'Linux x86_64' ]]; then
  echo "Use a Linux x86-64 environment. See DEVELOPMENT.md." >&2
  exit 1
fi
python_bin=${PYTHON:-python3}
"$python_bin" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3,12) else "Use Python 3.12 or set PYTHON to its path.")'
node -e 'if (process.versions.node.split(".")[0] !== "24") throw Error("Use Node.js 24")'
"$python_bin" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
npm ci --no-fund

# A guard compiled on another machine may not work on the current kernel.
if command -v gcc >/dev/null && gcc guard.c -l:libseccomp.so.2 -o guard; then
  echo "Built the native guard."
else
  echo "Guard build unavailable. Checking for Docker." >&2
fi
runner() {
  .venv/bin/python -c 'import native_worker; print(native_worker.mode)'
}
if [[ $(runner) != landlock ]]; then
  if ! docker info >/dev/null; then
    echo "Install Docker or use a Landlock ABI 3+ host with the tools in TOOLS.md." >&2
    exit 1
  fi
  docker build -t silicon-native:1 - < scripts/Dockerfile.native
fi
mode=$(runner)
if [[ $mode != docker && $mode != landlock ]]; then
  echo "Protected execution unavailable. Check DEVELOPMENT.md." >&2
  exit 1
fi
echo "Ready with $mode. In separate terminals, run"
echo "  .venv/bin/python -m uvicorn api:app --host 127.0.0.1 --port 8010 --no-proxy-headers"
echo "  npm run dev"
