#!/bin/sh
# Runs RegelHet and starts it again after it was killed. A restart policy of Podman cannot do this: its maximum counts
# every restart since the container was last started by hand, so memory kills over days use it up, and without a
# maximum a RegelHet that cannot start loops without end.
child=
trap 'kill "$child" 2>/dev/null; wait "$child"; exit 0' TERM INT
failures=0
while :; do
    started=$(date +%s)
    # It fills in the names of the instance and then becomes RegelHet, so this waits for RegelHet itself.
    sh /regelhet/start.sh &
    child=$!
    wait "$child"
    status=$?
    # 137 is killed, which is what happens when RegelHet needs more memory than it may take.
    if [ "$status" -eq 137 ] || [ $(($(date +%s) - started)) -ge 60 ]; then
        failures=0
    else
        failures=$((failures + 1))
        [ "$failures" -lt 5 ] || exit "$status"
        sleep $((1 << failures)) &
        child=$!
        wait "$child"
    fi
done
