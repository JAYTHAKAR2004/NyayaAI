"""Lightweight thread-safe operational telemetry for M2-04 document processing.

Strictly tracks anonymous counters and latency summaries only — never filenames,
document contents, user emails, storage keys, nonces, or encryption keys.
"""

from __future__ import annotations

import threading


class DocumentObservability:
    """In-process thread-safe metrics container exposed per FastAPI app instance."""

    def __init__(self) -> None:
        self._mu = threading.Lock()
        self.jobs_succeeded: int = 0
        self.jobs_failed: int = 0
        self.jobs_retried: int = 0
        self.storage_publish_failures: int = 0
        self.admission_rejections: int = 0
        self.parser_timeouts: int = 0
        self.ocr_timeouts: int = 0
        self.total_job_latency_ms: float = 0.0
        self.total_ocr_latency_ms: float = 0.0
        self.ocr_invocations: int = 0
        self.is_leader: bool = False

    def record_job_succeeded(self, latency_ms: float) -> None:
        with self._mu:
            self.jobs_succeeded += 1
            self.total_job_latency_ms += max(0.0, latency_ms)

    def record_job_failed(self, latency_ms: float) -> None:
        with self._mu:
            self.jobs_failed += 1
            self.total_job_latency_ms += max(0.0, latency_ms)

    def record_job_retried(self) -> None:
        with self._mu:
            self.jobs_retried += 1

    def record_storage_publish_failure(self) -> None:
        with self._mu:
            self.storage_publish_failures += 1

    def record_admission_rejection(self) -> None:
        with self._mu:
            self.admission_rejections += 1

    def record_parser_timeout(self) -> None:
        with self._mu:
            self.parser_timeouts += 1

    def record_ocr_timeout(self) -> None:
        with self._mu:
            self.ocr_timeouts += 1

    def record_ocr_latency_ms(self, latency_ms: float) -> None:
        with self._mu:
            self.ocr_invocations += 1
            self.total_ocr_latency_ms += max(0.0, latency_ms)

    def set_leader(self, is_leader: bool) -> None:
        with self._mu:
            self.is_leader = bool(is_leader)

    def snapshot(self) -> dict[str, int | float | bool]:
        with self._mu:
            total_jobs = self.jobs_succeeded + self.jobs_failed
            avg_job_ms = (self.total_job_latency_ms / total_jobs) if total_jobs else 0.0
            avg_ocr_ms = (
                self.total_ocr_latency_ms / self.ocr_invocations
                if self.ocr_invocations
                else 0.0
            )
            return {
                "jobs_succeeded": self.jobs_succeeded,
                "jobs_failed": self.jobs_failed,
                "jobs_retried": self.jobs_retried,
                "storage_publish_failures": self.storage_publish_failures,
                "admission_rejections": self.admission_rejections,
                "parser_timeouts": self.parser_timeouts,
                "ocr_timeouts": self.ocr_timeouts,
                "avg_job_latency_ms": round(avg_job_ms, 2),
                "ocr_invocations": self.ocr_invocations,
                "avg_ocr_latency_ms": round(avg_ocr_ms, 2),
                "is_leader": self.is_leader,
            }
