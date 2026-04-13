#!/bin/sh
set -e

# Add all users to pulse-access group so they can use PulseAudio
usermod -aG pulse-access root 2>/dev/null || true
usermod -aG pulse-access ubuntu 2>/dev/null || true

# Start dbus (needed by PulseAudio)
mkdir -p /run/dbus
dbus-daemon --system --fork 2>/dev/null || true

# Start PulseAudio daemon in system mode
pulseaudio --system --disallow-exit --no-cpu-limit --disable-shm &
sleep 1

# Start CDP proxy
python3 /usr/local/bin/cdp_proxy.py --listen-port 9222 --target-port 9223 &

# Find and launch Chrome with audio enabled
chrome=$(find /ms-playwright -name chrome -type f | head -1)
export PULSE_SERVER=unix:/run/pulse/native
exec "$chrome" \
    --no-sandbox \
    --disable-dev-shm-usage \
    --disable-gpu \
    --remote-debugging-port=9223 \
    --headless=new \
    --use-fake-ui-for-media-stream \
    --autoplay-policy=no-user-gesture-required
