#!/usr/bin/env bash
# One-time setup of SlackBrain on a Debian or Ubuntu VM. Safe to run again.
# Usage: curl -fsSL https://raw.githubusercontent.com/yugalrk/SlackBrain/main/deploy/setup.sh | sudo bash
set -euo pipefail

# everything is inside main() so bash reads the whole script before running it (safe with curl | bash)
main() {
REPO="${REPO:-https://github.com/yugalrk/SlackBrain.git}"
APP_DIR=/opt/slackbrain
APP_USER=slackbrain

if [ "$(id -u)" -ne 0 ]; then
    echo "Run with sudo."
    exit 1
fi

echo "==> Installing system packages"
apt-get update -qq
apt-get install -y -qq git sqlite3 curl ca-certificates >/dev/null

echo "==> Installing uv"
if ! command -v uv >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi

echo "==> Creating the '$APP_USER' system user"
if ! id -u "$APP_USER" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "/var/lib/$APP_USER" --shell /usr/sbin/nologin "$APP_USER"
fi

echo "==> Getting the code"
if [ -d "$APP_DIR/.git" ]; then
    runuser -u "$APP_USER" -- git -C "$APP_DIR" pull --ff-only
else
    git clone --quiet "$REPO" "$APP_DIR"
    chown -R "$APP_USER:$APP_USER" "$APP_DIR"
fi
install -d -o "$APP_USER" -g "$APP_USER" -m 750 "$APP_DIR/data" "$APP_DIR/backups"

echo "==> Installing Python and dependencies (uv downloads Python 3.14 if needed)"
runuser -u "$APP_USER" -- bash -c "cd '$APP_DIR' && uv sync --locked --no-dev"

if [ ! -f "$APP_DIR/.env" ]; then
    echo "==> Creating an empty .env (readable only by $APP_USER)"
    install -m 600 -o "$APP_USER" -g "$APP_USER" /dev/null "$APP_DIR/.env"
    printf 'SLACK_BOT_TOKEN=\nSLACK_APP_TOKEN=\nSLACK_CHANNEL_ID=\nANTHROPIC_API_KEY=\n' > "$APP_DIR/.env"
fi

echo "==> Installing the service and the daily backup"
install -m 644 "$APP_DIR"/deploy/slackbrain.service \
               "$APP_DIR"/deploy/slackbrain-backup.service \
               "$APP_DIR"/deploy/slackbrain-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now slackbrain-backup.timer >/dev/null

if systemctl is-active --quiet slackbrain; then
    systemctl restart slackbrain
    echo "==> Done. The bot was restarted with the latest code."
else
    cat <<EOF

==> Done. Two steps left:
  1. Add your tokens:   sudo nano $APP_DIR/.env
  2. Start the bot:     sudo systemctl enable --now slackbrain
Then watch the log:     sudo journalctl -u slackbrain -f
EOF
fi
}

main "$@"
