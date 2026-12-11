# 255 -- Trim the agent instructions (Anthropic "Unhobbling agent harnesses", read 12-10) [Claude] [Steph: says go]

Source: https://claude.dev/blog/unhobbling-agent-harnesses/ (Steph asked 12-10 whether it teaches us to adjust).

Proposed (offered to Steph 12-10, waiting on a go):
1. Run `/claude-api prompt-audit` on CLAUDE.md (286 lines), .claude/agents/*.md (7 profiles), scripts/credit_worker_rules.md, the wave briefs; `/claude-api harness-audit` on scripts/credit_worker.py.
2. Prune the memory index (156 lines, ~190 files): superseded rulings and history entries become one line or go; every kept rule says when it applies and why.
3. Drop emphasis words (IMPORTANT/NEVER/MUST) except true safety boundaries (no `down -v`, no sudo, no credentials), which keep a one-line reason.
4. Credit workers (unattended): add a "harness problems" section to the final report (refused tools, missing files, silent failures) -- the 12-08 refused-script bug went unnoticed for two days; show each worker its $ budget in the brief.
5. Keep: lot-by-lot move reading and the verifier on credit readers (12-10: verifier overturned 38 of 98 work orders) -- those are completion checks on output, which the article endorses, not per-step rituals.
Measure: compare a wave's cost and rework before/after.
