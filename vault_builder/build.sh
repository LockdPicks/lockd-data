#!/usr/bin/env bash
# Rebuild the Lockd Data Vault from the files in data/.
# Usage: bash vault_builder/build.sh [DATA_DIR] [OUTPUT_DIR]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="${1:-data}"
DEST="${2:-vault_build}"
WORK="$DEST/work"
VAULT="$DEST/Data Vault"
rm -rf "$DEST"; mkdir -p "$WORK"

python3 "$HERE/games_model.py" "$DATA" "$WORK"
if python3 -c "import json,sys; sys.exit(0 if json.load(open('$WORK/meta.json'))['next_week'] is None else 1)"; then
  echo "No upcoming games right now. Keeping last week's vault."
  touch "$DEST/SKIP"
  exit 0
fi
python3 "$HERE/players.py" "$DATA" "$WORK"
python3 "$HERE/build_vault.py" "$DATA" "$WORK" "$VAULT"
python3 "$HERE/finish.py" "$WORK" "$VAULT" "Lockd Notes"
(cd "$DEST" && zip -qr data-vault.zip "Data Vault")
python3 -c "import json; m=json.load(open('$WORK/meta.json')); open('$DEST/version.txt','w').write(f\"season {m['season']} week {m['next_week']}, data $(cat "$DATA/last_updated.txt")\n\")"
cat "$DEST/version.txt"
