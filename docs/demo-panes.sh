#!/usr/bin/env bash
# Two panes for the README recording: the client on the left, the server's own
# log on the right. Uses its own tmux socket, so it never touches your sessions.
cd "$(dirname "$0")/.."
T="tmux -L fhe-demo -f /dev/null"
$T kill-server 2>/dev/null
$T new-session -d -s fhe -x "$(tput cols)" -y "$(tput lines)" "env PS1='$ ' bash --norc"
$T set -g status off
$T set -g pane-border-status top
$T set -g pane-border-format ' #{pane_title} '
$T set -g pane-active-border-style fg=colour244
$T select-pane -t fhe:0.0 -T 'client · holds the secret key'
$T split-window -h -l 60% -t fhe:0 "pixi run -q server -- --log-level warning"
$T select-pane -t fhe:0.1 -T 'server · all it ever sees'
$T select-pane -t fhe:0.0
exec $T attach -t fhe
