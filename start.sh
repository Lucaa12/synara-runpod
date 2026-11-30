#!/bin/bash
# Pod entrypoint: start Synara Studio (:8080), then hand over to the RunPod base image's own start script
# (ssh, jupyter, proxy). ComfyUI (:8188) is started by Studio after the install, and again on every pod restart.
export STUDIO_WORKSPACE="${STUDIO_WORKSPACE:-/workspace}"
mkdir -p "$STUDIO_WORKSPACE/studio"
cd /opt/synara-studio || exit 1

# Keep Studio alive if it ever crashes.
(
  while true; do
    python3 -u -m studio.server >> "$STUDIO_WORKSPACE/studio/studio.log" 2>&1
    echo "[start.sh] studio exited ($?), restarting in 3s" >> "$STUDIO_WORKSPACE/studio/studio.log"
    sleep 3
  done
) &

if [ -x /start.sh ]; then
  exec /start.sh
else
  exec sleep infinity
fi
