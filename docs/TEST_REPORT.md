# Tesztjelentés

Generálva: 2026-12-14T22:15:17Z · Python 3.12.3 · pytest 9.2.0 · git 2.43.0

## 1. Harness tesztek (`python -m pytest local_agent/tests -v`)

```
test_backend.py::test_write_allowed_file_refuses_protected_and_unlisted PASSED [  1%]
test_backend.py::test_mock_backend_round_one_is_ascii_only_and_round_two_is_unicode PASSED [  2%]
test_backend.py::test_openai_backend_rejects_non_local_hosts PASSED [  4%]
test_backend.py::test_openai_backend_accepts_localhost_variants PASSED [  5%]
test_backend.py::test_openai_tool_loop_writes_allowed_file_and_finishes PASSED [  6%]
test_backend.py::test_openai_tool_loop_respects_step_limit PASSED [  8%]
test_backend.py::test_openai_backend_reports_unreachable_endpoint PASSED [  9%]
test_e2e.py::test_full_review_cycle_ends_done PASSED   [ 10%]
test_e2e.py::test_evidence_reports_scope_violation_for_out_of_scope_edit PASSED [ 12%]
test_protocol.py::test_allowed_transitions[READY-RUNNING] PASSED [ 13%]
test_protocol.py::test_allowed_transitions[RUNNING-WAITING_FOR_REVIEW] PASSED [ 15%]
test_protocol.py::test_allowed_transitions[WAITING_FOR_REVIEW-REWORK_REQUESTED] PASSED [ 16%]
test_protocol.py::test_allowed_transitions[REWORK_REQUESTED-RUNNING] PASSED [ 17%]
test_protocol.py::test_allowed_transitions[WAITING_FOR_REVIEW-APPROVED] PASSED [ 19%]
test_protocol.py::test_allowed_transitions[APPROVED-DONE] PASSED [ 20%]
test_protocol.py::test_allowed_transitions[WAITING_FOR_REVIEW-BLOCKED] PASSED [ 21%]
test_protocol.py::test_forbidden_transitions[READY-DONE] PASSED [ 23%]
test_protocol.py::test_forbidden_transitions[RUNNING-DONE] PASSED [ 24%]
test_protocol.py::test_forbidden_transitions[WAITING_FOR_REVIEW-DONE] PASSED [ 26%]
test_protocol.py::test_forbidden_transitions[DONE-RUNNING] PASSED [ 27%]
test_protocol.py::test_forbidden_transitions[BLOCKED-RUNNING] PASSED [ 28%]
test_protocol.py::test_forbidden_transitions[FAILED-READY] PASSED [ 30%]
test_protocol.py::test_forbidden_transitions[READY-UNKNOWN] PASSED [ 31%]
test_protocol.py::test_validate_review_accepts_changes_requested PASSED [ 32%]
test_protocol.py::test_validate_review_accepts_approved_without_findings PASSED [ 34%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-missing keys] PASSED [ 35%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-schema_version] PASSED [ 36%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-iteration0] PASSED [ 38%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-iteration1] PASSED [ 39%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-decision] PASSED [ 41%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-at least one finding] PASSED [ 42%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-critical or major] PASSED [ 43%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-severity] PASSED [ 45%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-file] PASSED [ 46%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-run_id] PASSED [ 47%]
test_protocol.py::test_validate_review_rejects_invalid[<lambda>-findings] PASSED [ 49%]
test_protocol.py::test_event_log_assigns_increasing_ids PASSED [ 50%]
test_protocol.py::test_event_log_detects_corrupt_line PASSED [ 52%]
test_protocol.py::test_atomic_write_leaves_no_temp_files PASSED [ 53%]
test_protocol.py::test_state_roundtrip_and_validation PASSED [ 54%]
test_protocol.py::test_state_rejects_unknown_status PASSED [ 56%]
test_runner.py::test_dirty_working_tree_fails_the_run PASSED [ 57%]
test_runner.py::test_missing_review_times_out_to_blocked PASSED [ 58%]
test_runner.py::test_invalid_review_is_rejected_and_not_processed PASSED [ 60%]
test_runner.py::test_changes_then_approved_completes_the_run PASSED [ 61%]
test_runner.py::test_rework_limit_blocks_the_run PASSED [ 63%]
test_runner.py::test_interrupted_waiting_run_resumes_without_rerunning_backend PASSED [ 64%]
test_runner.py::test_state_of_another_task_is_refused PASSED [ 65%]
test_runner.py::test_protected_task_path_is_rejected PASSED [ 67%]
test_runner.py::test_reused_review_id_is_reported PASSED [ 68%]
test_runner.py::test_review_for_wrong_iteration_is_rejected PASSED [ 69%]
test_runner.py::test_resume_from_rework_requested_reruns_backend_with_feedback PASSED [ 71%]
test_runner.py::test_agent_writing_review_file_blocks_the_run PASSED [ 72%]
test_workspace.py::test_unsafe_paths_rejected[../etc/passwd] PASSED [ 73%]
test_workspace.py::test_unsafe_paths_rejected[/etc/passwd] PASSED [ 75%]
test_workspace.py::test_unsafe_paths_rejected[a/../../b] PASSED [ 76%]
test_workspace.py::test_unsafe_paths_rejected[] PASSED [ 78%]
test_workspace.py::test_unsafe_paths_rejected[.] PASSED [ 79%]
test_workspace.py::test_normalize_rel_canonicalizes PASSED [ 80%]
test_workspace.py::test_symlink_escape_is_rejected PASSED [ 82%]
test_workspace.py::test_is_forbidden[tests/test_acceptance.py-True] PASSED [ 83%]
test_workspace.py::test_is_forbidden[.agent/state.json-True] PASSED [ 84%]
test_workspace.py::test_is_forbidden[local_agent/runner.py-True] PASSED [ 86%]
test_workspace.py::test_is_forbidden[.git/config-True] PASSED [ 87%]
test_workspace.py::test_is_forbidden[src/text_utils.py-False] PASSED [ 89%]
test_workspace.py::test_is_forbidden[tests/test_text_utils.py-False] PASSED [ 90%]
test_workspace.py::test_is_forbidden[tests/test_acceptance.py.bak-False] PASSED [ 91%]
test_workspace.py::test_scope_violations_flags_unallowed_and_protected PASSED [ 93%]
test_workspace.py::test_git_changed_files_reports_modified_and_untracked PASSED [ 94%]
test_workspace.py::test_git_diff_text_includes_untracked_content PASSED [ 95%]
test_workspace.py::test_failed_tests_parses_short_summary PASSED [ 97%]
test_workspace.py::test_tail_truncates_from_the_start PASSED [ 98%]
test_workspace.py::test_git_diff_text_never_reads_through_symlink_outside_repo PASSED [100%]
============================== 73 passed in 7.74s ==============================
```

## 2. Feladat-suite a baseline-on (`python -m pytest`)

Várt eredmény: a TODO stub miatt az acceptance-tesztek bukjanak (`NotImplementedError`).

```
FAILED tests/test_acceptance.py::test_normalize_whitespace_acceptance[caf\xe9  na\xefve-caf\xe9 na\xefve]
8 failed in 0.02s
```

## 3. Statikus elemzés

```
pyflakes exit=0
```

## 4. Teljes ciklus eseménysorrendje (szkriptelt reviewerrel)

Forrás: `local_agent/tests/test_e2e.py`, valódi alfolyamat, valódi stdout-protokoll.

```
1 RUN_STARTED (attempt 1)
2 TASK_STARTED
3 TASK_COMPLETED  test_exit_code=1  (NBSP/EM SPACE acceptance-hibák)
4 WAITING_FOR_REVIEW
5 REVIEW_RECEIVED decision=CHANGES_REQUESTED finding_count=2
6 REWORK_STARTED (attempt 2)
7 TASK_COMPLETED  test_exit_code=0
8 WAITING_FOR_REVIEW
9 REVIEW_RECEIVED decision=APPROVED finding_count=0
10 RUN_COMPLETED final_status=DONE
```

A sorrend a `test_e2e.py` futásából származik; ellenőrizve: az `event_id` monotonitása és az stdout és az `events.jsonl` egyezése.
