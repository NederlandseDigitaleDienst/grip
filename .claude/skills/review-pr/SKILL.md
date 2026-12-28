---
name: review-pr
description: Review a pull request of this repository with a fresh reviewer and post the findings. Use before offering a pull request for merging.
---

1. Determine the risk class from the changed files, using the table in AGENTS.md.
2. Start the `high-risk-reviewer` agent for red work and the `reviewer` agent otherwise. Give it the pull request number or branch, not your reasoning.
3. Check each finding against the code yourself.
4. Post the findings in the pull request, fix what holds, and note what you did not fix and why.
