from collections import deque
from math import ceil
from time import monotonic


class ClientLimit:
    """Rolling minute per peer, local to the single V1 event loop."""

    def __init__(self, limit):
        self.limit = limit
        self.clients = {}

    def retry_after(self, peer):
        now = monotonic()
        if peer not in self.clients and len(self.clients) >= 4096:
            self.clients = {
                key: times for key, times in self.clients.items()
                if times[-1] > now - 60
            }
            if len(self.clients) >= 4096:
                return 60
        times = self.clients.setdefault(peer, deque())
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= self.limit:
            return ceil(times[0] + 60 - now)
        times.append(now)
        return 0
