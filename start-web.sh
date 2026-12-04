#!/bin/bash
set -e

openbox &
x11vnc -display "$DISPLAY" -listen 127.0.0.1 -rfbport 5900 -forever -shared -nopw -noxdamage -xkb &
websockify --web /usr/share/novnc 6080 127.0.0.1:5900 &
python3 /app/main.py &
wait -n
