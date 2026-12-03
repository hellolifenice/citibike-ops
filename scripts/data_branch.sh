#!/usr/bin/env bash
# The collected data lives on a separate `data` branch, kept as ONE commit that is
# replaced on every update. The main branch stays code-only and the repo never
# grows with hourly snapshots.
#   scripts/data_branch.sh pull [folders...]   # copy the data branch (or just some folders) into ./data
#   scripts/data_branch.sh push                # replace the data branch with ./data
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  pull)
    mkdir -p data
    if git ls-remote --exit-code --heads origin data >/dev/null; then
      git fetch --quiet --depth 1 origin data
      shift
      git archive FETCH_HEAD -- "$@" | tar -x -C data
      echo "data branch restored: $(find data -name '*.parquet' | wc -l) parquet files"
    else
      echo "no data branch yet - starting empty"
    fi
    ;;
  push)
    export GIT_INDEX_FILE="$(mktemp -u)"
    export GIT_AUTHOR_NAME="citibike-ops bot" GIT_AUTHOR_EMAIL="actions@users.noreply.github.com"
    export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
    git --work-tree=data add -A .
    tree="$(git write-tree)"
    commit="$(git commit-tree "$tree" -m "data as of $(date -u +%Y-%m-%dT%H:%MZ)")"
    git push --quiet --force origin "$commit:refs/heads/data"
    rm -f "$GIT_INDEX_FILE"
    echo "data branch updated ($(find data -name '*.parquet' | wc -l) parquet files)"
    ;;
  *) echo "usage: $0 pull|push" >&2; exit 2 ;;
esac
