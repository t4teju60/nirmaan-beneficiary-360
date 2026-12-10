# Matching quality report

Generated 2026-12-09 12:32 by `python -m datagen.evaluate` on `datagen/out` (3000 synthetic people, 4850 portal rows, timeline as of 2025-06-30). Loaded through the real spreadsheet pipeline in 15.5s.

**Quality gate: PASS**

## Targets (plan 12.8)

| Metric | Target | Actual | |
|---|---|---|---|
| Auto-link pairwise precision | >= 0.99 | 0.9994 | PASS |
| Recall, auto + review queue | >= 0.92 | 0.9727 | PASS |
| Sibling / twin auto-merges | 0 | 0 | PASS |
| Review queue size (% of records) | < 12.0% | 8.7% (416) | PASS |
| Next-stage suggestion precision | >= 0.9 | 0.948 | PASS |
| Next-stage suggestion recall | >= 0.9 | 0.981 | PASS |

## Pairwise linkage

| | Precision | Recall | F1 | True pairs found | Predicted pairs | True pairs |
|---|---|---|---|---|---|---|
| (a) Auto-links only | 0.9994 | 0.7986 | 0.8878 | 1757 | 1758 | 2200 |
| (b) Auto + confirmed review queue | 0.9991 | 0.9727 | 0.9857 | 2140 | 2142 | 2200 |

(b) assumes a reviewer confirms every queued pair that is truly the same person and rejects the rest.

## False merges (auto-links joining different people), by trap type

| Trap | Person pairs wrongly merged |
|---|---|
| sibling | 0 |
| twin | 0 |
| same_name | 0 |
| other | 1 |

## Review queue

- Pending candidates: **416** (8.7% of 4802 staged records)
- Share of queued pairs that are truly the same person: **64.9%**

## Records and masters

- Staged source records: 4802 (4800 with a true person; the rest are junk rows that passed validation)
- Master beneficiaries: 3303 (true people loaded: 2999)
- Match status: auto_linked 1491, new_master 2958, pending_review 353
- People still split after review, by planted tag: duplicate_in_portal 3, married_name_change 3, no_contact_overlap 9, people_split 42, phone_changed 4

## Next-stage suggestions

Ground-truth eligible (person, program) pairs: 792.

| | Open suggestions | Precision | Recall | False positives |
|---|---|---|---|---|
| Before review (auto-links only) | 1075 | 0.724 | 0.982 | 297 |
| After the review queue is resolved | 820 | 0.948 | 0.981 | 43 |

Before review, false positives are people whose records still sit in two masters awaiting review (e.g. the school master is suggested for skilling while the skills record is a separate master). The review queue was resolved by an oracle reviewer through the real merge code: {'different': 146, 'same': 260}.

## Configuration used

- Thresholds: auto >= 9.0, review >= 5.5, cluster conflict < 0.0
- Weights: `aadhaar_equal` +10, `aadhaar_conflict` -8, `email_equal` +5, `phone_equal` +3, `portal_id_equal` +8, `name_ge_095` +4, `name_085_095` +2.5, `name_070_085` +1, `name_lt_070` -2, `name_initials` +2, `dob_exact` +4, `dob_day_month_swapped` +2.5, `dob_year_typo` +2, `dob_same_year` +1, `dob_year_within_1` +0.5, `dob_conflict` -3, `age_consistent` +0.5, `age_conflict` -3, `guardian_ge_085` +2.5, `guardian_conflict` -1, `gender_equal` +0.5, `gender_conflict` -3, `village_equal` +1.5, `village_fuzzy` +1, `district_equal` +1, `district_conflict` -0.5, `implausible_timeline` -5, `sibling_guard` -6, `twin_guard` -10
