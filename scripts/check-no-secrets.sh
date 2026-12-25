#!/usr/bin/env bash
# Tiny, offline secret scan. Fails (exit 1) if the repository contains something that looks like
# a credential or a file that should never be committed. It is a safety net, not a guarantee.
# Usage: scripts/check-no-secrets.sh        (run from anywhere inside the repo)
set -u
cd "$(dirname "$0")/.." || exit 2

fail=0
self="scripts/check-no-secrets.sh"

# Files to scan: tracked + untracked-but-not-ignored (so a new .env is caught before `git add`).
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  files=$(git ls-files -co --exclude-standard | grep -v "^${self}$" | sort -u)
else
  files=$(find . -type f -not -path './.git/*' | sed 's|^\./||' | grep -v "^${self}$")
fi

# 1) Files that must never be in the repo.
bad_names=$(printf '%s\n' "$files" | grep -E '(^|/)(\.env(\..*)?|id_rsa.*|id_ed25519.*|.*\.(pem|key|p12|pfx|jks|keystore)|\.DS_Store|.*\.pyc|.*\.o|.*\.so)$' \
  | grep -v -E '(^|/)\.env\.example$' || true)
if [ -n "$bad_names" ]; then
  echo "FAIL: forbidden files present:"; echo "$bad_names" | sed 's/^/  /'; fail=1
fi
if printf '%s\n' "$files" | grep -q '(^|/)__pycache__/' ; then
  echo "FAIL: __pycache__ is tracked"; fail=1
fi

# 2) Content patterns (extended regex). Binary files are skipped.
patterns=(
  '-----BEGIN [A-Z ]*PRIVATE KEY-----'
  'AKIA[0-9A-Z]{16}'
  'gh[pousr]_[A-Za-z0-9]{30,}'
  'github_pat_[A-Za-z0-9_]{30,}'
  'xox[baprs]-[A-Za-z0-9-]{10,}'
  'sk-[A-Za-z0-9]{32,}'
  'AIza[0-9A-Za-z_-]{35}'
  # generic "name = 'long literal'" assignment; matched case-insensitively (see grep -i below)
  "i:(password|passwd|secret|api[_-]?key|auth[_-]?token|access[_-]?token)[\"']?[[:space:]]*[:=][[:space:]]*[\"'][^\"'[:space:]]{8,}[\"']"
)
for pat in "${patterns[@]}"; do
  flags="-I -n -E -H"
  if [ "${pat#i:}" != "$pat" ]; then flags="$flags -i"; pat="${pat#i:}"; fi
  hits=$(printf '%s\n' "$files" | while IFS= read -r f; do
           # shellcheck disable=SC2086
           [ -f "$f" ] && grep $flags -- "$pat" "$f" 2>/dev/null
         done | grep -v -i -E 'change-me|changeme|example|placeholder|your[-_ ]' || true)
  if [ -n "$hits" ]; then
    echo "FAIL: possible secret matching /$pat/:"; echo "$hits" | sed 's/^/  /'; fail=1
  fi
done

if [ "$fail" -eq 0 ]; then
  echo "check-no-secrets: OK ($(printf '%s\n' "$files" | wc -l | tr -d ' ') files scanned)"
fi
exit "$fail"
