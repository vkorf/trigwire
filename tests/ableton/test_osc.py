import socket
import threading

import pytest
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import ThreadingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient

from tests.ableton.fake_live import FakeLiveOSC
from trigwire.ableton.osc import LiveNotResponding, UdpLiveOSC


@pytest.fixture
def fake_live_server():
    """A local UDP server that answers /live/song/get/tempo like AbletonOSC does."""
    reply: SimpleUDPClient | None = None

    def set_reply_port(port: int) -> None:
        nonlocal reply
        reply = SimpleUDPClient("127.0.0.1", port)

    def handle_tempo(address, *args):
        assert reply is not None
        reply.send_message(address, [120.0])

    dispatcher = Dispatcher()
    dispatcher.map("/live/song/get/tempo", handle_tempo)
    server = ThreadingOSCUDPServer(("127.0.0.1", 0), dispatcher)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1], set_reply_port
    finally:
        server.shutdown()
        server.server_close()


def test_query_returns_the_reply_on_the_same_address(fake_live_server):
    live_port, set_reply_port = fake_live_server
    live = UdpLiveOSC(port=live_port, reply_port=0)
    try:
        set_reply_port(live._server.server_address[1])
        assert live.query("/live/song/get/tempo") == (120.0,)
    finally:
        live.close()


def test_query_without_live_raises_live_not_responding():
    silent_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    live: UdpLiveOSC | None = None
    try:
        silent_socket.bind(("127.0.0.1", 0))
        live = UdpLiveOSC(port=silent_socket.getsockname()[1], reply_port=0)
        with pytest.raises(LiveNotResponding):
            live.query("/live/song/get/tempo", timeout=0.1)
    finally:
        if live is not None:
            live.close()
        silent_socket.close()


def test_fake_records_messages_and_answers_queries():
    live = FakeLiveOSC({"/live/song/get/tempo": (128.0,)})
    live.send("/live/song/start_playing")
    assert (live.query("/live/song/get/tempo"), live.addresses()) == ((128.0,), ["/live/song/start_playing", "/live/song/get/tempo"])
