# .agent/ – workflow state directory

Tracked files:
- `current_task.json` – the task definition for the current run.
- `README.md` – this file.

Runtime files (git-ignored, see docs/DECISIONS.md D-007):
- `state.json` – runner state (written only by the runner).
- `events.jsonl` – append-only event log (written only by the runner).
- `claude_review.json` – review decision (written only by the reviewer).
- `local_report.json` – last local attempt report (written only by the runner).
- `review_evidence.json` – optional evidence dump for the reviewer.
- `logs/runner.log` – human-readable runner log.
