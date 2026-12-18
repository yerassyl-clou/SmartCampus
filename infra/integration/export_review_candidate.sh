#!/usr/bin/env bash
# Reproduce the 14 December local runtime trees from existing Git objects.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
base=6c328b24f77e54f4e4efc0d520d1ce973510ac78
course=f05b3e80f9e42d8b115078981cc88854a1765e48
chat=3b5a6eefcedb00cba4fa82a9388fec40d9a87900
api=fdb250eddc958aa2911a12a9c5cc89cbcb731b33
repo=$(git rev-parse --absolute-git-dir)
root=$(mktemp -d "${TMPDIR:-/tmp}/smartcampus-review.XXXXXXXX")
echo "Private export directory: $root"
mkdir "$root/combined"

apply_reviewed_patch() {
  local name=$1 digest=$2 target=$3
  git show "$chat:docs/final-exam/quality/$name" > "$root/$name"
  (cd "$root" && printf '%s  %s\n' "$digest" "$name" | shasum -a 256 -c -)
  (cd "$root/$target" && patch --fuzz=0 -p1 < "$root/$name")
}

verify_runtime() (
  local target=$1 expected=$2 actual
  cd "$root/$target"
  export GIT_INDEX_FILE="$root/$target.index" GIT_DIR="$repo" GIT_WORK_TREE="$PWD"
  git -c core.autocrlf=false add --force -- frontend backend database pytest.ini
  actual=$(git write-tree)
  printf '%s runtime tree: %s\n' "$target" "$actual"
  test "$actual" = "$expected"
)

git archive "$base" frontend | tar -xf - -C "$root/combined"
for source in "$course" "$chat"; do
  git diff --name-only -z "$base" "$source" -- frontend |
    xargs -0 git archive "$source" -- | tar -xf - -C "$root/combined"
done
git archive "$api" backend database pytest.ini | tar -xf - -C "$root/combined"
apply_reviewed_patch combined-workspace.patch e1f2af6205e9079c38e441cd5c10916de90f1e6cbc372e070c986b9cd4a6070d combined
verify_runtime combined 1c67185f14ef18d4bbb8f9a15299f0b9e5f85d8a
cp -R "$root/combined" "$root/proposal"
apply_reviewed_patch notice-proposal.patch 69b69c2f508cb26f921813f315577fac2544e92c9cbe09193712aa4dd6e3858d proposal
verify_runtime proposal 007f7d8226eaf6c065736665fee1a7aae2b2e7e1
