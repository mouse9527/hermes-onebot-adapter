#!/usr/bin/env bash
# Vendor the OneBot v11 stub (private repo mouse9527/onebot-stub) into tests/_vendor/onebot_stub/.
#
# Why vendored: CI's GITHUB_TOKEN can only read this repository, and the stub lives in another
# private repository. Copying a pinned commit keeps CI free of extra tokens / deploy keys.
#
# Usage: scripts/vendor-stub.sh [<git-ref>]   (default: the ref recorded in tests/_vendor/VENDORED.md)
# Needs SSH read access to the stub repo on the machine that runs it (not in CI).
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
vendor_dir="$repo_root/tests/_vendor"
stub_repo="${STUB_REPO:-git@github.com:mouse9527/onebot-stub.git}"
ref="${1:-$(sed -n 's/^- commit: `\([0-9a-f]*\)`.*/\1/p' "$vendor_dir/VENDORED.md" | head -1)}"
if [ -z "$ref" ]; then
  echo "no ref given and none recorded in VENDORED.md" >&2
  exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git clone --quiet "$stub_repo" "$work/stub"
git -C "$work/stub" checkout --quiet "$ref"
sha="$(git -C "$work/stub" rev-parse HEAD)"

rm -rf "$vendor_dir/onebot_stub"
cp -R "$work/stub/src/onebot_stub" "$vendor_dir/onebot_stub"
find "$vendor_dir/onebot_stub" -name '__pycache__' -prune -exec rm -rf {} +

sed -i.bak "s/^- commit: \`[0-9a-f]*\`/- commit: \`$sha\`/" "$vendor_dir/VENDORED.md"
rm -f "$vendor_dir/VENDORED.md.bak"
echo "vendored onebot-stub @ $sha"
