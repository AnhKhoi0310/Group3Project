# Saved analysis lifecycle

How ReviewLens names, reopens, renames, copies and deletes saved analyses (Sprint 3, S3-001 to S3-005). Read this before changing what an analysis owns.

## What an analysis is

An analysis is an `AnalysisTarget` row. It owns:

| Data | Table | Linked by |
|---|---|---|
| Name, source URL, platform, owner | `analysis_targets` | `owner_id` (the verified user) |
| Saved reviews | `reviews` | `target_id`, `ON DELETE CASCADE` |
| Collection history | `ingestion_attempts` | `target_id`, `ON DELETE CASCADE` |
| Q&A history (S3-006) | `qa_exchanges` | `target_id`, `ON DELETE CASCADE` |

Every endpoint below loads the analysis with `WHERE id = :id AND owner_id = :uid` first. An analysis that doesn't exist and one owned by someone else both return the same 404, and nothing is changed.

## Endpoints

| Story | Endpoint | Behavior |
|---|---|---|
| S3-001 | `POST /api/targets`, `GET /api/targets` | Create with a name; list the user's analyses newest first. The sidebar shows this list. |
| S3-002 | `PATCH /api/targets/{id}/name` | Changes the display name only. Other fields in the body, such as `source_url`, are ignored. Name: trimmed, 1 to 255 characters. |
| S3-003 | `POST /api/targets/{id}/copy` | Save As: creates a new analysis with the given name (see below). Returns 201 and the copy. |
| S3-004 | `GET /api/targets/{id}` and its `/reviews`, `/summary`, `/ingestions/latest` | Reopening reads everything from the database, so a later session sees the same state. |
| S3-005 | `DELETE /api/targets/{id}` | Deletes the analysis. Returns 204. |

## Save As (S3-003)

The copy is a new `AnalysisTarget` with its own id, the same owner, source URL and platform, and the new name. In the same transaction it gets:

- a copy of every saved review, including source review IDs, photos and dates
- a copy of every ingestion attempt, so its status and summary match the original

**Q&A history (`qa_exchanges`) is not copied.** The copy starts with an empty conversation. This keeps "what was asked about which analysis" unambiguous.

After Save As the two analyses share nothing. Renaming, deleting or collecting reviews for one never changes the other. If anything fails part-way, the transaction rolls back and no partial copy is left.

## Deletion (S3-005)

Deletion is a **hard delete with database cascade**. Deleting an `analysis_targets` row makes MySQL delete its `reviews`, `ingestion_attempts` and `qa_exchanges` rows (`ON DELETE CASCADE`). Nothing is kept after delete, and there is no undo.

The UI asks the user to type the analysis name before the Delete button is enabled.

**When adding a table that belongs to an analysis,** give its `target_id` foreign key `ondelete="CASCADE"`, as `qa_exchanges` does, so deleting an analysis still removes everything it owns. Then decide whether Save As copies it, and update this page.

## Tests

| Story | Tests |
|---|---|
| S3-002 | `backend/tests/test_s3_002_rename.py`, `frontend/src/components/AnalysisName.test.tsx` |
| S3-003, S3-004, S3-005 | `backend/tests/test_s3_003_005_lifecycle.py` |
| S3-001, S3-003, S3-004, S3-005 (UI) | `frontend/src/components/AnalysisLifecycle.test.tsx` |

Search a story ID, for example `S3-005`, to find its tests.
