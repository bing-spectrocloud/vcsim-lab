#!/usr/bin/env bash
# Build each environment's saved vcsim model, from its configuration:
#
#   tools/build-models.sh                       # every environment in environments/
#   tools/build-models.sh --env dev [--env ...] # just these
#
# For each environment: start a fresh vcsim with the env.yaml flags,
# build the lab from vms.yaml (scripts/build_lab.py), save it to
# model/<env> with tools/save-model.sh (which stamps env.yaml
# vcsim.version into it), then stop vcsim. The Dockerfile runs this at
# image build, and docker-entrypoint.sh starts each environment with
# -load model/<env> — so env.yaml / vms.yaml stay the only source of
# truth, the model is never committed, and a boot only loads the lab.
#
# Uses the vcsim on PATH, else bin/vcsim (tools/start-vcsim-binary.sh
# downloads it). Each environment's vcsim runs on its own env.yaml port,
# so stop a running lab first (tools/stop-vcsim-binary.sh).
set -euo pipefail
cd "$(dirname "$0")/.."

ENVS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --env)
      if [ -z "${2:-}" ]; then echo "usage: $0 [--env NAME]..." >&2; exit 2; fi
      ENVS+=("$2")
      shift 2
      ;;
    *)
      echo "usage: $0 [--env NAME]..." >&2
      exit 2
      ;;
  esac
done
if [ "${#ENVS[@]}" -eq 0 ]; then
  mapfile -t ENVS < <(python3 scripts/env_info.py --list)
fi
if [ "${#ENVS[@]}" -eq 0 ]; then
  echo "no environments found in environments/" >&2
  exit 1
fi

VCSIM="$(command -v vcsim || true)"
[ -n "$VCSIM" ] || VCSIM="$PWD/bin/vcsim"
if [ ! -x "$VCSIM" ]; then
  echo "vcsim not found on PATH or in bin/ (tools/start-vcsim-binary.sh downloads it)" >&2
  exit 1
fi

# Throwaway build credentials: a model does not keep them — vcsim -load
# takes the login from its own -username / -password, so the runtime
# VCSIM_USERNAME / VCSIM_PASSWORD apply as before. TLS stays on here
# (vcsim's default); the scheme only matters to this build.
export VC_HOST=127.0.0.1 VC_SCHEME=https VC_INSECURE=1 VC_USER=build VC_PASSWORD=build
# Each environment's own port (an explicit VC_PORT would point every
# build at one port — see vcsim_lab.config.vcenter_config_for_env).
unset VC_PORT

PID=""
WORK_DIR=""
stop_vcsim() {
  if [ -n "$PID" ]; then
    kill "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true
    PID=""
  fi
  if [ -n "$WORK_DIR" ]; then
    rm -rf "$WORK_DIR"
    WORK_DIR=""
  fi
}
trap stop_vcsim EXIT

for ENV in "${ENVS[@]}"; do
  if ! ENV_INFO="$(python3 scripts/env_info.py --env "$ENV")"; then
    echo "cannot load environment '$ENV'" >&2
    exit 2
  fi
  eval "$ENV_INFO"

  # A scratch working directory, as the start scripts use: vcsim
  # creates datastore backing directories in it.
  WORK_DIR="$(mktemp -d /tmp/vcsim-model-XXXXXX)"
  (
    cd "$WORK_DIR" || exit 1
    # shellcheck disable=SC2086 — $ENV_VCSIM_FLAGS is a space-separated
    # flag list from env.yaml (validated by vcsim_lab.config).
    exec "$VCSIM" \
      -l "127.0.0.1:${ENV_PORT}" \
      $ENV_VCSIM_FLAGS \
      -vm 0 \
      -username "$VC_USER" \
      -password "$VC_PASSWORD"
  ) > "$WORK_DIR/vcsim.log" 2>&1 &
  PID=$!
  echo "[$ENV] vcsim starting on 127.0.0.1:${ENV_PORT} ..."

  READY=0
  for _ in $(seq 1 60); do
    if ! kill -0 "$PID" 2>/dev/null; then
      echo "[$ENV] vcsim exited before becoming ready:" >&2
      cat "$WORK_DIR/vcsim.log" >&2
      exit 1
    fi
    if curl -sk -o /dev/null "https://127.0.0.1:${ENV_PORT}/"; then
      READY=1
      break
    fi
    sleep 1
  done
  if [ "$READY" -ne 1 ]; then
    echo "[$ENV] timed out waiting for vcsim on port ${ENV_PORT}" >&2
    exit 1
  fi

  echo "[$ENV] building the lab ..."
  python3 scripts/build_lab.py --env "$ENV"
  echo "[$ENV] saving the model ..."
  bash tools/save-model.sh --env "$ENV"
  stop_vcsim
done
echo "models built: ${ENVS[*]}"
