"""
Circuit Breaker for external API calls.

States:
- CLOSED: Normal operation, failures are counted
- OPEN: Failing fast, returns error immediately
- HALF_OPEN: Testing recovery, allows one request through

Phase 1 scaling plan: previously a global singleton shared across ALL
callers (meant that a Salesforce outage tripped the LLM circuit too).
Now named breakers via `get_breaker(name)` so each external dependency
has an isolated circuit. Backward-compatible: calling `CircuitBreaker()`
with no name still returns a shared default for existing LLM code.
"""

import time
import threading
from enum import Enum
from loguru import logger


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreakerOpen(Exception):
    """Raised when the circuit is open and calls are being rejected."""
    pass


# Registry of named breakers (Phase 1 — one per external dependency)
_breakers: dict = {}
_breakers_lock = threading.Lock()


def get_breaker(
    name: str = "default",
    failure_threshold: int = 5,
    failure_window: int = 60,
    recovery_timeout: int = 30,
) -> "CircuitBreaker":
    """Get or create a named circuit breaker.

    Call with the name of the external dependency: 'anthropic', 'salesforce',
    'meta_ads', 'twilio', 'ctm'. Each gets an independent failure counter
    so one bad dep doesn't cascade into the others.

    Use sparingly on dialer-critical paths: Twilio webhook handlers should
    typically NOT be fronted by a breaker because dropping them loses calls.
    Outbound clients are the right target (token fetches, picklist fetches,
    Claude calls, etc.).
    """
    with _breakers_lock:
        breaker = _breakers.get(name)
        if breaker is None:
            breaker = CircuitBreaker(
                name=name,
                failure_threshold=failure_threshold,
                failure_window=failure_window,
                recovery_timeout=recovery_timeout,
            )
            _breakers[name] = breaker
            logger.info(
                f"CircuitBreaker[{name}] initialized: threshold={failure_threshold}, "
                f"window={failure_window}s, recovery={recovery_timeout}s"
            )
        return breaker


class CircuitBreaker:
    """
    In-memory circuit breaker. Thread-safe via threading.Lock.

    Prefer `get_breaker(name)` over direct construction so breakers are
    keyed by external-dep name.
    """

    # Back-compat: legacy singleton for the unnamed default
    _instance = None
    _lock = threading.Lock()

    def __new__(cls, name: str = "default", failure_threshold=5, failure_window=60, recovery_timeout=30):
        # For named breakers we return a fresh instance — the registry in
        # get_breaker() handles dedup. Only the unnamed default stays a
        # singleton for backward compat.
        if name != "default":
            return super().__new__(cls)
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, name: str = "default", failure_threshold=5, failure_window=60, recovery_timeout=30):
        # Skip re-init on the default singleton
        if name == "default" and getattr(self, "_initialized", False):
            return
        self.name = name
        self.failure_threshold = failure_threshold
        self.failure_window = failure_window
        self.recovery_timeout = recovery_timeout

        self._state = CircuitState.CLOSED
        self._failures: list = []
        self._last_failure_time: float = 0
        self._lock_state = threading.Lock()
        self._initialized = True
        if name == "default":
            logger.info(
                f"CircuitBreaker initialized: threshold={self.failure_threshold}, "
                f"window={self.failure_window}s, recovery={self.recovery_timeout}s"
            )

    @property
    def state(self) -> CircuitState:
        with self._lock_state:
            if self._state == CircuitState.OPEN:
                if time.time() - self._last_failure_time >= self.recovery_timeout:
                    self._state = CircuitState.HALF_OPEN
                    logger.info("Circuit breaker transitioning OPEN -> HALF_OPEN")
            return self._state

    def record_success(self):
        """Record a successful call. If half-open, close the circuit."""
        with self._lock_state:
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.CLOSED
                self._failures.clear()
                logger.info("Circuit breaker CLOSED (recovery successful)")

    def record_failure(self):
        """Record a failed call. If threshold exceeded, open the circuit."""
        now = time.time()
        with self._lock_state:
            cutoff = now - self.failure_window
            self._failures = [t for t in self._failures if t > cutoff]
            self._failures.append(now)
            self._last_failure_time = now

            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                logger.warning("Circuit breaker OPEN (half-open test failed)")
            elif len(self._failures) >= self.failure_threshold:
                self._state = CircuitState.OPEN
                logger.warning(
                    f"Circuit breaker OPEN ({len(self._failures)} failures "
                    f"in {self.failure_window}s window)"
                )

    def check(self):
        """Check if circuit allows a request. Raises CircuitBreakerOpen if OPEN."""
        current_state = self.state
        if current_state == CircuitState.OPEN:
            raise CircuitBreakerOpen(
                "AI service temporarily unavailable. Please try again in a moment."
            )

    @classmethod
    def reset(cls):
        """Reset singleton. For testing only."""
        cls._instance = None
