"""Rate-limiting store abstraction and bounded in-memory sliding-window backend."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
import time
from typing import Protocol, runtime_checkable

from fastapi import status


WINDOW_SECONDS = 60.0


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Outcome returned by a rate-limit store check."""

    allowed: bool
    status_code: int = status.HTTP_200_OK
    detail: str | None = None
    retry_after: str | None = None


@runtime_checkable
class RateLimitStore(Protocol):
    """Pluggable store interface for distributed or process-local rate limiting."""

    async def check_and_record_request(
        self,
        *,
        primary_key: str,
        acct_key: str | None,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        """Check ingress limits (and optional login account bucket) and record if allowed."""
        ...

    async def check_and_record_authenticated_user(
        self,
        *,
        user_key: str,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        """Check post-authentication per-user limit and record if allowed."""
        ...

    async def ping(self) -> bool:
        """Verify rate-limit store availability for readiness checks."""
        ...

    async def close(self) -> None:
        """Release underlying connections or resources on shutdown."""
        ...


class InMemoryRateLimitStore:
    """Process-local bounded sliding-window store matching NyayaAI baseline behavior."""

    def __init__(
        self,
        *,
        max_tracked_keys: int = 10_000,
        cleanup_interval_seconds: float = 30.0,
        max_account_keys: int | None = None,
        max_accounts_per_ip: int = 10,
        capacity_cleanup_cooldown_seconds: float | None = None,
        time_fn: Callable[[], float] | None = None,
        on_cleanup: Callable[[float], None] | None = None,
    ) -> None:
        if max_tracked_keys <= 0:
            raise ValueError("max_tracked_keys must be positive.")
        if max_accounts_per_ip <= 0:
            raise ValueError("max_accounts_per_ip must be positive.")
        if max_account_keys is not None and max_account_keys <= 0:
            raise ValueError("max_account_keys must be positive.")

        self.max_tracked_keys = int(max_tracked_keys)
        self.max_account_keys = (
            int(max_account_keys)
            if max_account_keys is not None
            else max(1, self.max_tracked_keys // 2)
        )
        self.max_accounts_per_ip = int(max_accounts_per_ip)
        self.cleanup_interval_seconds = max(1.0, float(cleanup_interval_seconds))
        self.capacity_cleanup_cooldown_seconds = (
            max(1.0, float(capacity_cleanup_cooldown_seconds))
            if capacity_cleanup_cooldown_seconds is not None
            else max(1.0, min(self.cleanup_interval_seconds, 5.0))
        )
        self._time_fn: Callable[[], float] = time_fn or time.monotonic
        self._on_cleanup: Callable[[float], None] | None = on_cleanup

        # Primary store: IP and verified-user buckets (bounded to max_tracked_keys)
        self.requests: OrderedDict[str, list[float]] = OrderedDict()
        # Isolated store: hashed login account buckets + bounded per-IP unseen-account quotas
        self.account_requests: OrderedDict[str, list[float]] = OrderedDict()
        self._ip_account_quotas: dict[str, dict[str, float]] = {}
        self._lock = asyncio.Lock()
        self._last_cleanup: float = 0.0

    @staticmethod
    def _prune_store(store: OrderedDict[str, list[float]], minute_ago: float) -> list[str]:
        expired: list[str] = []
        for key, timestamps in store.items():
            valid = [ts for ts in timestamps if ts > minute_ago]
            if valid:
                store[key] = valid
            else:
                expired.append(key)
        for key in expired:
            del store[key]
        return expired

    def _prune_ip_account_quotas(self, minute_ago: float) -> None:
        empty_ips: list[str] = []
        for pkey, acct_times in self._ip_account_quotas.items():
            stale = [akey for akey, ts in acct_times.items() if ts <= minute_ago]
            for akey in stale:
                del acct_times[akey]
            if not acct_times:
                empty_ips.append(pkey)
        for pkey in empty_ips:
            del self._ip_account_quotas[pkey]

    def _cleanup_expired(self, now: float) -> None:
        """Remove expired entries from primary/account buckets and prune IP account quotas."""
        minute_ago = now - WINDOW_SECONDS
        expired_primary = self._prune_store(self.requests, minute_ago)
        for pkey in expired_primary:
            self._ip_account_quotas.pop(pkey, None)
        self._prune_store(self.account_requests, minute_ago)
        self._prune_ip_account_quotas(minute_ago)
        self._last_cleanup = now

    def _maybe_cleanup(self, now: float) -> None:
        elapsed_since_cleanup = now - self._last_cleanup
        at_capacity = (
            len(self.requests) >= self.max_tracked_keys
            or len(self.account_requests) >= self.max_account_keys
        )
        if (
            elapsed_since_cleanup >= self.cleanup_interval_seconds
            or (at_capacity and elapsed_since_cleanup >= self.capacity_cleanup_cooldown_seconds)
        ):
            if self._on_cleanup is not None:
                self._on_cleanup(now)
            else:
                self._cleanup_expired(now)

    @staticmethod
    def _check_bucket_limit(
        store: OrderedDict[str, list[float]],
        key: str,
        now: float,
        requests_per_minute: int,
    ) -> tuple[list[float], tuple[str, str] | None]:
        minute_ago = now - WINDOW_SECONDS
        valid = [ts for ts in store.get(key, []) if ts > minute_ago]
        if len(valid) >= requests_per_minute:
            if valid:
                store[key] = valid
                store.move_to_end(key)
            oldest = min(valid) if valid else now
            retry_after = str(int(max(1, oldest + WINDOW_SECONDS - now)))
            return valid, (
                f"Rate limit exceeded. Maximum {requests_per_minute} requests per minute.",
                retry_after,
            )
        return valid, None

    def _resolve_account_bucket_key(
        self, primary_key: str, acct_key: str, now: float
    ) -> str | None:
        """Select account bucket while bounding per-IP distinct emails & global account storage.

        Returns None when per-IP quota or global account capacity is full so the request falls
        back to IP-only rate limiting rather than cross-user shared overflow buckets.
        """
        minute_ago = now - WINDOW_SECONDS
        ip_accounts = self._ip_account_quotas.get(primary_key)
        if ip_accounts is not None:
            stale = [akey for akey, ts in ip_accounts.items() if ts <= minute_ago]
            for akey in stale:
                del ip_accounts[akey]
            if not ip_accounts:
                del self._ip_account_quotas[primary_key]
                ip_accounts = None

        if acct_key in self.account_requests:
            if ip_accounts is not None and acct_key in ip_accounts:
                ip_accounts[acct_key] = now
            return acct_key

        if ip_accounts is not None and len(ip_accounts) >= self.max_accounts_per_ip:
            return None

        if len(self.account_requests) >= self.max_account_keys:
            return None

        self._ip_account_quotas.setdefault(primary_key, {})[acct_key] = now
        return acct_key

    async def check_and_record_request(
        self,
        *,
        primary_key: str,
        acct_key: str | None,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        """Evaluate primary and optional login account buckets atomically under lock."""
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive.")
        async with self._lock:
            now = self._time_fn()
            self._maybe_cleanup(now)

            # Fail closed on unseen primary keys if primary store remains full after cleanup
            # so active buckets cannot be evicted and storage stays strictly bounded.
            if primary_key not in self.requests and len(self.requests) >= self.max_tracked_keys:
                return RateLimitDecision(
                    allowed=False,
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit capacity reached. Please retry shortly.",
                    retry_after="60",
                )

            primary_valid, primary_error = self._check_bucket_limit(
                self.requests, primary_key, now, requests_per_minute
            )
            if primary_error is not None:
                detail, retry_after = primary_error
                return RateLimitDecision(
                    allowed=False,
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=detail,
                    retry_after=retry_after,
                )

            resolved_acct_key: str | None = None
            acct_valid: list[float] = []
            if acct_key is not None:
                resolved_acct_key = self._resolve_account_bucket_key(primary_key, acct_key, now)
            if resolved_acct_key is not None:
                acct_valid, acct_error = self._check_bucket_limit(
                    self.account_requests, resolved_acct_key, now, requests_per_minute
                )
                if acct_error is not None:
                    detail, retry_after = acct_error
                    return RateLimitDecision(
                        allowed=False,
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=detail,
                        retry_after=retry_after,
                    )

            self.requests[primary_key] = [*primary_valid, now]
            self.requests.move_to_end(primary_key)
            if resolved_acct_key is not None:
                self.account_requests[resolved_acct_key] = [*acct_valid, now]
                self.account_requests.move_to_end(resolved_acct_key)

            return RateLimitDecision(allowed=True)

    async def check_and_record_authenticated_user(
        self,
        *,
        user_key: str,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        """Enforce bounded per-user sliding-window limit after full authentication."""
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive.")
        async with self._lock:
            now = self._time_fn()
            self._maybe_cleanup(now)

            if user_key not in self.requests and len(self.requests) >= self.max_tracked_keys:
                return RateLimitDecision(
                    allowed=False,
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit capacity reached. Please retry shortly.",
                    retry_after="60",
                )

            valid, error = self._check_bucket_limit(
                self.requests, user_key, now, requests_per_minute
            )
            if error is not None:
                detail, retry_after = error
                return RateLimitDecision(
                    allowed=False,
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=detail,
                    retry_after=retry_after,
                )

            self.requests[user_key] = [*valid, now]
            self.requests.move_to_end(user_key)
            return RateLimitDecision(allowed=True)

    async def ping(self) -> bool:
        """In-memory store is always available locally."""
        return True

    async def close(self) -> None:
        """No external resources to release for in-memory store."""
        return None
