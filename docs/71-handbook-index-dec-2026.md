# Handbook vector index: no re-embedding at start-up (Dec 2026)

## What was wrong

- `backend/data/handbook/` changed on 2 Dec 2026 (the application link became https://admission.sru.edu.in/), but the
  committed vector index (`backend/chroma_data/chroma.sqlite3`) and its fingerprint (`handbook.sha256`) were not rebuilt.
- Each start on Render found that the fingerprint did not match and re-embedded the handbook with Gemini. Render's disk
  is ephemeral, so the new index and fingerprint were lost at the next restart or deploy, and the next start paid again.
- Until each refresh finished, three indexed chunks still carried the old link.
- The committed index was built before chunks carried `source_file` / `source_version`, so start-up could not tell
  which handbook text it held.

## What changed

- **Index rebuilt and committed.** Every handbook chunk now carries `source_kind=handbook`, `source_file` and
  `source_version` (the file's content hash). The 187 FAQ chunks are unchanged. One chunk that the start-up fee
  clean-up would delete anyway was removed. Total: 339 chunks, all with vectors, and none with the old link.
- **Start-up asks the index first** (`app/services/auto_seed.py`):
  - When the fingerprint is stale or missing, `handbook_index_problem()` checks that every registered handbook file
    has chunks at its current version, and that no legacy chunk with its title remains.
  - If the index is current, the fingerprint is rewritten and nothing is embedded.
  - Only a real difference triggers `ingest_handbook()`.
- **CI catches the next drift.** `tests/test_handbook_index_current.py` fails when:
  - a handbook file changes without a re-index;
  - the fingerprint is stale;
  - a chunk carries the old link;
  - a chunk lacks a vector;
  - the committed index still holds anything the start-up fee clean-up would remove.

## After editing a handbook file

From `backend/`, with a Gemini key (`GEMINI_API_KEY`) and a PostgreSQL database with the migrations applied
(`DATABASE_URL`; a local throwaway database is fine, because only the vector index is committed):

```bash
alembic upgrade head
python scripts/rebuild_handbook_index.py
python -m pytest tests/test_handbook_index_current.py
git add chroma_data/chroma.sqlite3 chroma_data/handbook.sha256
```

The script re-embeds only files whose current version is missing from the index. It then applies the start-up fee
clean-up and checks the result. Embedding the whole handbook (about 150 chunks) costs a fraction of a cent.

### Without a key on your computer (23 Dec 2026)

The key stays in GitHub. Push the branch with the handbook change, then start **Actions → Live eval → Run workflow** on that branch
with the option `handbook-index`. The job prints the new vectors (`VECTOR` lines: numbers and a checksum of public handbook text, no
key). Save the job log and rebuild from it:

```bash
python scripts/rebuild_handbook_index.py --vectors job.log
```

A passage without a recorded vector stops the script, and nothing is sent to Google.

### The committed file must hold every vector on its own (13 Dec 2026)

Only `chroma.sqlite3` and `handbook.sha256` are committed. The vector segment folders that Chroma writes next to
them (folders named like `0325...-b4e0-...`) stay local (`.gitignore`). Once Chroma has moved vectors from the file
into those folders, a fresh checkout cannot find them: the 13 Dec re-index passed every test locally but failed in CI
with `Error finding id`, and on Render the vector search would have failed the same way.

So the script now also opens a copy of `chroma.sqlite3` alone, as a fresh checkout has it. If any vector is missing, it
rewrites the file as a clean copy of every collection (same ids, texts, metadata, vectors and settings; written with
Chroma's purge switched off, then switched back on) and checks again. `tests/test_handbook_index_current.py` now copies
only the committed files, so a local run fails the same way CI does; `tests/test_rebuild_index_self_contained.py`
covers the check and the clean copy. Discard the local segment folders' changes as before; never commit them.

## Open content question (for the Admissions Office)

`09_verified_sru_facts.md` (hostel section) lists a ₹5,000 caution deposit and a ₹5,000 laundry fee. The 2027-28 fee
circular (`app/sru_agent/fee_policy_2027_28.json`) lists only the electricity deposit, and the quick answer says the
circular does not list a caution deposit or laundry fee. The start-up fee clean-up keeps that hostel chunk out of the
vector index (marker "aution deposit"), but the file itself is unchanged and keyword search can still find it. Ask
the Admissions Office which is right, then edit the handbook and re-index.
