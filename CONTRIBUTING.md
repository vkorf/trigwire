# Contributing

Thanks for helping. Bug reports, parameter fixes, patterns, kits and code are all welcome.

## Dev setup

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/vkorf/trigwire.git
cd trigwire
uv sync
uv run pytest -q
uv run trigwire --help
uv run trigwire-mcp --help
```

CI runs the same commands on Linux and macOS with Python 3.12 and 3.13
([.github/workflows/tests.yml](.github/workflows/tests.yml)). A pull request should keep them green.

## Testing without hardware

The test suite never opens a real MIDI port and never sends anything to a device. Everything that talks MIDI
takes a `backend` argument; tests pass `FakeBackend` from [tests/fakes.py](tests/fakes.py), which records every
sent message and replays scripted input:

```python
from trigwire.cli import main
from tests.fakes import FakeBackend

def test_trigger_sends_a_note_on_the_auto_channel() -> None:
    backend = FakeBackend()
    main(["trigger", "1"], backend=backend)
    sent = backend.opened_output_port.messages
    assert sent[0].type == "note_on" and sent[0].channel == 13
```

Rules for tests:

- No test opens a real port. Use the fakes, also for new features.
- One behaviour per test, with a name that says what it checks.
- A bug fix starts with a test that fails without the fix.
- Timing code takes a clock argument; tests pass a fake clock instead of sleeping.

To check a change on a real Syntakt, follow [docs/VERIFY.md](docs/VERIFY.md) and note what you saw in the pull
request. [docs/HARDWARE-LOG.md](docs/HARDWARE-LOG.md) shows the format.

## Code layout

| Module                       | Job                                                     |
|------------------------------|---------------------------------------------------------|
| `config.py`                  | Device configuration and its YAML loader                |
| `params.py`                  | Parameter and trigger tables from `src/trigwire/data/syntakt/`       |
| `messages.py`                | Pure builders for MIDI messages                         |
| `midi_io.py`                 | The only module that imports `rtmidi` and opens ports   |
| `device.py`                  | Connection to the Syntakt                               |
| `control.py`, `state.py`     | Parameter and track control, feedback state mirror      |
| `snapshot.py`                | YAML kits and snapshots                                 |
| `clock.py`, `sysex.py`, `rpc.py` | MIDI clock, SysEx dumps, Elektron RPC               |
| `pattern.py`, `player.py`    | JSON patterns and the pattern player                    |
| `cli.py`, `mcp_server.py`    | The two front ends                                      |

## Code conventions

- Write for the reader. Names that need no comment, functions that do one thing, one statement per line.
- Queries have no side effects. Error handling is kept apart from the logic.
- Imports at the top of the module, no lazy imports.
- Reuse existing helpers before adding new ones. No new runtime dependencies without a discussion first.
- Only `midi_io.py` touches `rtmidi` or opens ports.
- Never claim a capability the Syntakt lacks: step editing and SETTINGS menus are on-device only.
- Keep code and docs generic for any Syntakt owner: no personal paths, names or studio setup in defaults.
- English everywhere. No em dashes in code or docs.

## Parameter data

`src/trigwire/data/syntakt/` comes from [pencilresearch/midi](https://github.com/pencilresearch/midi) under CC-BY-SA-4.0.
Fixes to those tables are best sent upstream as well, so every project that uses them benefits.

## License

By contributing you agree that your code is released under the MIT license of this project ([LICENSE](LICENSE)),
and changes to `src/trigwire/data/syntakt/` under CC-BY-SA-4.0.
