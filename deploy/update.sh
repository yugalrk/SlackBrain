#!/usr/bin/env bash
# Pull the latest code from GitHub, update dependencies and restart the bot.
# Usage: sudo bash /opt/slackbrain/deploy/update.sh
set -euo pipefail

APP_DIR=/opt/slackbrain
APP_USER=slackbrain

if [ "$(id -u)" -ne 0 ]; then
    echo "Run with sudo: sudo bash $APP_DIR/deploy/update.sh"
    exit 1
fi

runuser -u "$APP_USER" -- git -C "$APP_DIR" pull --ff-only
runuser -u "$APP_USER" -- bash -c "cd '$APP_DIR' && uv sync --locked --no-dev"

install -m 644 "$APP_DIR"/deploy/slackbrain.service \
               "$APP_DIR"/deploy/slackbrain-backup.service \
               "$APP_DIR"/deploy/slackbrain-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl restart slackbrain
systemctl --no-pager --lines=5 status slackbrain
