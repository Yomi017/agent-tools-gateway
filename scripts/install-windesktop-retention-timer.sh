#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SYSTEMD_USER_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
SERVICE_FILE="$SYSTEMD_USER_DIR/toolhub-windesktop-retention.service"
TIMER_FILE="$SYSTEMD_USER_DIR/toolhub-windesktop-retention.timer"

mkdir -p "$SYSTEMD_USER_DIR"

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Clean retained ToolHub WinDesktop screenshots

[Service]
Type=oneshot
WorkingDirectory=$ROOT
Environment=PYTHONPATH=$ROOT/src
ExecStart=$ROOT/scripts/cleanup-windesktop-screenshots.sh --apply
EOF

cat > "$TIMER_FILE" <<'EOF'
[Unit]
Description=Daily ToolHub WinDesktop screenshot retention

[Timer]
OnCalendar=*-*-* 03:20:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now toolhub-windesktop-retention.timer

echo "Installed and started toolhub-windesktop-retention.timer"
systemctl --user list-timers --all toolhub-windesktop-retention.timer
