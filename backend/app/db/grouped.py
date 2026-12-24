"""Saves of different visitors that go to the database together.

The database is far away: one save takes about a second, nearly all of it travelling. Visitors who arrive together
used to wait for each other's saves (docs/91). `Grouped` lets everything that waits travel as one save."""
import asyncio
import contextlib

GROUP = 200  # the most saved in one go


class Grouped:
    """`await grouped(item)` returns once the item is saved, or raises why it could not be. `save(*items)` saves
    several in one transaction. `place()` is entered before each group, and only then the group is taken, so
    everything that arrived while waiting goes along."""

    def __init__(self, save, place=contextlib.nullcontext):
        self._save, self._place = save, place
        self._waiting: list = []
        self._worker: asyncio.Task | None = None

    async def __call__(self, item) -> None:
        loop = asyncio.get_running_loop()
        if self._worker is None or self._worker.done() or self._worker.get_loop() is not loop:
            self._waiting = []  # left by an event loop that is gone
            self._worker = loop.create_task(self._work())
        saved = loop.create_future()
        self._waiting.append((item, saved))
        await saved

    async def _work(self) -> None:
        while self._waiting:
            async with self._place():
                group, self._waiting[:] = self._waiting[:GROUP], self._waiting[GROUP:]
                try:
                    await self._save(*(item for item, _ in group))
                    results = [None] * len(group)
                except Exception:
                    results = [await self._alone(item) for item, _ in group]  # one bad item must not cost the others
            for (_, saved), error in zip(group, results):
                if saved.done():
                    continue  # nobody waits for it any more
                if error is None:
                    saved.set_result(None)
                else:
                    saved.set_exception(error)

    async def _alone(self, item) -> Exception | None:
        try:
            await self._save(item)
        except Exception as error:
            return error
        return None
