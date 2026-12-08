"""The one place that talks UDP to AbletonOSC. Everything else takes a `LiveOSC` so tests can use a fake.

AbletonOSC listens on port 11000 and replies to the sender's address on port 11001. A query is a message whose reply
comes back on the same OSC address.
"""
from __future__ import annotations

import queue
import threading
from typing import Any, Protocol

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import ThreadingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient

LIVE_HOST = "127.0.0.1"
LIVE_PORT = 11000
REPLY_PORT = 11001
DEFAULT_TIMEOUT_S = 1.0


class LiveOSC(Protocol):
    def send(self, address: str, *args: Any) -> None:
        """Send a message that needs no reply."""

    def query(self, address: str, *args: Any, timeout: float = DEFAULT_TIMEOUT_S) -> tuple:
        """Send a message and return the arguments of the reply on the same address."""


class LiveNotResponding(TimeoutError):
    """Raised when Live does not answer: Live is closed or AbletonOSC is not enabled as a Control Surface."""


class UdpLiveOSC:
    def __init__(self, host: str = LIVE_HOST, port: int = LIVE_PORT, reply_port: int = REPLY_PORT):
        self._client = SimpleUDPClient(host, port)
        self._replies: dict[str, queue.Queue] = {}
        self._lock = threading.Lock()
        dispatcher = Dispatcher()
        dispatcher.set_default_handler(self._on_reply)
        self._server = ThreadingOSCUDPServer((host, reply_port), dispatcher)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def send(self, address: str, *args: Any) -> None:
        self._client.send_message(address, list(args))

    def query(self, address: str, *args: Any, timeout: float = DEFAULT_TIMEOUT_S) -> tuple:
        replies = self._reply_queue(address)
        self.send(address, *args)
        try:
            return replies.get(timeout=timeout)
        except queue.Empty:
            raise LiveNotResponding(f"no reply from Live to {address} within {timeout} s") from None

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _reply_queue(self, address: str) -> queue.Queue:
        with self._lock:
            replies = self._replies.setdefault(address, queue.Queue())
        while not replies.empty():
            replies.get_nowait()
        return replies

    def _on_reply(self, address: str, *args: Any) -> None:
        with self._lock:
            replies = self._replies.get(address)
        if replies is not None:
            replies.put(tuple(args))
