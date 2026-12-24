"""Runs slow work in the background, one job at a time."""

from __future__ import annotations

import itertools
import logging
import queue
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)
KEEP = 60  # finished jobs remembered, so a page can still ask how one ended


class Cancelled(Exception):
    """Raised inside a job when the user stopped it."""


@dataclass
class Job:
    """One piece of work and how far it has got."""

    id: int
    title: str
    kind: str = "review"
    status: str = "waiting"  # waiting, running, done, failed or cancelled
    done: int = 0
    total: int = 0
    items: list[dict] = field(default_factory=list)
    result: dict = field(default_factory=dict)
    error: str | None = None
    about: dict = field(default_factory=dict, repr=False)  # whatever the starter needs again
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def finished(self) -> bool:
        return self.status in ("done", "failed", "cancelled")

    def step(self, done: int, total: int, item: dict | None = None) -> None:
        """Reports progress. Also the point where a cancelled job stops."""
        if self._stop.is_set():
            raise Cancelled
        if item is not None:
            self.items.append(item)
        self.done, self.total = done, total

    def to_dict(self, start: int = 0) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "kind": self.kind,
            "status": self.status,
            "done": self.done,
            "total": self.total,
            "items": self.items[start:],
            "result": self.result,
            "error": self.error,
        }


class Jobs:
    """A queue of jobs with one worker, so reviews never fight over the processor."""

    def __init__(self, expected_errors: tuple[type[Exception], ...] = ()):
        self._expected = expected_errors
        self._ids = itertools.count(1)
        self._jobs: OrderedDict[int, Job] = OrderedDict()
        self._queue: queue.Queue[tuple[Job, Callable[[Job], dict | None]]] = queue.Queue()
        self._lock = threading.Lock()
        threading.Thread(target=self._work, daemon=True, name="jobs").start()

    def start(self, title: str, work: Callable[[Job], dict | None], kind: str = "review") -> Job:
        job = Job(next(self._ids), title, kind)
        with self._lock:
            self._jobs[job.id] = job
            finished = [j for j in self._jobs.values() if j.finished]
            for old in finished[: max(0, len(finished) - KEEP)]:
                del self._jobs[old.id]
        self._queue.put((job, work))
        return job

    def get(self, job_id: int) -> Job | None:
        return self._jobs.get(job_id)

    def active(self) -> list[Job]:
        with self._lock:
            return [job for job in self._jobs.values() if not job.finished]

    def cancel(self, job_id: int) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.finished:
                return False
            job._stop.set()
            if job.status == "waiting":
                job.status = "cancelled"  # nothing to wait for: it never started
            return True

    def _work(self) -> None:
        while True:
            job, work = self._queue.get()
            with self._lock:
                if job.finished:  # stopped while it was waiting
                    continue
                job.status = "running"
            try:
                job.result = work(job) or {}
                job.status = "done"
            except Cancelled:
                job.status = "cancelled"
            except self._expected as error:
                job.error = str(error)
                job.status = "failed"
            except Exception:
                log.exception("Job %s failed", job.title)
                job.error = (
                    "Something went wrong. The details are in app.log, in the app's data folder."
                )
                job.status = "failed"
