# Branch and worktree convention

The primary checkout (`c:\Users\Steph\Repos\vicinitideals`) stays on `main`.
Branched work lives in worktrees at
`c:\Users\Steph\Repos\vicinitideals-worktrees\<slug>\` so parallel agent
sessions don't collide on shared working-tree state.

## When to use a worktree

- **Bug fixes, small tweaks, doc edits, config changes** → work on `main` in the
  primary checkout. No worktree.
- **New features, refactors, risky changes** → **confirm with the user first**
  before creating a worktree. Don't start branched work in the primary checkout.

## Per-worktree setup

From the primary checkout:

```bash
git worktree add ../vicinitideals-worktrees/<slug> -b feature/<slug> main
cp .env ../vicinitideals-worktrees/<slug>/.env   # only if the work needs the app's settings
```

**No `uv sync` in a worktree.** Run Python from the primary checkout's
environment (`../vicinitideals/.venv/Scripts/python.exe -m pytest ...` from the
worktree). A private `.venv` is about 900 MB per worktree; 513 worktrees reached
~500 GB on 2026-12-21. Make one only when the branch changes dependencies
(`pyproject.toml` / `uv.lock`), and the sweep removes it with the worktree.

The shared `.git` object DB makes the checkout itself cheap (~100-250 MB).

## Granularity

One branch = one shippable slice = one worktree. If a worktree's scope grows
beyond one mergeable change, split it into multiple branches/worktrees. Merge
each slice when independently deployable; gate user-visible behaviour with
feature flags rather than delaying merges.

## Cleanup

**Policy:** a worktree is removed once its branch is pushed and its work is
merged or handed off; the coordinator removes a lane's worktree when it merges
the lane. A sweep catches the rest. At the start of each working session (and
at least weekly) run:

```bash
uv run python scripts/worktree_sweep.py            # report
uv run python scripts/worktree_sweep.py --apply    # remove
```

It removes only worktrees that are clean (nothing changed beyond `.venv/`),
pushed (HEAD on an `origin/*` branch) and idle for 3 days (`--days`).
`--archive-dirty` also takes idle, pushed worktrees with leftover edits, after
saving them as a patch and a tarball in `_archived-dirty/<name>/`. Unpushed or
recent worktrees are never touched.

Remove a finished worktree by hand:

```bash
git worktree remove <path> && git branch -d <branch>
```

Find stale worktrees (run from the primary checkout, safe weekly):

```bash
git worktree list --porcelain | grep '^worktree' | awk '{print $2}' | while read wt; do
  branch=$(git -C "$wt" branch --show-current)
  if [ -n "$branch" ] && [ "$branch" != "main" ] && git merge-base --is-ancestor "$branch" main 2>/dev/null; then
    echo "stale (merged): $wt on $branch"
  fi
done
```
