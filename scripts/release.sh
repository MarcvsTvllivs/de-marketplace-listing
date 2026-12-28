#!/bin/bash
# Release the de-marketplace-listing plugin: bump version, validate, deploy
# to all three live locations, byte-verify, and build the .plugin archive.
#
# Usage: scripts/release.sh <version>        e.g. scripts/release.sh 2.5.9
#        scripts/release.sh --check          run the gate only and say whether the
#                                            account copy is older than the newest archive
#
# Does NOT commit/push (commit messages are bespoke) and does NOT restart
# the Claude app (user does that manually). Safe to re-run after a failure.
set -euo pipefail

VERSION="${1:?usage: release.sh <version> | --check}"
[[ "$VERSION" == "--check" || "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "ERROR: version must be X.Y.Z, got '$VERSION'"; exit 1; }

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/plugin-source"

gate() {
  python3 -c "import json; json.load(open('$ROOT/evals/evals.json'))" \
    || { echo "ERROR: evals.json is not valid JSON"; exit 1; }
  python3 "$SRC/scripts/validate_action_file.py" "$ROOT/evals/fixtures/sample-action-file.md" \
    "$ROOT/evals/fixtures/test-config.md" \
    || { echo "ERROR: golden fixture failed validation"; exit 1; }
  python3 "$ROOT/evals/test_validate_action_file.py" || { echo "ERROR: validator self-check failed"; exit 1; }
  echo "==> Validator gate passed"
  # The skill text has a budget. It grew by a rule per run report until runs got
  # worse, not better: trim before adding, or raise the number here on purpose.
  local budget=3050 total
  total=$(cat "$SRC"/skills/*/SKILL.md "$SRC/templates/lister-rules.md" | wc -l | tr -d ' ')
  [[ "$total" -le "$budget" ]] || { echo "ERROR: skill text is $total lines, budget is $budget"; exit 1; }
  # No dated incident narration: a rule states what to do, not when it went wrong.
  if grep -n -E '20[0-9]{2}-[0-9]{2}-[0-9]{2}' "$SRC"/skills/*/SKILL.md "$SRC/templates/lister-rules.md"; then
    echo "ERROR: a date in the skill text (lines above): keep the rule, drop the incident"; exit 1
  fi
  echo "==> Skill text: $total of $budget lines, no dates"
}
ARCHIVE="$ROOT/de-marketplace-listing-$VERSION.plugin"
CACHE="$HOME/.claude/plugins/cache/local-desktop-app-uploads/de-marketplace-listing/$VERSION"

# --- locate the session-dependent deploy targets ------------------------------
find_target() { # newest match wins; the session dir changes over time
  local pattern="$1" label="$2"
  local matches=()
  while IFS= read -r -d '' d; do matches+=("$d"); done \
    < <(find "$HOME/Library/Application Support/Claude/local-agent-mode-sessions" \
        -maxdepth 6 -type d -path "$pattern" -print0 2>/dev/null)
  [[ ${#matches[@]} -gt 0 ]] || { echo "ERROR: no $label dir found" >&2; exit 1; }
  if [[ ${#matches[@]} -gt 1 ]]; then
    echo "WARNING: ${#matches[@]} $label dirs found, using newest" >&2
    ls -td "${matches[@]}" | head -1
  else
    echo "${matches[0]}"
  fi
}
RPM="$(find_target "*/rpm/plugin_01WmsnTfPwfzreKj4Ezh2Kmx" "rpm")"
COWORK="$(find_target "*/cowork_plugins/marketplaces/local-desktop-app-uploads/de-marketplace-listing" "cowork source")"

# --- --check: gate only, then compare the account copy with the newest archive --
# The app's rpm/manifest.json records when the account ("My Uploads") copy was
# last replaced, as of the app's last sync. Older than the archive = not uploaded.
if [[ "$VERSION" == "--check" ]]; then
  gate
  python3 - "$SRC" "$ROOT" "$(dirname "$RPM")/manifest.json" <<'PY'
import datetime, glob, json, os, sys
src, root, manifest = sys.argv[1:]
print("==> Source version:", json.load(open(f"{src}/.claude-plugin/plugin.json"))["version"])
archives = sorted(glob.glob(f"{root}/de-marketplace-listing-*.plugin"), key=os.path.getmtime)
if not archives:
    sys.exit("==> No archive in the repo root yet: run release.sh <version>")
built = datetime.datetime.fromtimestamp(os.path.getmtime(archives[-1]), datetime.timezone.utc)
print(f"==> Newest archive: {os.path.basename(archives[-1])}, built {built:%Y-%m-%d %H:%M} UTC")
entry = next((p for p in json.load(open(manifest))["plugins"] if p.get("name") == "de-marketplace-listing"), None)
if entry is None:
    sys.exit("==> The app's manifest has no account copy of the plugin")
uploaded = datetime.datetime.fromisoformat(entry["updatedAt"].replace("Z", "+00:00"))
print(f"==> Account copy last replaced: {uploaded:%Y-%m-%d %H:%M} UTC (as of the app's last sync)")
if uploaded < built:
    sys.exit("==> NOT UPLOADED: the account copy is older than the archive. Desktop sessions on this Mac load the local copies; every other device still gets the previous upload")
print("==> The account copy is newer than the archive")
PY
  exit 0
fi

echo "==> Releasing $VERSION"
echo "    rpm:    $RPM"
echo "    cowork: $COWORK"
echo "    cache:  $CACHE"

# --- 1. version bump (idempotent) ---------------------------------------------
# The PLUGIN_VERSION_LINE in every SKILL.md is the ONLY version a running skill
# can see — a skill loaded via the Skill tool cannot read plugin.json. If this
# stamp is ever missed, runs fall back to guessing (v2.6.4 shipped with the
# version only as an "e.g." example and four runs invented "2.2.1").
sed -i '' "s/\"version\": \"[0-9.]*\"/\"version\": \"$VERSION\"/" "$SRC/.claude-plugin/plugin.json"
sed -i '' "s/^PLUGIN_VERSION: .*/PLUGIN_VERSION: $VERSION/" "$ROOT/evals/fixtures/sample-action-file.md"
BUMPED=("$SRC/.claude-plugin/plugin.json" "$ROOT/evals/fixtures/sample-action-file.md")
for s in "$SRC"/skills/*/SKILL.md; do
  grep -q "PLUGIN_VERSION_LINE" "$s" || { echo "ERROR: no PLUGIN_VERSION_LINE marker in $s"; exit 1; }
  sed -i '' "s/\*\*Plugin version: [0-9.]*\.\*\*/**Plugin version: $VERSION.**/" "$s"
  BUMPED+=("$s")
done
for f in "${BUMPED[@]}"; do
  grep -q "$VERSION" "$f" || { echo "ERROR: version bump failed in $f"; exit 1; }
done
echo "==> Version bumped in ${#BUMPED[@]} files"

# --- 2. validation gate --------------------------------------------------------
gate

# --- 3. deploy (rpm keeps its leftover .git/.gitignore untouched) --------------
mkdir -p "$CACHE"
for target in "$RPM" "$COWORK" "$CACHE"; do
  rsync -a --delete --exclude=.git --exclude=.gitignore --exclude=.orphaned_at \
    "$SRC/" "$target/"
  diff -r --exclude=.git --exclude=.gitignore --exclude=.orphaned_at "$SRC" "$target" \
    || { echo "ERROR: $target not byte-identical after deploy"; exit 1; }
done
echo "==> Deployed + byte-verified: rpm, cowork source, cache"

# --- 3b. point the Claude Code install record at the new cache dir -------------
# (lesson 8: part of the convention; was missed 2.5.6…2.6.5 — CLI sessions sat on 2.5.5)
python3 - "$VERSION" "$CACHE" <<'PY'
import json, sys, datetime
ver, path = sys.argv[1], sys.argv[2]
p = "/Users/janniswerner/.claude/plugins/installed_plugins.json"
d = json.load(open(p))
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
for e in d["plugins"].get("de-marketplace-listing@local-desktop-app-uploads", []):
    e["installPath"] = path; e["version"] = ver; e["lastUpdated"] = now
json.dump(d, open(p, "w"), indent=2)
PY
echo "==> installed_plugins.json → $VERSION"

# --- 4. archive (store; the eval suite lives at repo level and is not shipped) -
rm -f "$ARCHIVE"
(cd "$SRC" && zip -0 -r -X -q "$ARCHIVE" . \
  -x ".git/*" -x ".gitignore")

# verify: archive regular files == source files minus exclusions
expected="$(cd "$SRC" && find . -type f ! -path "./.git/*" ! -name .gitignore \
  | sed 's|^\./||' | sort)"
actual="$(zipinfo -1 "$ARCHIVE" | grep -v '/$' | sort)"
diff <(echo "$expected") <(echo "$actual") \
  || { echo "ERROR: archive file list does not match source"; exit 1; }
echo "==> Archive: $ARCHIVE ($(echo "$actual" | wc -l | tr -d ' ') files, $(du -h "$ARCHIVE" | cut -f1 | tr -d ' '))"

echo "==> DONE, LOCALLY. Remaining: git commit + push, then UPLOAD $ARCHIVE to the account's"
echo "    plugin \"My Uploads\" (Settings -> Plugins -> Add -> Upload plugin -> Replace). No CLI exists for it."
echo "    Desktop-app sessions on this Mac already load what this script deployed: rpm/ is the app's"
echo "    local copy of the account plugin, and the app re-downloads it only when the account copy"
echo "    changes. The upload is the durable copy and the only one other devices get."
echo "    scripts/release.sh --check tells whether the account copy is older than the archive."
