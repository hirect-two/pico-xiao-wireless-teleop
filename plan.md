# Prompt for the robot PC (groot-hirect)

Paste this into Cursor on the robot PC. Change only `record/record_episodes_3cam.py` (and a small BLE helper next to it if that is cleaner). Do not rewrite the Pico joint path. It already exists.

## Already in the latest code

`record/record_episodes_3cam.py` session keys, in `_start_session_key_listener` / `SessionKeyEvents`:

- `r` sets `start`
- `s` or Esc sets `stop_save` (stop and finalize the episode)
- `d` sets `discard`
- `q` sets `quit`

`--wireless` already takes the exoskeleton from Pico UDP port 8765 through `wifi_leader.py`. Keep that. `wireless_teleop/pico/dgx_wifi_receiver.py` only prints the stream for a person at a desk. Do not hook the recorder to that file.

## What to add

One operator presses the XIAO. No keyboard person.

The XIAO firmware stays as it is. It advertises BLE name `XIAO-C6` and notifies this packet at 100 Hz:

`<BBBBBBHH`, magic `0xA6`, then r, s, d, q, jb, jx, jy. Buttons are 1 while held. Characteristic `8c3a0012-7b2e-4d1a-9f30-6a1b2c3d4e11`. Use BLE only. Do not bind UDP 5005. Decode like `Pico_bt/xiao/listen_xiao_buttons.py`. Needs `bleak`.

First check on the Orin is connection only: `python direct_teleop.py --wireless --dry-run` from the groot-hirect root. That listens for the Pico and does not command the arms. Do not add the XIAO buttons until that dry-run shows leader angles.

Act on the rising edge (0 to 1). Set the same events the keyboard already sets:

| Edge | Event |
| --- | --- |
| `r` | `start` |
| `s` | `stop_save` |
| `d` | `discard` |
| `q` | `quit` |
| `jb` | Ignore. No function yet. |

Leave the keyboard listener in place. Print one line on each accepted edge: `record start`, `saved`, `discarded`, `quit`.

Run recording with the existing `--robot direct_teleop --wireless` flags. Do not add a second joint source.
