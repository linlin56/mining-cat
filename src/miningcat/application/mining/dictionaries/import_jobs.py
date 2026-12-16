import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from miningcat.application.mining import frequency
from miningcat.application.mining.dictionaries.importer import Progress, import_dictionary


def import_list_or_dictionary(path: Path, language: str, progress: Progress, filename: str) -> dict:
    """Imports a file: a frequency list (no terms nor characters) joins the lists the recommendations combine."""
    dictionary = import_dictionary(path, language, progress, filename)
    if not dictionary["term_count"] and not dictionary["kanji_count"]:
        frequency.add_list(dictionary["language"], dictionary["id"])
    return dictionary


class ImportJobs:
    """Dictionary imports running in the background, followed by the settings page."""

    def __init__(self):
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def start(self, path: Path, language: str, filename: str) -> str:
        """Imports the file (deleted afterwards) in a thread. Returns the id of the job."""

        def work(progress: Progress) -> dict:
            try:
                return import_list_or_dictionary(path, language, progress, filename)
            finally:
                path.unlink(missing_ok=True)

        return self.run(filename, work)

    def run(self, filename: str, work: Callable[[Progress], dict]) -> str:
        """Runs `work(progress)` in a thread, the job ending with the dictionary it returns. Returns the job's id."""
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._jobs[job_id] = {
                "id": job_id,
                "filename": filename,
                "progress": 0.0,
                "message": "Starting…",
                "done": False,
                "error": None,
                "dictionary": None,
            }
        threading.Thread(target=self._run, args=(job_id, work), daemon=True, name=f"dict-import-{job_id}").start()
        return job_id

    def status(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def _update(self, job_id: str, **values) -> None:
        with self._lock:
            self._jobs[job_id].update(**values)

    def _run(self, job_id: str, work: Callable[[Progress], dict]) -> None:
        try:
            result = work(lambda fraction, message: self._update(job_id, progress=round(fraction, 3), message=message))
            self._update(job_id, done=True, progress=1.0, message="Imported", dictionary=result)
        except Exception as exc:
            self._update(job_id, done=True, error=str(exc), message="Failed")


import_jobs = ImportJobs()


def start_import(path: Path, language: str, filename: str) -> str:
    return import_jobs.start(path, language, filename)


def job_status(job_id: str) -> dict | None:
    return import_jobs.status(job_id)
