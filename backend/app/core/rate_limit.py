"""Sliding-window limit for sign-in attempts, kept in the memory of this process."""
import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Hashable

WINDOW_SECONDS = 60
MAX_KEYS = 10_000


class RateLimiter:
    """Allow at most `limit` attempts per key in any period of `window` seconds.

    Counters are lost on restart and are not shared between processes; production runs one.
    """

    def __init__(
        self, *, window: float = WINDOW_SECONDS, max_keys: int = MAX_KEYS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._window = window
        self._max_keys = max_keys
        self._clock = clock
        # Endpoints run in several threads. Checking and recording must be one step, or attempts
        # that arrive together would all see a free place.
        self._lock = threading.Lock()
        # Times of the allowed attempts of each key. The key used longest ago comes first, so
        # expired keys are always at the front and nothing has to scan the whole dictionary.
        self._attempts: OrderedDict[Hashable, deque[float]] = OrderedDict()

    def hit(self, *limits: tuple[Hashable, int]) -> int:
        """Record one attempt for every (key, limit) pair, or for none of them.

        Return 0 when the attempt is allowed, otherwise the whole seconds to wait. A refused
        attempt is not recorded: it neither extends the wait nor uses up the other keys.
        """
        with self._lock:
            now = self._clock()
            self._remove_expired_keys(now)
            wait = max((self._wait(key, limit, now) for key, limit in limits), default=0)
            if wait == 0:
                for key, _ in limits:
                    self._attempts.setdefault(key, deque()).append(now)
                    self._attempts.move_to_end(key)
                while len(self._attempts) > self._max_keys:
                    self._attempts.popitem(last=False)
            return wait

    def clear(self) -> None:
        """Forget every attempt."""
        with self._lock:
            self._attempts.clear()

    def __len__(self) -> int:
        """Return the number of keys in memory."""
        return len(self._attempts)

    def _wait(self, key: Hashable, limit: int, now: float) -> int:
        times = self._attempts.get(key)
        if times is None:
            return 0
        while times and now - times[0] >= self._window:
            times.popleft()
        if len(times) < limit:
            return 0
        # A place becomes free when the attempt `limit` places from the end leaves the window.
        return math.ceil(self._window - (now - times[-limit]))

    def _remove_expired_keys(self, now: float) -> None:
        while self._attempts:
            key, times = next(iter(self._attempts.items()))
            if times and now - times[-1] < self._window:
                return
            del self._attempts[key]


auth_limiter = RateLimiter()
