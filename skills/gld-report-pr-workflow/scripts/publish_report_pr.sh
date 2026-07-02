#!/usr/bin/env bash
#===============================================================================
# GLD report PR workflow — branch -> copy -> commit -> push -> draft PR
#
# Purpose : Publish a finished GLD survey report Markdown artifact to the gld-ai
#           repository as a DRAFT pull request, preserving the GLD survey-folder
#           structure and committing only the intended report file(s).
#
# Run by  : gld-report-pr-workflow (SKILL.md)
#
# Inputs  : fill every FILL placeholder below. Run from inside a clean local
#           clone of the gld-ai repo.
#
# Evidence/safety rules (do NOT remove — these are guardrails, see SKILL.md):
#   - Never commit raw microdata from the raw _M folder (record-level files, one
#     row per person/household, containing respondent or worker-level data).
#   - Never commit generated quality-check output unless explicitly requested.
#   - Never use `git add -A`; stage only the named report file(s).
#   - Open a DRAFT PR. Opening the PR is NOT approval to generate do-file code.
#   - Pre-PR gld-report-review must have passed (or the user explicitly accepted
#     unresolved risk) before this script is run.
#
# This is a fixed command SEQUENCE the agent executes. Do not reorder steps.
#===============================================================================
set -euo pipefail

# ---- FILL: identifiers --------------------------------------------------------
ISO3="FILL"            # FILL: ISO3 country code, e.g. GEO
YEAR="FILL"            # FILL: survey year, e.g. 2023
SURVEY="FILL"          # FILL: survey acronym, e.g. LFS
# Full harmonized package folder name, e.g. GEO_2023_LFS_V01_M_V03_A_GLD
PACKAGE="FILL"         # FILL: {ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD

# ---- FILL: paths --------------------------------------------------------------
# Local report produced by the harmonization Work folder + passed pre-PR review.
SOURCE_REPORT="FILL"   # FILL: absolute path to local {ISO3}_{YEAR}_report.md
# Root of the local gld-ai repo clone.
REPO_ROOT="FILL"       # FILL: absolute path to local gld-ai clone
# Default branch to base the PR on (confirm with `git remote show origin`).
BASE_BRANCH="FILL"     # FILL: e.g. main
# -----------------------------------------------------------------------------

# Derived names (do not edit the pattern).
REPORT_FILE="${ISO3}_${YEAR}_report.md"
COMMIT_MSG="Add ${ISO3} ${YEAR} survey report"
PR_TITLE="Add ${ISO3} ${YEAR} survey report"
# Report destination inside the repo, preserving GLD folder structure. The report
# belongs in the harmonized survey Work folder — never in .codex, a generic
# reports folder, or the raw _V##_M folder.
DEST_DIR="${REPO_ROOT}/${ISO3}/${ISO3}_${YEAR}_${SURVEY}/${PACKAGE}/Work"
DEST_REPORT="${DEST_DIR}/${REPORT_FILE}"

cd "${REPO_ROOT}"

# Step 1: confirm the local report exists in the source GLD Work folder.
[ -f "${SOURCE_REPORT}" ] || { echo "ERROR: source report not found: ${SOURCE_REPORT}"; exit 1; }

# Step 2: (manual gate) confirm pre-PR gld-report-review passed, or the user
#         explicitly accepts unresolved review risk. Do not bypass silently.

# Step 3: inspect repo status BEFORE changing branches (must be clean of
#         unrelated changes; do not carry unrelated previous work into the PR).
git status

# Step 4: create or switch to the country-year branch from the remote default.
git fetch origin "${BASE_BRANCH}"
BRANCH="${ISO3}_${YEAR}"
if git show-ref --verify --quiet "refs/heads/${BRANCH}" || git ls-remote --exit-code --heads origin "${BRANCH}" >/dev/null 2>&1; then
    # Branch name already taken -> fall back to the _report suffix.
    BRANCH="${ISO3}_${YEAR}_report"
fi
git checkout -b "${BRANCH}" "origin/${BASE_BRANCH}"

# Step 5: copy the report into the matching GLD folder structure.
mkdir -p "${DEST_DIR}"
cp "${SOURCE_REPORT}" "${DEST_REPORT}"

# Step 6: stage ONLY the report (and any intentional placeholder files). Never
#         `git add -A`. If empty folders are needed for structure, add minimal
#         placeholder files explicitly here.
git add "${DEST_REPORT}"

# Step 7: commit.
git commit -m "${COMMIT_MSG}"

# Step 8: push the branch.
git push -u origin "${BRANCH}"

# Step 9: open a DRAFT pull request to the default branch.
gh pr create \
    --draft \
    --base "${BASE_BRANCH}" \
    --head "${BRANCH}" \
    --title "${PR_TITLE}" \
    --body-file "FILL"   # FILL: path to PR body file built from assets/pr_body_template.md

# Step 10: report next step to the user — human review, or gld-report-review in
#          PR mode for inline GitHub comments. Do NOT proceed to do-file
#          generation from an unapproved report.
echo "Draft PR opened for ${BRANCH}. Next: human review or gld-report-review (PR mode)."
echo "Opening this PR is NOT approval to generate harmonization code."
