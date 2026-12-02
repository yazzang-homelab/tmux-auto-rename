#!/usr/bin/env bash
set -euo pipefail

CURRENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$CURRENT_DIR/bin/tmux-auto-rename"

get_tmux_option() {
    local option="$1"
    local default_value="$2"
    local option_value
    option_value="$(tmux show-option -gqv "$option" 2>/dev/null || true)"
    if [ -z "$option_value" ]; then
        printf '%s' "$default_value"
    else
        printf '%s' "$option_value"
    fi
}

main() {
    # Configure automatic-rename format while keeping manual rename intact
    tmux set-window-option -g automatic-rename on
    tmux set-window-option -g automatic-rename-format \
        "#{?@auto_title,#{@auto_title},#{?pane_in_mode,[tmux],#{pane_current_command}}}"

    # Register idempotent indexed hooks ([90]) for instant title refresh
    local hook_cmd="run-shell -b \"'$BIN' --once\""
    tmux set-hook -g "after-new-window[90]" "$hook_cmd"
    tmux set-hook -g "pane-focus-in[90]" "$hook_cmd"
    tmux set-hook -g "after-select-window[90]" "$hook_cmd"
    tmux set-hook -g "client-session-changed[90]" "$hook_cmd"

    # Optionally attach debounced background refresh hook to status-right
    local status_refresh
    status_refresh="$(get_tmux_option "@auto_rename_status_refresh" "on")"
    if [ "$status_refresh" != "off" ] && [ "$status_refresh" != "0" ] && [ "$status_refresh" != "false" ]; then
        local cur_right
        cur_right="$(tmux show-option -gqv status-right 2>/dev/null || true)"
        if [[ "$cur_right" != *"tmux-auto-rename"* ]]; then
            tmux set-option -g status-right "${cur_right}#(\"$BIN\" --status-hook)"
        fi
    fi

    # Optional keybinding to re-enable automatic-rename after manual rename
    local reset_key
    reset_key="$(get_tmux_option "@auto_rename_reset_key" "R")"
    if [ "$reset_key" != "off" ] && [ "$reset_key" != "0" ] && [ -n "$reset_key" ]; then
        tmux bind-key "$reset_key" set-window-option automatic-rename on \; run-shell -b "'$BIN' --once"
    fi

    # Initial async sync on load
    tmux run-shell -b "'$BIN' --once"
}

main "$@"
