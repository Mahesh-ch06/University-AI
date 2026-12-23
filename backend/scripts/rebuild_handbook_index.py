"""Bring the committed vector index up to date after editing backend/data/handbook/ (Dec 2026).

Does what the server does at start-up, once, on the repository's index, so production starts with nothing to embed:
  1. re-embeds every handbook file whose current version is not in the index (old chunks are retired);
  2. removes chunks the start-up fee clean-up would remove (retired fee policy);
  3. checks the result the way tests/test_handbook_index_current.py does;
  4. checks that chroma.sqlite3 holds every vector on its own. Only that file is committed; once Chroma has moved
     vectors into its segment folders (which stay local), a fresh checkout cannot find them ("Error finding id") and
     the vector search fails in CI and on Render. If so, the file is rewritten as a clean copy of every collection.

Needs a Gemini key (GEMINI_API_KEY) and a PostgreSQL database with the migrations applied (DATABASE_URL); a local
throwaway database is fine: only the vector index is committed. Usage, from backend/:
    alembic upgrade head
    python scripts/rebuild_handbook_index.py
    git add chroma_data/chroma.sqlite3 chroma_data/handbook.sha256

When only GitHub holds the key: run the "Live model eval" workflow with subset "handbook-index". It runs this script
with --print-vectors, which writes each new vector to the job log (vectors of the public handbook text, nothing else).
Then, with that log saved to a file and no key at all, from backend/:
    python scripts/rebuild_handbook_index.py --vectors job.log
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import os
import re
import shutil
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SQLITE = "chroma.sqlite3"
_SEGMENT_DIR = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def sqlite_alone_problem(sqlite_path: Path) -> str | None:
    """Open a copy of chroma.sqlite3 without its segment folders, as a fresh checkout has it. None if every chunk of
    every collection has its vector, else what is wrong."""
    import chromadb
    from chromadb.errors import ChromaError

    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy2(sqlite_path, Path(tmp) / SQLITE)
        client = chromadb.PersistentClient(path=tmp)
        for col in client.list_collections():
            name = getattr(col, "name", col)
            try:
                vectors = client.get_collection(name).get(include=["embeddings"])["embeddings"]
            except ChromaError as exc:  # InternalError("... Error finding id") for a missing vector
                return f"{name}: {exc}"
            if any(v is None or not len(v) for v in vectors):
                return f"{name}: chunks without a vector"
    return None


def _set_auto_purge(sqlite_path: Path, on: bool) -> None:
    """Chroma's own switch (embeddings_queue_config) for deleting queued vectors once they are in a segment folder."""
    import json
    import sqlite3

    db = sqlite3.connect(sqlite_path)
    try:
        (raw,) = db.execute("SELECT config_json_str FROM embeddings_queue_config WHERE id = 1").fetchone()
        config = json.loads(raw)
        config["automatically_purge"] = on
        db.execute("UPDATE embeddings_queue_config SET config_json_str = ? WHERE id = 1", (json.dumps(config),))
        db.commit()
    finally:
        db.close()


def make_self_contained(index_dir: Path) -> str | None:
    """Rewrite index_dir/chroma.sqlite3 as a clean copy of every collection (same ids, texts, metadata, vectors and
    settings), so the file alone holds every vector. Returns None when done, else why it was left unchanged.

    The copy is written with Chroma's purge switched off, so a collection above Chroma's sync threshold (1,000) keeps
    its vectors in the file too; the switch is turned back on in the finished file, so the server runs with Chroma's
    usual setting and the vectors already in the file stay there."""
    import chromadb
    from chromadb.api.shared_system_client import SharedSystemClient

    from scripts.repair_vector_index import rebuild

    clean = Path(tempfile.mkdtemp(prefix="chroma_clean_"))
    out = clean / "index"
    try:
        chromadb.PersistentClient(path=str(out)).heartbeat()       # creates the file and Chroma's tables
        _set_auto_purge(out / SQLITE, False)
        SharedSystemClient.clear_system_cache()                     # the next clients read the switch afresh
        rebuild(chromadb.PersistentClient(path=str(index_dir)), str(out))
        staged = index_dir / (SQLITE + ".new")
        shutil.copy2(out / SQLITE, staged)
        _set_auto_purge(staged, True)
        problem = sqlite_alone_problem(staged)
        if problem:
            staged.unlink()
            return f"the clean copy is not self-contained either ({problem})"
        # rename, not copy: a client still open on the old file keeps its own inode and cannot corrupt the new one
        os.replace(staged, index_dir / SQLITE)
        # the old segment folders belong to the old file's segments; Chroma rebuilds the new ones from the file
        for child in index_dir.iterdir():
            if child.is_dir() and _SEGMENT_DIR.match(child.name):
                shutil.rmtree(child)
        return None
    finally:
        shutil.rmtree(clean, ignore_errors=True)


_PIECE = 3900           # characters of one vector on one log line; longer lines are cut by log viewers
_VECTOR = re.compile(r"\bVECTOR ([0-9a-f]{64}) (\d+)/(\d+) ([A-Za-z0-9+/=]+)")


def vector_lines(text: str, vector: list[float]) -> list[str]:
    """One vector as log lines: the text's hash and the numbers as Chroma keeps them (32-bit)."""
    packed = base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode()
    pieces = [packed[i:i + _PIECE] for i in range(0, len(packed), _PIECE)]
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return [f"VECTOR {key} {i}/{len(pieces)} {piece}" for i, piece in enumerate(pieces, 1)]


def read_vectors(log: str) -> dict[str, list[float]]:
    """The vectors in a saved job log. One that is not whole is left out."""
    parts: dict[str, dict[int, str]] = {}
    totals: dict[str, int] = {}
    for key, i, total, piece in _VECTOR.findall(log):
        parts.setdefault(key, {})[int(i)] = piece
        totals[key] = int(total)
    whole = {}
    for key, found in parts.items():
        if set(found) == set(range(1, totals[key] + 1)):
            raw = base64.b64decode("".join(found[i] for i in sorted(found)))
            whole[key] = list(struct.unpack(f"<{len(raw) // 4}f", raw))
    return whole


def use_recorded(vectors: dict[str, list[float]]) -> None:
    """Embed handbook text from recorded vectors only; a text without one stops the rebuild instead of calling Gemini."""
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    async def embed(self, texts):
        return [vectors[hashlib.sha256(text.encode("utf-8")).hexdigest()] for text in texts]

    GeminiEmbeddingProvider.embed = embed


def print_vectors() -> None:
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    original = GeminiEmbeddingProvider.embed

    async def embed(self, texts):
        made = await original(self, texts)
        for text, vector in zip(texts, made, strict=True):
            print("\n".join(vector_lines(text, vector)), flush=True)
        return made

    GeminiEmbeddingProvider.embed = embed


async def main(argv: list[str] | None = None) -> int:
    options = argparse.ArgumentParser(description="Bring the committed handbook index up to date.")
    options.add_argument("--print-vectors", action="store_true", help="also write each new vector to the output")
    options.add_argument("--vectors", type=Path, help="take the vectors from this saved output; no key is used")
    args = options.parse_args(argv or [])
    if args.vectors:
        os.environ["GEMINI_API_KEY"] = "recorded-vectors-only"       # before the settings are read; never sent anywhere
        use_recorded(read_vectors(args.vectors.read_text(encoding="utf-8", errors="replace")))
    elif args.print_vectors:
        print_vectors()

    from app.config import settings
    from app.db.chroma import get_chroma_client, persist_dir, run_chroma
    from app.services import auto_seed
    from app.services.rag_service import COLLECTION_NAME

    print(f"Index: {persist_dir()}")
    refreshed = await auto_seed.refresh_handbook_if_changed()
    print("Handbook re-embedded." if refreshed else "Handbook already current in the index (or re-index failed: see log).")
    removed = await auto_seed.retire_obsolete_fee_knowledge()
    print(f"Obsolete fee chunks removed: {removed}")

    collection = await run_chroma(get_chroma_client().get_collection, COLLECTION_NAME)
    problem = await run_chroma(auto_seed.handbook_index_problem, collection, settings.DATA_DIR / "handbook")
    marker = auto_seed._fingerprint_file()
    marker_ok = marker.exists() and marker.read_text(encoding="utf-8").strip() == \
        auto_seed._handbook_fingerprint(settings.DATA_DIR / "handbook")
    if problem or not marker_ok:
        print(f"NOT current: {problem or ''} (fingerprint ok={marker_ok})")
        return 1
    chunks = await run_chroma(collection.count)

    index_dir = Path(persist_dir())
    alone = sqlite_alone_problem(index_dir / SQLITE)
    if alone:
        print(f"{SQLITE} does not hold every vector on its own ({alone}); writing a clean copy.")
        failed = make_self_contained(index_dir)
        alone = failed or sqlite_alone_problem(index_dir / SQLITE)
        if alone:
            print(f"NOT self-contained: {alone}. See scripts/repair_vector_index.py --rebuild-to.")
            return 1
    print(f"OK: {chunks} chunks; commit chroma_data/chroma.sqlite3 and handbook.sha256")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
