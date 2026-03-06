"""
Circuit Breaker for LLM API calls.

States:
- CLOSED: Normal operation, failures are counted
- OPEN: Failing fast, returns error immediately
- HALF_OPEN: Testing recovery, allows one request through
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


class CircuitBreaker:
    """
    In-memory circuit breaker for the Anthropic Claude API.

    Singleton — one circuit breaker shared across all LLM endpoints.
    Thread-safe via threading.Lock.
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls, failure_threshold=5, failure_window=60, recovery_timeout=30):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, failure_threshold=5, failure_window=60, recovery_timeout=30):
        if self._initialized:
            return
        self.failure_threshold = failure_threshold
        self.failure_window = failure_window
        self.recovery_timeout = recovery_timeout

        self._state = CircuitState.CLOSED
        self._failures: list = []
        self._last_failure_time: float = 0
        self._lock_state = threading.Lock()
        self._initialized = True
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
