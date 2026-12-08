import pytest
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import ThreadingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient
import threading

from trigwire.ableton.osc import LiveNotResponding, UdpLiveOSC
from tests.ableton.fake_live import FakeLiveOSC

LIVE_PORT = 21000
REPLY_PORT = 21001


@pytest.fixture
def fake_live_server():
    """A local UDP server that answers /live/song/get/tempo like AbletonOSC does."""
    reply = SimpleUDPClient("127.0.0.1", REPLY_PORT)
    dispatcher = Dispatcher()
    dispatcher.map("/live/song/get/tempo", lambda address, *args: reply.send_message(address, [120.0]))
    server = ThreadingOSCUDPServer(("127.0.0.1", LIVE_PORT), dispatcher)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield
    server.shutdown()
    server.server_close()


def test_query_returns_the_reply_on_the_same_address(fake_live_server):
    live = UdpLiveOSC(port=LIVE_PORT, reply_port=REPLY_PORT)
    try:
        assert live.query("/live/song/get/tempo") == (120.0,)
    finally:
        live.close()


def test_query_without_live_raises_live_not_responding():
    live = UdpLiveOSC(port=LIVE_PORT + 10, reply_port=REPLY_PORT + 10)
    try:
        with pytest.raises(LiveNotResponding):
            live.query("/live/song/get/tempo", timeout=0.1)
    finally:
        live.close()


def test_fake_records_messages_and_answers_queries():
    live = FakeLiveOSC({"/live/song/get/tempo": (128.0,)})
    live.send("/live/song/start_playing")
    assert (live.query("/live/song/get/tempo"), live.addresses()) == ((128.0,), ["/live/song/start_playing", "/live/song/get/tempo"])
