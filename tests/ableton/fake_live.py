"""A scripted stand-in for AbletonOSC: records every message and answers queries from a reply table."""
from typing import Any, Callable

Reply = tuple | Callable[..., tuple]


class FakeLiveOSC:
    def __init__(self, replies: dict[str, Reply] | None = None):
        self.sent: list[tuple] = []
        self.replies: dict[str, Reply] = dict(replies or {})

    def send(self, address: str, *args: Any) -> None:
        self.sent.append((address, *args))

    def query(self, address: str, *args: Any, timeout: float = 1.0) -> tuple:
        self.sent.append((address, *args))
        reply = self.replies[address]
        return reply(*args) if callable(reply) else reply

    def addresses(self) -> list[str]:
        return [message[0] for message in self.sent]
