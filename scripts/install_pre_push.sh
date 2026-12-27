#!/bin/sh
# Installs a pre-push hook that checks every pushed ref. pre-commit only checks one.
# The hook keeps a copy of the check, so it also works on branches that lack it.
set -eu
hooks=$(git rev-parse --git-path hooks)
if [ -e "$hooks/pre-push" ] && ! grep -q grip_check_data_files "$hooks/pre-push"; then
  echo "There is already a pre-push hook in $hooks. Remove or merge it, then run this again." >&2
  exit 1
fi
cp scripts/check_data_files.py "$hooks/grip_check_data_files.py"
cat > "$hooks/pre-push" <<'HOOK'
#!/bin/sh
check=scripts/check_data_files.py
[ -f "$check" ] || check="$(git rev-parse --git-path hooks)/grip_check_data_files.py"
# uv, because the Python of the system can be too old.
exec uv run --no-project --python ">=3.12" python "$check" --pre-push "$1"
HOOK
chmod +x "$hooks/pre-push"
