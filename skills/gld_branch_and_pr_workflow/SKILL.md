---
name: gld_branch_and_pr_workflow
description: Use when syncing GLD harmonization changes into the repo, choosing the correct branch, protecting unrelated local work, and preparing commits, pushes, and pull requests safely.
---

# GLD Branch and PR Workflow

Use this skill when the user wants the harmonization changes reflected in the GitHub repo.

## Core rule

Protect the user's existing local work first.

Do not assume the current checkout is safe to edit just because the repo is open locally.

## Workflow

### 1. Identify the correct branch

- confirm the intended branch before copying files into the repo
- do not leave country changes on an unrelated branch

### 2. Check for unrelated local changes

- inspect `git status`
- if the current checkout has unrelated edits, avoid disturbing them
- prefer a separate worktree when needed

### 3. Sync only the intended files

Typical files to sync:

- new or revised GLD do-files
- CSD markdown files
- other country-specific documentation requested by the user

Do not casually move or overwrite unrelated repo content.

### 4. Commit discipline

- commit only the intended survey or country changes
- use a commit message that says what changed
- if creating a later harmonized version, mention the methodological change explicitly

### 5. Push and PR

- push the correct branch
- update an existing PR if that is the intended workflow
- create a new PR only when needed

## Good practice

- if the user has unrelated work in the main checkout, use a worktree
- do not reset or clean the repo unless explicitly asked
- if a commit accidentally lands on the wrong branch, move it safely rather than rewriting unrelated work
