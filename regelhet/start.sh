#!/bin/sh
# Runs RegelHet with the names of this instance (GDR 0034). RegelHet reads those only from files, and this folder is
# the same for every instance and mounted read-only. So the few files that hold a name are written to /tmp first.
set -eu
: "${GRIP_INSTANCE_ID:?}" "${GRIP_INSTANCE_NAME:?}" "${GRIP_GRANTER_ID:?}" "${GRIP_GRANTER_NAME:?}"

refuse() {
    echo "GRIP_INSTANCE_ID and GRIP_GRANTER_ID $1" >&2
    exit 1
}

# They end up in paths and in YAML. Grip refuses the same identifiers.
LC_ALL=C
for identifier in "$GRIP_INSTANCE_ID" "$GRIP_GRANTER_ID"; do
    case "$identifier" in
    [!a-z]* | *[!a-z0-9_]*) refuse "hold only lower case letters, digits and underscores, and start with a letter." ;;
    reductions) refuse "cannot be reductions, a folder that RegelHet uses itself." ;;
    esac
    [ "${#identifier}" -le 63 ] || refuse "have at most 63 characters."
done
[ "$GRIP_INSTANCE_ID" != "$GRIP_GRANTER_ID" ] || refuse "must differ."

# A text as YAML, whatever is in it.
quoted() { printf "'%s'" "$(printf %s "$1" | sed "s/'/''/g")"; }

# The cell with this role, its identifier and its name.
cell() {
    { printf 'name: %s\n' "$(quoted "$3")"; cat "/regelhet/cells/$1/cel.yaml"; } >"/tmp/$1.yaml"
    printf '  %s: %s\n' "cells/$2/cel.yaml" "tmp/$1.yaml" "cells/$2/reductions" "regelhet/cells/$1/reductions"
}

{
    cat /regelhet/bron.yaml
    cell budgetontvanger "$GRIP_INSTANCE_ID" "$GRIP_INSTANCE_NAME"
    cell budgetverstrekker "$GRIP_GRANTER_ID" "$GRIP_GRANTER_NAME"
    printf '  %s: %s\n' regulation/nl/uitvoeringsbeleid/instantie/2026-01-01.yaml tmp/instantie.yaml
    printf '  %s: %s\n' casussen/begroting.yaml tmp/begroting.yaml
} >/tmp/bron.yaml
sed "s/@GRIP_INSTANCE_ID@/$GRIP_INSTANCE_ID/" /regelhet/instantie.yaml >/tmp/instantie.yaml
{
    cat /regelhet/casussen/begroting.yaml
    printf 'cel: %s\n' "$GRIP_INSTANCE_ID"
    printf 'cel_naam: %s\n' "$(quoted "$GRIP_INSTANCE_NAME")"
    printf 'andere_cellen:\n  - cel: %s\n    cel_naam: %s\n' "$GRIP_GRANTER_ID" "$(quoted "$GRIP_GRANTER_NAME")"
} >/tmp/begroting.yaml

if [ "${1:-}" = check ]; then
    exec regelrecht-regelhet check /tmp/bron.yaml
fi
export REGELHET_MANIFEST=/tmp/bron.yaml
exec regelrecht-regelhet
