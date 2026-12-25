#!/bin/sh
# Docker Desktop's WSL service manager owns the limits. Only this subtree is
# writable by the worker. Docker creates its own control leaf below the parent.
set -eu
root=/sys/fs/cgroup/linearopt-ami1
test "$(id -u)" = 0
test -f /sys/fs/cgroup/cgroup.controllers
if test -d "$root"; then
    test "$(stat -c %u "$root")" = 19027
    test "$(cat "$root/memory.max")" = 9663676416
    test "$(cat "$root/memory.swap.max")" = 0
    test "$(cat "$root/cpu.max")" = "400000 100000"
    test "$(cat "$root/pids.max")" = 512
else
    mkdir "$root"
    echo 9663676416 > "$root/memory.max"
    echo 0 > "$root/memory.swap.max"
    echo "400000 100000" > "$root/cpu.max"
    echo 512 > "$root/pids.max"
    echo "+memory +cpu +pids" > "$root/cgroup.subtree_control"
    chown 19027:19027 "$root" "$root/cgroup.procs" "$root/cgroup.threads"
fi
for controller in cpu memory pids; do
    grep -qw "$controller" "$root/cgroup.subtree_control"
done
