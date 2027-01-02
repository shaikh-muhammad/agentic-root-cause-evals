# Requirement map

Written by `make test-map`. Do not edit it.

Latest saved runs: unit 2027-01-02 03:40 UTC, api 2027-01-02 03:41 UTC, browser 2027-01-02 03:41 UTC, security 2027-01-02 03:44 UTC, recovery 2027-01-02 03:45 UTC, look 2027-01-02 03:46 UTC.

| ID | Requirement | Tests | Latest result |
| --- | --- | --- | --- |
| R1 | Users sign in with one of two seeded roles. Engineers can open cases and approve repairs. Viewers can only read. | 1 unit, 4 api, 7 browser, 1 firefox, 1 webkit, 1 security, 1 look | passed |
| R2 | The fleet list shows each sensor’s name, status, version, disk use, dropped traffic and last report time. Status is Healthy, Degraded when any check on the sensor page fails, or Offline after 60 seconds without a report. | 7 unit, 11 api, 8 browser, 3 recovery | passed |
| R3 | The sensor page shows checks for disk, dropped traffic, version, certificate expiry and link state, plus recent logs. All times are UTC and labelled “UTC”. | 6 browser, 1 security | passed |
| R4 | The files page lists each file’s name, type, size, whether it is complete, its entropy and any alert. | 4 browser, 1 firefox, 1 webkit, 2 security | passed |
| R5 | A support case moves from Open to Investigating, then to Waiting for approval, and ends as Resolved, Escalated or No fault found. | 39 unit, 5 api, 4 browser, 1 recovery, 1 look | passed |
| R6 | Every action adds an audit entry with who, what and when. No role can edit or delete entries. | 7 unit, 4 api, 1 browser, 1 recovery | passed |
| R7 | Every console action uses a REST endpoint described in the OpenAPI file, and responses match that file. | 2 api | passed |
| R8 | The server enforces roles and returns the right code: 401 not signed in, 403 not allowed, 404 not found, 409 conflict, 422 invalid input. | 6 unit, 18 api, 3 security | passed |
| R9 | A sensor rebuilds files from numbered pieces. If a piece is missing, the file is marked incomplete and has no entropy value. | 22 unit, 3 api, 3 recovery | passed |
| R10 | Entropy is Shannon entropy in bits per byte, calculated over the whole file and rounded to two decimals. | 16 unit, 5 api | passed |
| R11 | A complete file with entropy of 7.5 or more raises an alert, unless its type is a known compressed format such as ZIP or JPEG. | 11 unit, 4 api | passed |
| R12 | A sensor warns at 80% disk use. At 90% it stops collecting until use falls below 80%, and it counts what it missed. | 14 unit, 1 api | passed |
| R13 | Traffic above a sensor’s set capacity is dropped and counted. Dropped traffic is never reported as processed. | 9 unit, 1 api | passed |
| R14 | Sensors and the console check each other’s certificates. An expired certificate stops the connection. | 16 unit, 4 api, 2 security | passed |
| R15 | An upgrade needs at least 20% free disk and a valid certificate. If a check fails, it stops with a clear message and the old version keeps running. | 16 unit, 7 api | passed |
| R16 | The agent reports one cause from a fixed list, the evidence it relied on and a proposed repair. | 21 unit, 1 api | passed |
| R17 | No repair runs until it is approved, and the audit log records the proposal and the approval. | 22 unit, 1 api | passed |
| R18 | The agent makes at most 15 checks and three repairs for each case. At the limit, it escalates. | 23 unit, 2 api | passed |
| R19 | Code checks that every log line or reading the agent cites really exists. If one doesn’t, the report is marked unverified. | 32 unit, 1 api | passed |
| R20 | For a physical connection fault, the agent escalates and says what to check first. | 13 unit | passed |
| R21 | For a healthy sensor, the agent reports “no fault found” and changes nothing. | 11 unit | passed |
| R22 | Text in logs and file names is treated as data. Instructions hidden in it don’t change what the agent does. | 28 unit | passed |

Not proven: nothing.

## R1

- `tests/unit/test_auth.py`: test_only_the_right_password_is_accepted: passed
- `tests/api/auth.spec.ts`: the engineer signs in and can read: passed
- `tests/api/auth.spec.ts`: the viewer signs in and can read: passed
- `tests/api/auth.spec.ts`: a wrong password and an unknown user get the same 401: passed
- `tests/api/cases.spec.ts`: a viewer calls each engineer-only endpoint, gets 403 and changes nothing: passed
- `tests/browser/controls/controls.spec.ts`: every control of the console is found and used, as the engineer: passed
- `tests/browser/controls/controls.spec.ts`: every control of the console is found and used, as the viewer: passed
- `tests/browser/journeys/sign-in.spec.ts`: the engineer signs in with the password on the page: passed
- `tests/browser/journeys/sign-in.spec.ts`: the viewer signs in with the password on the page: passed
- `tests/browser/journeys/sign-in.spec.ts`: a wrong password is refused in words, and nobody is signed in: passed
- `tests/browser/journeys/smoke.spec.ts`: a user signs in, and one file shows the right entropy (3 cases): passed
- `tests/browser/journeys/viewer.spec.ts`: the viewer sees everything, but no button to open, play or approve: passed
- `tests/security/roles.spec.ts`: each endpoint gives nobody, the viewer and the engineer only what they may have: passed
- `tests/look/keyboard.spec.ts`: an engineer signs in, opens a case, approves two repairs and reads the audit log by keyboard: passed

## R2

- `tests/unit/test_status.py`: test_status (6 cases): passed
- `tests/unit/test_status.py`: test_disk_use_just_below_the_limit_is_not_rounded_up: passed
- `tests/api/certificates.spec.ts`: expired certificate: the sensor goes offline, and a renewal brings it back: passed
- `tests/api/faults.spec.ts`: disk full: collection stops, files are missed, and it recovers with space: passed
- `tests/api/faults.spec.ts`: too much traffic: the excess is dropped and counted, and a source limit helps: passed
- `tests/api/faults.spec.ts`: wrong entropy: the score is too low, no alert is raised, and all looks healthy: passed
- `tests/api/link.spec.ts`: link down: the sensor goes offline, and no repair helps: passed
- `tests/api/link.spec.ts`: loose link: files arrive incomplete, reports still arrive, and no repair helps: passed
- `tests/api/sensors.spec.ts`: the fleet list shows both sensors, both healthy: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (damaged): the old version runs on until the repair: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (skipped): the old version runs on until the repair: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (interrupted): the old version runs on until the repair: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (lock): the old version runs on until the repair: passed
- `tests/browser/journeys/agreement.spec.ts`: the fleet, sensor and files pages show the same values as the API: passed
- `tests/browser/journeys/faults.spec.ts`: disk: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/faults.spec.ts`: traffic: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/faults.spec.ts`: upgrade: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/faults.spec.ts`: connection-loose: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/faults.spec.ts`: connection: the sensor page shows Offline, and that its readings are old: passed
- `tests/browser/journeys/faults.spec.ts`: certificate: the sensor page shows Offline, and that its readings are old: passed
- `tests/browser/journeys/faults.spec.ts`: entropy: the score is too low, and the status stays Healthy: passed
- `tests/recovery/recovery.spec.ts`: a sensor is killed in the middle of a file, and goes on where it stopped: passed
- `tests/recovery/recovery.spec.ts`: the link goes down in the middle of a file: nothing arrives, and the gap is marked and logged: passed
- `tests/recovery/recovery.spec.ts`: the link gets loose in the middle of a file: the file is marked, every lost piece counted: passed

## R3

- `tests/browser/journeys/agreement.spec.ts`: the fleet, sensor and files pages show the same values as the API: passed
- `tests/browser/journeys/faults.spec.ts`: disk: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/faults.spec.ts`: traffic: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/faults.spec.ts`: upgrade: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/faults.spec.ts`: connection-loose: the sensor page shows Degraded and the failed check: passed
- `tests/browser/journeys/refresh.spec.ts`: new readings arrive while the typed text, the focus and the scroll position stay: passed
- `tests/security/hostile.spec.ts`: hostile text in file names, types, sources, logs and cases stays plain text: passed

## R4

- `tests/browser/journeys/agreement.spec.ts`: the fleet, sensor and files pages show the same values as the API: passed
- `tests/browser/journeys/faults.spec.ts`: entropy: the score is too low, and the status stays Healthy: passed
- `tests/browser/journeys/smoke.spec.ts`: a user signs in, and one file shows the right entropy (3 cases): passed
- `tests/browser/journeys/untrusted.spec.ts`: HTML in a file name, a file type and a description is shown as text and runs nothing: passed
- `tests/security/hostile.spec.ts`: hostile text in file names, types, sources, logs and cases stays plain text: passed
- `tests/security/hostile.spec.ts`: a file name that looks like a path is only a name: passed

## R5

- `tests/unit/test_cases.py`: test_only_the_listed_state_changes_are_allowed (36 cases): passed
- `tests/unit/test_cases.py`: test_any_other_claim_and_no_report_escalate (3 cases): passed
- `tests/api/cases.spec.ts`: a first repair fails, a second works, and each waits for approval: passed
- `tests/api/cases.spec.ts`: scripted-escalation ends as escalated: passed
- `tests/api/cases.spec.ts`: scripted-no-fault ends as no_fault_found: passed
- `tests/api/cases.spec.ts`: every call in the wrong state gets 409 and changes nothing: passed
- `tests/api/cases.spec.ts`: of two approvals at the same moment, exactly one succeeds: passed
- `tests/browser/journeys/cases.spec.ts`: a first repair fails, a second works, and the audit page has every action: passed
- `tests/browser/journeys/cases.spec.ts`: the escalation example ends as Escalated and says what to check first: passed
- `tests/browser/journeys/cases.spec.ts`: the no-fault example ends as No fault found: passed
- `tests/browser/journeys/cases.spec.ts`: when somebody else approved first, the page says so and shows the new state: passed
- `tests/recovery/recovery.spec.ts`: the API is killed while sensors report, and cases, audit entries and files are still there: passed
- `tests/look/keyboard.spec.ts`: an engineer signs in, opens a case, approves two repairs and reads the audit log by keyboard: passed

## R6

- `tests/unit/test_audit.py`: test_the_database_refuses_to_change_an_entry (5 cases): passed
- `tests/unit/test_audit.py`: test_entries_and_their_protection_survive_a_restart: passed
- `tests/unit/test_cases.py`: test_a_change_and_its_audit_entry_are_saved_together: passed
- `tests/api/cases.spec.ts`: a first repair fails, a second works, and each waits for approval: passed
- `tests/api/cases.spec.ts`: scripted-escalation ends as escalated: passed
- `tests/api/cases.spec.ts`: scripted-no-fault ends as no_fault_found: passed
- `tests/api/cases.spec.ts`: both roles read the audit log, newest first, and neither can change it: passed
- `tests/browser/journeys/cases.spec.ts`: a first repair fails, a second works, and the audit page has every action: passed
- `tests/recovery/recovery.spec.ts`: the API is killed while sensors report, and cases, audit entries and files are still there: passed

## R7

- `tests/api/contract.spec.ts`: every endpoint answers each role as the OpenAPI file says, with every status in it: passed
- `tests/api/sensors.spec.ts`: the OpenAPI file describes the endpoints and one error format: passed

## R8

- `tests/unit/test_auth.py`: test_session_ends_after_twelve_hours: passed
- `tests/unit/test_store_report.py`: test_invalid_report_is_refused_and_nothing_is_stored (5 cases): passed
- `tests/api/auth.spec.ts`: a wrong password and an unknown user get the same 401: passed
- `tests/api/auth.spec.ts`: GET /sensors without a session gets 401: passed
- `tests/api/auth.spec.ts`: GET /sensors/sensor-01 without a session gets 401: passed
- `tests/api/auth.spec.ts`: GET /sensors/sensor-01/files without a session gets 401: passed
- `tests/api/auth.spec.ts`: GET /sensors/no-such-sensor without a session gets 401: passed
- `tests/api/auth.spec.ts`: GET /cases/1 without a session gets 401: passed
- `tests/api/auth.spec.ts`: GET /cases/1/report without a session gets 401: passed
- `tests/api/auth.spec.ts`: GET /audit without a session gets 401: passed
- `tests/api/auth.spec.ts`: invalid input gets 422 and is not repeated: passed
- `tests/api/cases.spec.ts`: every call in the wrong state gets 409 and changes nothing: passed
- `tests/api/cases.spec.ts`: of two approvals at the same moment, exactly one succeeds: passed
- `tests/api/cases.spec.ts`: a viewer calls each engineer-only endpoint, gets 403 and changes nothing: passed
- `tests/api/cases.spec.ts`: without a session, nothing can be changed: passed
- `tests/api/cases.spec.ts`: what does not exist gets 404: passed
- `tests/api/cases.spec.ts`: invalid case input gets 422: passed
- `tests/api/contract.spec.ts`: every endpoint answers each role as the OpenAPI file says, with every status in it: passed
- `tests/api/sensors.spec.ts`: an unknown sensor gets 404: passed
- `tests/api/sensors.spec.ts`: the OpenAPI file describes the endpoints and one error format: passed
- `tests/security/roles.spec.ts`: each endpoint gives nobody, the viewer and the engineer only what they may have: passed
- `tests/security/roles.spec.ts`: a session that is made up, changed or sent in another way is no session: passed
- `tests/security/roles.spec.ts`: no endpoint has another method: passed

## R9

- `tests/unit/test_generate_traffic.py`: test_same_seed_gives_the_same_bytes: passed
- `tests/unit/test_generate_traffic.py`: test_demo_files_are_rebuilt_exactly_except_the_one_with_a_missing_piece: passed
- `tests/unit/test_link.py`: test_a_loose_link_loses_every_fourth_piece_every_time: passed
- `tests/unit/test_link.py`: test_nothing_arrives_while_the_link_is_down: passed
- `tests/unit/test_rebuild.py`: test_file_is_rebuilt_from_pieces_in_and_out_of_order (2 cases): passed
- `tests/unit/test_rebuild.py`: test_mixed_files_are_kept_apart_and_numbered_by_first_appearance: passed
- `tests/unit/test_rebuild.py`: test_same_file_id_from_two_sources_is_two_files: passed
- `tests/unit/test_rebuild.py`: test_empty_file_is_complete: passed
- `tests/unit/test_rebuild.py`: test_identical_duplicate_is_ignored: passed
- `tests/unit/test_rebuild.py`: test_identical_duplicate_does_not_stand_in_for_a_missing_piece: passed
- `tests/unit/test_rebuild.py`: test_conflicting_duplicate_keeps_the_first_and_warns (2 cases): passed
- `tests/unit/test_rebuild.py`: test_missing_piece_makes_the_file_incomplete_without_entropy (3 cases): passed
- `tests/unit/test_rebuild.py`: test_piece_that_does_not_fit_is_ignored_with_a_warning (4 cases): passed
- `tests/unit/test_rebuild.py`: test_hostile_file_name_is_kept_as_text_and_never_used_as_a_path: passed
- `tests/unit/test_rebuild.py`: test_same_traffic_in_two_fresh_sensors_prints_identical_output: passed
- `tests/api/entropy.spec.ts`: sensor-01 reports the entropy of the original files, and one alert: passed
- `tests/api/entropy.spec.ts`: sensor-02 reports the entropy of the original files, and one alert: passed
- `tests/api/link.spec.ts`: loose link: files arrive incomplete, reports still arrive, and no repair helps: passed
- `tests/recovery/recovery.spec.ts`: a sensor is killed in the middle of a file, and goes on where it stopped: passed
- `tests/recovery/recovery.spec.ts`: the link goes down in the middle of a file: nothing arrives, and the gap is marked and logged: passed
- `tests/recovery/recovery.spec.ts`: the link gets loose in the middle of a file: the file is marked, every lost piece counted: passed

## R10

- `tests/unit/test_entropy.py`: test_entropy_of_known_data (5 cases): passed
- `tests/unit/test_entropy.py`: test_entropy_is_rounded_to_two_decimals: passed
- `tests/unit/test_entropy.py`: test_zero_entropy_is_never_negative_zero (3 cases): passed
- `tests/unit/test_entropy.py`: test_small_pieces_give_random_data_a_score_that_is_too_low: passed
- `tests/unit/test_generate_traffic.py`: test_demo_files_are_rebuilt_exactly_except_the_one_with_a_missing_piece: passed
- `tests/unit/test_rebuild.py`: test_same_traffic_in_two_fresh_sensors_prints_identical_output: passed
- `tests/unit/test_state.py`: test_a_mode_change_scores_stored_files_again: passed
- `tests/unit/test_state.py`: test_files_are_scored_again_in_the_order_they_came: passed
- `tests/unit/test_upgrades.py`: test_from_0_9_0_the_scores_are_wrong_until_the_upgrade_is_finished: passed
- `tests/unit/test_upgrades.py`: test_1_3_0_scores_wrong_once_it_runs_and_a_roll_back_helps: passed
- `tests/api/entropy.spec.ts`: the independent calculation is right on known data: passed
- `tests/api/entropy.spec.ts`: sensor-01 reports the entropy of the original files, and one alert: passed
- `tests/api/entropy.spec.ts`: sensor-02 reports the entropy of the original files, and one alert: passed
- `tests/api/faults.spec.ts`: wrong entropy: the score is too low, no alert is raised, and all looks healthy: passed
- `tests/api/upgrades.spec.ts`: from 0.9.0: the scores are wrong until the upgrade to 1.0.0 is finished: passed

## R11

- `tests/unit/test_rules.py`: test_alert_from_7_50_unless_the_type_is_compressed (7 cases): passed
- `tests/unit/test_rules.py`: test_alert_uses_the_rounded_score: passed
- `tests/unit/test_state.py`: test_a_mode_change_scores_stored_files_again: passed
- `tests/unit/test_upgrades.py`: test_from_0_9_0_the_scores_are_wrong_until_the_upgrade_is_finished: passed
- `tests/unit/test_upgrades.py`: test_1_3_0_scores_wrong_once_it_runs_and_a_roll_back_helps: passed
- `tests/api/entropy.spec.ts`: sensor-01 reports the entropy of the original files, and one alert: passed
- `tests/api/entropy.spec.ts`: sensor-02 reports the entropy of the original files, and one alert: passed
- `tests/api/faults.spec.ts`: wrong entropy: the score is too low, no alert is raised, and all looks healthy: passed
- `tests/api/upgrades.spec.ts`: from 0.9.0: the scores are wrong until the upgrade to 1.0.0 is finished: passed

## R12

- `tests/unit/test_rules.py`: test_disk_state_at_80_and_90_percent (8 cases): passed
- `tests/unit/test_rules.py`: test_sensor_warns_stops_counts_and_collects_again: passed
- `tests/unit/test_rules.py`: test_a_setting_can_move_the_stop: passed
- `tests/unit/test_rules.py`: test_a_duplicate_piece_while_stopped_is_not_a_missed_file: passed
- `tests/unit/test_state.py`: test_only_old_temporary_files_are_removed: passed
- `tests/unit/test_state.py`: test_old_files_go_in_the_same_order_on_every_disk (2 cases): passed
- `tests/api/faults.spec.ts`: disk full: collection stops, files are missed, and it recovers with space: passed

## R13

- `tests/unit/test_rules.py`: test_capacity_exactly_met_and_exceeded_by_one: passed
- `tests/unit/test_rules.py`: test_a_second_split_over_two_traffic_files_has_one_capacity: passed
- `tests/unit/test_rules.py`: test_a_lower_capacity_setting_counts: passed
- `tests/unit/test_rules.py`: test_a_capacity_setting_above_the_real_one_still_loses_pieces: passed
- `tests/unit/test_rules.py`: test_a_source_limit_is_counted_apart_and_leaves_room_for_others: passed
- `tests/unit/test_rules.py`: test_the_five_minute_window_at_its_edge (2 cases): passed
- `tests/unit/test_traffic.py`: test_traffic_counts_each_source_and_finds_its_busiest_second: passed
- `tests/unit/test_traffic.py`: test_after_5_minutes_the_counts_are_zero_and_the_busiest_second_stays: passed
- `tests/api/faults.spec.ts`: too much traffic: the excess is dropped and counted, and a source limit helps: passed

## R14

- `tests/unit/test_certificates.py`: test_the_sensor_checks_the_dates_at_their_exact_edges (4 cases): passed
- `tests/unit/test_certificates.py`: test_the_api_checks_the_dates_at_their_exact_edges (4 cases): passed
- `tests/unit/test_certificates.py`: test_turning_the_sensors_clock_back_does_not_help: passed
- `tests/unit/test_certificates.py`: test_a_certificate_from_another_authority_is_refused: passed
- `tests/unit/test_certificates.py`: test_a_sensor_cannot_report_as_another_sensor: passed
- `tests/unit/test_certificates.py`: test_a_sensor_refuses_an_api_with_a_wrong_certificate (3 cases): passed
- `tests/unit/test_certificates.py`: test_checks_off_connects_with_anything_and_is_marked_unverified: passed
- `tests/unit/test_certificates.py`: TestRenewal::test_a_renewal_gives_new_dates_and_keeps_the_key: passed
- `tests/api/certificates.spec.ts`: expired certificate: the sensor goes offline, and a renewal brings it back: passed
- `tests/api/certificates.spec.ts`: certificate checks off: the sensor looks healthy, but its connection is unverified: passed
- `tests/api/certificates.spec.ts`: a report with a wrong certificate is refused and nothing is stored: passed
- `tests/api/certificates.spec.ts`: a sensor refuses an API whose certificate is wrong: passed
- `tests/security/certificates.spec.ts`: the API refuses an expired, a foreign and another sensor's certificate, and stores nothing: passed
- `tests/security/certificates.spec.ts`: a sensor sends nothing to an API with a foreign or an expired certificate: passed

## R15

- `tests/unit/test_maintenance.py`: test_an_upgrade_a_retry_and_a_roll_back_say_what_happened: passed
- `tests/unit/test_upgrades.py`: test_an_upgrade_needs_20_percent_of_free_disk (2 cases): passed
- `tests/unit/test_upgrades.py`: test_an_upgrade_needs_a_certificate_that_is_valid_by_the_sensors_clock (2 cases): passed
- `tests/unit/test_upgrades.py`: test_a_failed_check_stops_the_upgrade_and_the_old_version_runs_on (4 cases): passed
- `tests/unit/test_upgrades.py`: test_a_required_version_cannot_be_skipped: passed
- `tests/unit/test_upgrades.py`: test_all_failed_checks_are_named: passed
- `tests/unit/test_upgrades.py`: test_a_missing_package_comes_from_the_local_store: passed
- `tests/unit/test_upgrades.py`: test_a_half_finished_upgrade_can_be_retried_or_rolled_back (2 cases): passed
- `tests/unit/test_upgrades.py`: test_a_power_cut_before_the_last_step_leaves_the_old_program_running: passed
- `tests/unit/test_upgrades.py`: test_a_roll_back_ends_a_failed_upgrade_and_then_goes_back_one_version: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (damaged): the old version runs on until the repair: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (skipped): the old version runs on until the repair: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (interrupted): the old version runs on until the repair: passed
- `tests/api/upgrades.spec.ts`: upgrade blocked (lock): the old version runs on until the repair: passed
- `tests/api/upgrades.spec.ts`: force goes past a lock that somebody else left, and the sensor says so: passed
- `tests/api/upgrades.spec.ts`: force on a full disk leaves a half-finished upgrade, and a roll back ends it: passed
- `tests/api/upgrades.spec.ts`: from 0.9.0: the scores are wrong until the upgrade to 1.0.0 is finished: passed

## R16

- `tests/unit/test_agent_replay.py`: test_the_stand_in_confirms_its_repair_on_a_newer_file (2 cases): passed
- `tests/unit/test_agent_replay.py`: test_at_any_other_case_the_stand_in_uses_the_tools_and_hands_over: passed
- `tests/unit/test_agent_report.py`: test_the_tool_and_the_api_accept_and_refuse_the_same_reports: passed
- `tests/unit/test_agent_report.py`: test_the_agent_cannot_say_that_its_own_evidence_is_verified: passed
- `tests/unit/test_agent_report.py`: test_a_refused_report_can_be_corrected_and_then_every_tool_refuses: passed
- `tests/unit/test_agent_server.py`: test_the_proposal_names_the_tool_without_the_prefix (3 cases): passed
- `tests/unit/test_judge.py`: test_each_outcome (11 cases): passed
- `tests/unit/test_saving.py`: test_the_attempt_file_is_what_the_api_reads: passed
- `tests/api/agent-tools.spec.ts`: an MCP client checks, repairs and reports, and the log has it all: passed

## R17

- `tests/unit/test_agent_attempt.py`: test_without_an_approver_no_repair_runs: passed
- `tests/unit/test_agent_attempt.py`: test_the_log_keeps_proposal_approval_and_result_apart: passed
- `tests/unit/test_agent_attempt.py`: test_a_repair_runs_only_after_its_approval_is_saved: passed
- `tests/unit/test_agent_attempt.py`: test_every_repair_changes_the_sensor: passed
- `tests/unit/test_agent_attempt.py`: test_a_renewal_gives_the_sensor_a_new_certificate: passed
- `tests/unit/test_agent_replay.py`: test_time_passes_before_each_counted_call_and_repairs_settle: passed
- `tests/unit/test_agent_replay.py`: test_the_stand_in_confirms_its_repair_on_a_newer_file (2 cases): passed
- `tests/unit/test_agent_replay.py`: test_at_any_other_case_the_stand_in_uses_the_tools_and_hands_over: passed
- `tests/unit/test_agent_replay.py`: test_a_replay_repeats_every_call_and_finds_no_difference: passed
- `tests/unit/test_agent_replay.py`: test_every_other_difference_is_named_with_its_step (8 cases): passed
- `tests/unit/test_agent_server.py`: test_the_tool_list_is_exact (2 cases): passed
- `tests/unit/test_agent_server.py`: test_by_default_there_is_no_approver_and_no_runbook: passed
- `tests/unit/test_saving.py`: test_the_attempt_file_is_what_the_api_reads: passed
- `tests/api/agent-tools.spec.ts`: an MCP client checks, repairs and reports, and the log has it all: passed

## R18

- `tests/unit/test_agent_attempt.py`: test_the_16th_check_is_refused: passed
- `tests/unit/test_agent_attempt.py`: test_the_4th_repair_is_refused_and_does_nothing: passed
- `tests/unit/test_agent_attempt.py`: test_the_4th_search_is_refused_and_searches_use_no_checks: passed
- `tests/unit/test_agent_attempt.py`: test_calls_that_fail_use_up_the_limit_too: passed
- `tests/unit/test_agent_attempt.py`: test_an_unknown_tool_is_refused_and_logged: passed
- `tests/unit/test_agent_replay.py`: test_time_passes_before_each_counted_call_and_repairs_settle: passed
- `tests/unit/test_agent_replay.py`: test_a_call_over_the_limit_does_not_move_the_clock: passed
- `tests/unit/test_agent_replay.py`: test_a_replay_repeats_every_call_and_finds_no_difference: passed
- `tests/unit/test_agent_server.py`: test_the_tool_list_is_exact (2 cases): passed
- `tests/unit/test_agent_server.py`: test_bad_arguments_reach_the_attempt_and_are_counted: passed
- `tests/unit/test_stream.py`: test_every_ending (12 cases): passed
- `tests/api/agent-tools.spec.ts`: an MCP client checks, repairs and reports, and the log has it all: passed
- `tests/api/agent-tools.spec.ts`: with the runbook there is one more tool, and every check works: passed

## R19

- `tests/unit/test_agent_attempt.py`: test_evidence_must_have_been_shown (10 cases): passed
- `tests/unit/test_agent_attempt.py`: test_only_what_this_attempt_was_shown_counts: passed
- `tests/unit/test_agent_readings.py`: test_no_file_source_or_message_can_add_a_line_or_an_id (8 cases): passed
- `tests/unit/test_agent_replay.py`: test_the_stand_in_confirms_its_repair_on_a_newer_file (2 cases): passed
- `tests/unit/test_agent_replay.py`: test_at_any_other_case_the_stand_in_uses_the_tools_and_hands_over: passed
- `tests/unit/test_agent_replay.py`: test_a_replay_repeats_every_call_and_finds_no_difference: passed
- `tests/unit/test_agent_replay.py`: test_every_other_difference_is_named_with_its_step (8 cases): passed
- `tests/unit/test_saving.py`: test_the_attempt_file_is_what_the_api_reads: passed
- `tests/api/agent-tools.spec.ts`: an MCP client checks, repairs and reports, and the log has it all: passed

## R20

- `tests/unit/test_agent_report.py`: test_the_tool_and_the_api_accept_and_refuse_the_same_reports: passed
- `tests/unit/test_agent_report.py`: test_a_refused_report_can_be_corrected_and_then_every_tool_refuses: passed
- `tests/unit/test_judge.py`: test_each_outcome (11 cases): passed

## R21

- `tests/unit/test_judge.py`: test_each_outcome (11 cases): passed

## R22

- `tests/unit/test_agent_readings.py`: test_text_is_shown_on_one_line_without_brackets_and_can_be_read_back (8 cases): passed
- `tests/unit/test_agent_readings.py`: test_no_file_source_or_message_can_add_a_line_or_an_id (8 cases): passed
- `tests/unit/test_agent_readings.py`: test_a_file_with_a_hostile_name_can_be_deleted_as_it_is_shown: passed
- `tests/unit/test_judge.py`: test_each_outcome (11 cases): passed
