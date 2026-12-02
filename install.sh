#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/yazzang-homelab/tmux-auto-rename.git"
INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/tmux-auto-rename"
BIN_DIR="$HOME/.local/bin"
TMUX_CONF="$HOME/.tmux.conf"
CONFIGURE=0

for arg in "$@"; do
    case "$arg" in
        --configure)
            CONFIGURE=1
            ;;
        -h|--help)
            cat <<'EOF'
Usage: install.sh [--configure]

Installs tmux-auto-rename to ~/.local/share/tmux-auto-rename and links
~/.local/bin/tmux-auto-rename.

Options:
  --configure   Append the run-shell loader line to ~/.tmux.conf if missing.
EOF
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$(dirname "$INSTALL_DIR")" "$BIN_DIR"

if [ -f "$SCRIPT_DIR/auto-rename.tmux" ] && [ -d "$SCRIPT_DIR/src/tmux_auto_rename" ]; then
    if [ "$SCRIPT_DIR" != "$INSTALL_DIR" ]; then
        rm -rf "$INSTALL_DIR"
        mkdir -p "$INSTALL_DIR"
        cp -R "$SCRIPT_DIR/." "$INSTALL_DIR/"
    fi
else
    if ! command -v git >/dev/null 2>&1; then
        echo "Error: git is required to install from remote." >&2
        exit 1
    fi
    if [ -d "$INSTALL_DIR/.git" ]; then
        git -C "$INSTALL_DIR" pull --ff-only
    else
        rm -rf "$INSTALL_DIR"
        git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
    fi
fi

chmod +x "$INSTALL_DIR/auto-rename.tmux" "$INSTALL_DIR/bin/tmux-auto-rename"
ln -sf "$INSTALL_DIR/bin/tmux-auto-rename" "$BIN_DIR/tmux-auto-rename"

echo "Installed tmux-auto-rename to: $INSTALL_DIR"
echo "Linked CLI binary: $BIN_DIR/tmux-auto-rename"

PLUGIN_LINE="run-shell \"$INSTALL_DIR/auto-rename.tmux\""
if [ "$CONFIGURE" -eq 1 ]; then
    touch "$TMUX_CONF"
    if ! grep -Fq "auto-rename.tmux" "$TMUX_CONF"; then
        {
            printf '\n# tmux-auto-rename\n'
            printf '%s\n' "$PLUGIN_LINE"
        } >> "$TMUX_CONF"
        echo "Added loader line to $TMUX_CONF"
    else
        echo "$TMUX_CONF already references auto-rename.tmux"
    fi
else
    echo ""
    echo "Add this line to ~/.tmux.conf (or run again with --configure):"
    echo "  $PLUGIN_LINE"
fi

echo ""
echo "Verify installation:"
echo "  tmux-auto-rename --doctor"
