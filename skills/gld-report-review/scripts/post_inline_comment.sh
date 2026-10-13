#!/usr/bin/env bash
#===============================================================================
# post_inline_comment.sh — leave an inline GLD report-review comment on a PR
#
# Purpose : Post one actionable, single-issue inline review comment on a changed
#           line of a report PR, with a fallback to a PR-level comment when the
#           target line is not part of the diff.
#
# Run by  : gld-report-review (SKILL.md), step "Leave Review Findings".
#
# Inputs  : edit the FILL placeholders below before running.
#             OWNER       FILL: GitHub org/owner, e.g. worldbank
#             REPO        FILL: repository name, e.g. gld
#             PR_NUMBER   FILL: pull request number
#             REPORT_PATH FILL: report path in the PR, e.g.
#                               .../Work/{ISO3}_{YEAR}_report.md
#             LINE        FILL: line number in the PR diff (RIGHT side)
#             BODY        FILL: one actionable comment, one issue only
#
# Outputs : creates the inline comment via the GitHub API, or a PR-level review
#           comment if GitHub rejects the line as not part of the diff.
#
# Evidence rule (do not change): comment content is the reviewer's judgment.
#           This script only transports it. Keep one issue per comment and state
#           whether the issue blocks report-to-code, per SKILL.md comment rules.
#===============================================================================

set -euo pipefail

OWNER="FILL"          # FILL: e.g. worldbank
REPO="FILL"           # FILL: e.g. gld
PR_NUMBER="FILL"      # FILL: e.g. 1234
REPORT_PATH="FILL"    # FILL: report path inside the PR
LINE="FILL"           # FILL: line number in the PR diff (RIGHT side)
BODY="FILL"           # FILL: actionable, single-issue comment text

# Resolve the PR head commit (inline comments must pin to it).
COMMIT_ID=$(gh pr view "$PR_NUMBER" --repo "$OWNER/$REPO" --json headRefOid -q .headRefOid)

# Try an inline comment on the changed report line.
if gh api "repos/$OWNER/$REPO/pulls/$PR_NUMBER/comments" \
  -f body="$BODY" \
  -f commit_id="$COMMIT_ID" \
  -f path="$REPORT_PATH" \
  -F line="$LINE" \
  -f side='RIGHT' 2>/tmp/post_inline_comment.err; then
  echo "Inline comment posted on $REPORT_PATH:$LINE"
  exit 0
fi

# Fallback: GitHub rejected the line (not part of the diff). Leave a PR-level comment.
echo "Inline line rejected; falling back to a PR-level review comment." >&2
cat /tmp/post_inline_comment.err >&2
gh pr review "$PR_NUMBER" --repo "$OWNER/$REPO" --comment \
  --body "$REPORT_PATH, line $LINE: $BODY"
