#!/usr/bin/env bash
# Copy the SQLite database to backups/ (safe while the bot is running) and keep the last 7.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/slackbrain}"
DB="$APP_DIR/data/data-hub.db"
DEST="$APP_DIR/backups"
KEEP=7

if [ ! -f "$DB" ]; then
    echo "No database yet, nothing to back up."
    exit 0
fi

mkdir -p "$DEST"
OUT="$DEST/data-hub-$(date +%F).db"
sqlite3 "$DB" ".backup '$OUT'"
echo "Backed up to $OUT"

# delete all but the newest $KEEP backups
ls -1t "$DEST"/data-hub-*.db | tail -n +"$((KEEP + 1))" | xargs -r rm --
