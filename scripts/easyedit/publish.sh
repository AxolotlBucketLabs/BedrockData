#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 || "${GITHUB_REF:-}" != refs/heads/main || "${GITHUB_REPOSITORY:-}" != AxolotlBucketLabs/BedrockData ]]; then
  echo "Publishing requires the trusted BedrockData main workflow and a candidate and approval path." >&2
  exit 2
fi

candidate=$1
approval=$2
branch=easyedit
checkout=$(mktemp -d "$RUNNER_TEMP/easyedit-branch.XXXXXX")
output="$RUNNER_TEMP/easyedit-export"
git -C "$checkout" init --initial-branch="$branch"
git -C "$checkout" remote add origin "https://github.com/$GITHUB_REPOSITORY.git"
gh auth setup-git --hostname github.com
previous=()
if git -C "$checkout" ls-remote --exit-code --heads origin "$branch" >/dev/null; then
  git -C "$checkout" fetch --depth 1 origin "refs/heads/$branch"
  git -C "$checkout" checkout -B "$branch" FETCH_HEAD
  previous=(--previous-index "$checkout/dataRepo.json")
else
  status=$?
  if [[ "$status" -ne 2 ]]; then exit "$status"; fi
fi

history=()
if [[ -f sources/easyedit/history/reviews.json ]]; then
  history=(--history-reviews sources/easyedit/history/reviews.json)
fi
python scripts/easyedit/promote.py --source "$candidate" --approval "$approval" --output "$output" \
  --public-base-url "https://raw.githubusercontent.com/$GITHUB_REPOSITORY/$branch" "${previous[@]}" "${history[@]}"

if [[ -d "$checkout/versions" ]]; then
  for candidate in "$output"/versions/*/*; do
    relative=${candidate#"$output/"}
    if [[ -e "$checkout/$relative" ]]; then diff -r "$candidate" "$checkout/$relative"; fi
  done
fi
git -C "$checkout" config user.name 'github-actions[bot]'
git -C "$checkout" config user.email '41898282+github-actions[bot]@users.noreply.github.com'
cp -R "$output/versions" "$checkout/"
printf '* -text\n' > "$checkout/.gitattributes"
git -C "$checkout" add -- versions .gitattributes
if ! git -C "$checkout" diff --cached --quiet; then
  git -C "$checkout" commit -m 'Stage immutable EasyEdit data'
  git -C "$checkout" push origin "HEAD:refs/heads/$branch"
fi
python scripts/easyedit/verify_published.py --index "$output/dataRepo.json"
cp -R "$output/." "$checkout/"
git -C "$checkout" add --all
if ! git -C "$checkout" diff --cached --quiet; then
  git -C "$checkout" commit -m 'Publish reviewed EasyEdit index'
  git -C "$checkout" push origin "HEAD:refs/heads/$branch"
fi

# Keep old URLs usable while the legacy branch is present. Never force a divergent mirror.
legacy=easyedit-v3.1
if git -C "$checkout" ls-remote --exit-code --heads origin "$legacy" >/dev/null; then
  git -C "$checkout" push origin "HEAD:refs/heads/$legacy"
else
  status=$?
  if [[ "$status" -ne 2 ]]; then exit "$status"; fi
fi
