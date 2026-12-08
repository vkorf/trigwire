# Device profiles

Everything trigwire assumes about one Elektron device lives in a profile: a YAML file next to the device's tables,
`src/trigwire/data/<key>/profile.yaml`. The library, the `trigwire` command and the `trigwire-mcp` server read the
profile instead of assuming a device, so a new device needs data and tests, not new code.

`trigwire list_devices` (and the MCP tool `list_devices`) shows every profile with its hardware status. Pick a
device with `--device <key>` on either command, or with `device: <key>` in a configuration file. Without either,
trigwire uses `syntakt`.

## The Syntakt profile, field by field

The Syntakt profile, [`src/trigwire/data/syntakt/profile.yaml`](../src/trigwire/data/syntakt/profile.yaml), is the
example below. Fields marked optional may be left out.

### `key`

```yaml
key: syntakt
```

The name used with `--device`. Lower case letters, digits and `_`, and the same as the folder name.

### `name`

```yaml
name: Syntakt
```

The device name shown to people: in `status`, `identify`, tool descriptions and Ableton Live track names such as
`Syntakt T3`.

### `port_match`

```yaml
port_match: Elektron Syntakt
```

The default part of the MIDI port name to look for, ignoring case. A configuration file can override it.

### `parameter_table` and `trigger_table`

```yaml
parameter_table: syntakt.csv
trigger_table: syntakt.triggers.csv
```

File names in the same folder. `parameter_table` is the CC and NRPN table and is required. `trigger_table` is
optional: the note map for drum triggers on the auto channel. Without it, `trigger` and pattern hits without a note
have nothing to play.

### `tracks`

```yaml
tracks:
  - {number: 1, kind: audio, channel: 1}
  # ... tracks 2 to 11 ...
  - {number: 12, kind: audio, channel: 12}
  - {number: 13, kind: fx, channel: 13}
```

Every track of the device in order, with its factory MIDI channel. Numbers are whole numbers from 1 and unique;
channels are 1-16 and unique. The kind says what the track does:

| Kind    | Plays notes | Meaning                                     |
|---------|-------------|---------------------------------------------|
| `audio` | yes         | A sound track (the Syntakt's tracks 1-12)   |
| `synth` | yes         | A synth track                               |
| `midi`  | yes         | A track that sends MIDI to other gear       |
| `bus`   | no          | A bus track that routes or processes audio  |
| `send`  | no          | A send track for routing audio to an effect |
| `mix`   | no          | A mix track for shared levels and processing|
| `fx`    | no          | The FX track; at most one per device        |
| `mixer` | no          | A mixer or other track that plays no notes  |

Tracks that play notes take `play_note`, `trigger` and pattern hits. The configuration key `track_channels` lists
the channels of every track except the FX track, in this order.

### `fx_channel`, `auto_channel`, `program_change_channel` (optional)

```yaml
fx_channel: 13
auto_channel: 14
program_change_channel: 14
```

Factory channels, each 1-16. `fx_channel` must be the channel of the `fx` track, and is required when there is one.
`auto_channel` carries the trigger notes and must not be a track channel. `program_change_channel` receives Program
Change for `select_pattern`; on the Syntakt it is the auto channel. A configuration file can override each one.

### `machine_parameter` (optional)

```yaml
machine_parameter: "Track: Machine Type"
```

The parameter that picks a track's machine. Its value labels are the machine names (`BD Hard`, `SY Raw` and so on).
`set_machine` sends it, and the state mirror follows it to scope machine parameter names such as `Decay`.

### `contexts`

```yaml
contexts:
  track_kinds:
    audio: [Track, Trig, "Synth: General", Filter, Amp, Euclidean, LFO, Misc, Pattern]
    fx: ["FX: Delay", "FX: Reverb", "FX: External Mixer", "Analog FX: Synth", "Analog FX: Filter", "Analog FX: Amp"]
  machine_sections:
    track_kind: audio
    section: "Synth: {machine}"
  global: [MIDI]
```

Which sections of the parameter table each track kind addresses. This decides which parameter a CC or NRPN number
means on a track (several sections reuse the same numbers), which parameter incoming feedback belongs to, and which
parameters a track refuses.

- `track_kinds` maps a kind used in `tracks` to its sections, by their exact names in the table.
- `machine_sections` (optional, needs `machine_parameter`) names the sections that hold one machine's parameters.
  `{machine}` stands for a machine name, so `Synth: BD Hard` holds the parameters of the `BD Hard` machine. They
  belong to tracks of `track_kind`.
- `global` (optional) lists sections that belong to no track kind. Their parameters can be sent by full name on any
  track, but a bare CC or NRPN number and incoming feedback never resolve to them. On the Syntakt, the `MIDI`
  section holds values for MIDI tracks, which the Syntakt does not have.

Every section in the table must be reachable from a track kind or listed as global; the contract tests check this.

### `overbridge_plugin` (optional)

```yaml
overbridge_plugin: Syntakt
```

Part of the name of the device's Overbridge plugin in Ableton Live, ignoring case. The `live` commands look for it
to route MIDI and build stem tracks. Without it, those commands report that the device has no Overbridge plugin.

### `on_device_only`

```yaml
on_device_only:
  - "SETTINGS menus, including MIDI CONFIG, are changed on the Syntakt only."
  - "Direct step editing is on-device only; patterns are played over MIDI or recorded live."
  - "Live recording needs REC + PLAY armed on the Syntakt."
  - "A SysEx dump starts on the Syntakt at SETTINGS > SYSEX DUMP."
  - "Parameter feedback needs SEND CC/NRPN enabled on the Syntakt."
```

Plain-language limits: what a person must do on the device itself. `list_devices` shows them and the MCP server
gives them to the assistant. Never claim a capability the device lacks.

### `hardware_status`

```yaml
hardware_status:
  status: tested
  os_version: "1.42"
```

`tested` with the OS version the [hardware checklist](VERIFY.md) was run on, or `untested` (no `os_version`). A
profile built from public tables and manuals without the device is `untested` until an owner runs the checklist.

## Validation

`load_profile(key)` and `all_profiles()` check every rule when they read a profile: required fields, known fields
only, channels 1-16 and unique, track numbers and kinds, referenced tables present in the folder, contexts naming
kinds that exist, and the hardware status. A broken profile fails with a `ValueError` that names the file and the
field, such as `.../profile.yaml: tracks[0].channel: must be a MIDI channel 1-16`.

## Adding a device

1. **Table.** Copy the device's CC and NRPN table (and its trigger table, if it has one) unmodified from
   [pencilresearch/midi](https://github.com/pencilresearch/midi) into `src/trigwire/data/<key>/`, with a
   `SOURCE.md` naming the files and a `LICENSE` with the CC-BY-SA-4.0 text. These files keep their license; do not
   edit them.
2. **Profile.** Write `src/trigwire/data/<key>/profile.yaml` with the fields above, from the table and the
   device's manual (factory MIDI channels, track kinds, the sections of each kind). Set
   `hardware_status: {status: untested}`.
3. **Tests.** The contract tests in `tests/devices/test_profile_contract.py` run for every profile found, with no
   change: every parameter at its minimum and maximum, channels, sections, triggers, a snapshot round trip and a
   pattern on the fake backend. Add device-specific tests in `tests/devices/` for anything the profile adds, using
   only the fake MIDI backend. Run `uv run pytest -q`.
4. **Docs.** Add a page for the device under `docs/`: its on-device MIDI settings, like
   [SETTINGS.md](SETTINGS.md) for the Syntakt, and what stays on-device only.
5. **VERIFY run.** Only someone with the device can do this: run the [hardware checklist](VERIFY.md) with
   `--device <key>`, log the results as in [HARDWARE-LOG.md](HARDWARE-LOG.md), and then set
   `hardware_status` to `tested` with the OS version.
