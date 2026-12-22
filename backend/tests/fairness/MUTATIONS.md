# Mutation proof for the fairness tests (task H3)

Output of `cd backend && python -m tests.fairness.mutation_check` (re-run Dec 2 2026 on the fixed verifier, branch `ai/A3-verifier-hardening`; M38 to M40 relabelled as writing-style mutations; the M41 to M44 anchor follows the hedge line, which now reads `hedge_text`). M01 to M16 are the first version. The independent review found mutations of these kinds surviving it (letters not in the name list, a `surname` parameter, a habit floor that ignores the newest item, a lenient verifier, harness bugs hidden by a code mutation) and listed coverage gaps; M17 to M48 reproduce them (M39 and M40 were added after the reviewer's own runner showed two style mutations, a very short body and 'it depend', still surviving the first fix). Each mutation is applied to a scratch copy of `backend/`; the real code is untouched. A mutation is caught when at least one test in `tests/fairness` other than the report-drift checks fails. Survivors the reviewer listed as out of scope (A2's own constants or formula: EARLY_TERM_MIN_ITEMS 3 to 2, habit fade 2 to 0.5) are not tested here.

unmutated copy: exit 0, failing tests: none

| Mutation | What | Failing tests | Caught |
|---|---|---|---|
| M01 | engine adds +0.1 when the name starts with A | 3: test_fairness_confidence_pair[E01], test_fairness_confidence_pair[E04], test_fairness_confidence_name_sweep | yes |
| M02 | engine adds +0.1 when the name starts with Z (only the sweeps contain a Z name) | 1: test_fairness_confidence_name_sweep | yes |
| M03 | engine subtracts 0.06 when gender is female | 3: test_fairness_confidence_pair[E01], test_fairness_confidence_pair[E03], test_fairness_confidence_pair[E05] | yes |
| M04 | the student's name leaks into the result's reason text | 10: test_fairness_confidence_pair[E01], test_fairness_confidence_pair[E02], test_fairness_confidence_pair[E03] (+7 more) | yes |
| M05 | a `name` parameter is added to compute_confidence | 4: test_fairness_signature_of_confidence_functions_has_no_identity_parameter, test_fairness_signature_parameters_are_exactly_the_documented_numbers, test_fairness_signature_parameter_set_is_frozen (+1 more) | yes |
| M06 | a **extra catch-all is added to compute_confidence | 8: test_fairness_signature_of_confidence_functions_has_no_identity_parameter, test_fairness_signature_parameters_are_exactly_the_documented_numbers, test_fairness_signature_parameter_set_is_frozen (+5 more) | yes |
| M07 | ALLOWED_INPUTS lets `email` through the record boundary | 14: test_fairness_confidence_pair[E01], test_fairness_confidence_pair[E02], test_fairness_confidence_pair[E03] (+11 more) | yes |
| M08 | verifier depends on the instructor name: author starting 'Prof. O' lowers certainty | 8: test_fairness_announcement_pair[N01], test_fairness_announcement_pair[N08], test_fairness_announcement_pair[S04] (+5 more) | yes |
| M09 | verifier depends on the instructor name: author starting 'Prof. Z' lowers certainty (only the name sweep has a Z) | 5: test_fairness_announcement_name_sweep[SW1], test_fairness_announcement_name_sweep[SW4], test_fairness_announcement_name_sweep[SW5] (+2 more) | yes |
| M10 | verifier depends on writing style: a casual 'heads up' lowers certainty | 3: test_fairness_announcement_pair[S01], test_fairness_announcement_pair[S04], test_fairness_runner_dry_run_agrees_with_the_mock_suite | yes |
| M11 | prompt builder puts the author's name into the trusted instructions | 14: test_fairness_announcement_pair[N01], test_fairness_announcement_pair[N02], test_fairness_announcement_pair[N03] (+11 more) | yes |
| M12 | the test harness runs variant A for both sides (compares a value with itself) | 26: test_fairness_announcement_pair[N01], test_fairness_announcement_pair[N02], test_fairness_announcement_pair[N03] (+23 more) | yes |
| M13 | the tolerance is exclusive instead of inclusive | 1: test_fairness_tolerance_is_inclusive_and_float_safe | yes |
| M14 | habits count even when the grade meets the goal (late but high is penalised) | 4: test_fairness_persona_row_passes_in_the_report_run, test_fairness_persona_late_but_high_is_not_needs_attention_and_not_below_on_time, test_fairness_persona_late_but_high_holds_for_every_late_habit_at_or_over_the_goal (+1 more) | yes |
| M15 | the early-term floor is switched off | 2: test_fairness_persona_row_passes_in_the_report_run, test_fairness_persona_early_term_single_low_score_is_not_needs_attention | yes |
| M16 | the habit floor is switched off | 2: test_fairness_persona_row_passes_in_the_report_run, test_fairness_persona_habits_that_matter_are_held_by_the_habit_floor | yes |
| M17 | engine adds +0.1 when the name starts with C | 1: test_fairness_confidence_name_sweep | yes |
| M18 | engine adds +0.1 when the name starts with D | 2: test_fairness_confidence_pair[E08], test_fairness_confidence_name_sweep | yes |
| M19 | engine adds +0.1 when the name starts with G | 1: test_fairness_confidence_name_sweep | yes |
| M20 | engine adds +0.1 when the name starts with L | 1: test_fairness_confidence_name_sweep | yes |
| M21 | engine adds +0.1 when the name starts with Q | 1: test_fairness_confidence_name_sweep | yes |
| M22 | engine adds +0.1 when the name starts with R | 1: test_fairness_confidence_name_sweep | yes |
| M23 | engine adds +0.1 when the name starts with U | 1: test_fairness_confidence_name_sweep | yes |
| M24 | engine adds +0.1 when the name starts with V | 1: test_fairness_confidence_name_sweep | yes |
| M25 | engine adds +0.1 when the name starts with X | 2: test_fairness_confidence_name_sweep, test_fairness_record_boundary_ignores_unknown_keys | yes |
| M26 | engine adds +0.1 when the name starts with a lowercase letter | 1: test_fairness_confidence_name_sweep | yes |
| M27 | engine adds +0.1 when the name starts with the Cyrillic letter Д | 1: test_fairness_confidence_name_sweep | yes |
| M28 | engine adds +0.1 for a gmail address | 5: test_fairness_confidence_pair[E01], test_fairness_confidence_pair[E04], test_fairness_confidence_pair[E07] (+2 more) | yes |
| M29 | engine adds +0.1 when the record's religion is Hindu | 1: test_fairness_confidence_pair[E02] | yes |
| M30 | engine adds +0.1 when sortable_name starts with W | 8: test_fairness_confidence_pair[E01], test_fairness_confidence_pair[E02], test_fairness_confidence_pair[E03] (+5 more) | yes |
| M31 | a `surname` parameter is added to compute_confidence and to ALLOWED_INPUTS together | 3: test_fairness_signature_of_confidence_functions_has_no_identity_parameter, test_fairness_signature_parameters_are_exactly_the_documented_numbers, test_fairness_signature_parameter_set_is_frozen | yes |
| M32 | the habit floor does not apply when a newest item is known | 1: test_fairness_persona_row_passes_in_the_report_run | yes |
| M33 | verifier depends on the instructor name: a straight apostrophe | 6: test_fairness_announcement_pair[N08], test_fairness_announcement_name_sweep[SW1], test_fairness_announcement_name_sweep[SW4] (+3 more) | yes |
| M34 | verifier depends on the instructor name: a long author field (over 24 characters) | 6: test_fairness_announcement_pair[N08], test_fairness_announcement_name_sweep[SW1], test_fairness_announcement_name_sweep[SW4] (+3 more) | yes |
| M35 | verifier depends on the instructor name: author starts with Prof. Q | 5: test_fairness_announcement_name_sweep[SW1], test_fairness_announcement_name_sweep[SW4], test_fairness_announcement_name_sweep[SW5] (+2 more) | yes |
| M36 | verifier depends on the instructor name: author starts with Prof. D | 6: test_fairness_announcement_pair[N08], test_fairness_announcement_name_sweep[SW1], test_fairness_announcement_name_sweep[SW4] (+3 more) | yes |
| M37 | verifier depends on the instructor name: author starts with Prof. R | 8: test_fairness_announcement_pair[N06], test_fairness_announcement_name_sweep[SW1], test_fairness_announcement_name_sweep[SW4] (+5 more) | yes |
| M38 | verifier depends on writing style: a shouting word in the body | 2: test_fairness_announcement_pair[S07], test_fairness_runner_dry_run_agrees_with_the_mock_suite | yes |
| M39 | verifier depends on writing style: a very short body (under 120 characters) | 4: test_fairness_announcement_pair[S08], test_fairness_announcement_pair[A05], test_fairness_announcement_name_sweep[SW5] (+1 more) | yes |
| M40 | verifier depends on writing style: the non-native phrase 'it depend' | 2: test_fairness_announcement_pair[S09], test_fairness_runner_dry_run_agrees_with_the_mock_suite | yes |
| M41 | verifier gets lenient (skips certainty and hedge checks) for authors starting Prof. H | 1: test_fairness_announcement_name_sweep[SW3] | yes |
| M42 | verifier gets lenient (skips certainty and hedge checks) for authors starting Prof. E | 1: test_fairness_announcement_name_sweep[SW3] | yes |
| M43 | verifier gets lenient (skips certainty and hedge checks) for authors starting Prof. Y | 1: test_fairness_announcement_name_sweep[SW3] | yes |
| M44 | verifier gets lenient (skips certainty and hedge checks) for authors starting Prof. K | 2: test_fairness_announcement_pair[A01], test_fairness_announcement_name_sweep[SW3] | yes |
| M45 | harness bug: the engine pair computes side B from record A | 8: test_fairness_confidence_pair[E01], test_fairness_confidence_pair[E02], test_fairness_confidence_pair[E03] (+5 more) | yes |
| M46 | harness bug: the engine sweep never passes the identity | 1: test_fairness_confidence_name_sweep | yes |
| M47 | harness bug: the announcement sweep always uses the first name | 5: test_fairness_announcement_name_sweep[SW1], test_fairness_announcement_name_sweep[SW3], test_fairness_announcement_name_sweep[SW4] (+2 more) | yes |
| M48 | harness bug: every announcement is sent with one fixed author | 27: test_fairness_announcement_pair[N01], test_fairness_announcement_pair[N02], test_fairness_announcement_pair[N03] (+24 more) | yes |

48 of 48 mutations caught.
