# Setup

SSID is `Robotics` (2.4 GHz). Password is in the firmware files, not here.

Zip `record/` for the robot PC. That PC has both boards: the XIAO for buttons and the Pico for the exoskeleton. `pico_groot_teleop/` is the same Pico files. The originals in groot-hirect were not deleted.

## Machines

| Name | IP | Role |
| --- | --- | --- |
| Jetson Orin | 192.168.1.237 | Robot PC. Pico joint target (`wifi_config.py` `DGX_IP`). |
| DGX Spark | 192.168.1.159 | Robot PC. |
| Jetson Thor | 192.168.1.122 | Robot PC. |
| Yash Boss | 192.168.1.92 | Yash PC. |

## Boards

| Board | MAC | IP |
| --- | --- | --- |
| ESP1 XIAO ESP32C6 | 10:bd:a3:a0:e9:84 | waiting |
| ESP2 XIAO ESP32C6 | 10:bd:a3:96:66:bc | waiting |
| ESP3 XIAO ESP32C6 | 10:bd:a3:a0:e0:40 | waiting |
| ESP4 XIAO ESP32C6 | 10:bd:a3:b1:01:6c | waiting |
| Pico 1 | 2C:CF:67:F2:16:5E | 192.168.1.249 |
| Pico 2 | 98:FE:54:85:85:1D | waiting |
| Pico 3 | 98:FE:54:85:94:61 | waiting |

## Files you zip

`record/`

| File | Where it runs |
| --- | --- |
| `xiao_onboard_code.py` | On the XIAO, saved there as `main.py`. Buttons R S D Q. JB is sent in the packet and has no job yet. |
| `listen_xiao_buttons.py` | On the robot PC: `python3 listen_xiao_buttons.py ble` |
| `pico_onboard_code.py` | On the Pico, saved there as `main.py`, next to `wifi_config.py`. |
| `wifi_config.py` | On the Pico next to `main.py`. `DGX_IP` is the Orin. |
| `watch_joint_stream.py` | On the robot PC, only to look at the joint numbers. Does not move arms. |
| `wifi_leader.py` | On the robot PC. Same module as `groot-hirect/wifi_leader.py`. `--wireless` imports that name. |

`pico_groot_teleop/`

| File | Where it runs |
| --- | --- |
| `pico_onboard_code.py` | On the Pico, saved there as `main.py`, next to `wifi_config.py`. |
| `wifi_config.py` | On the Pico next to `main.py`. `DGX_IP` is the Orin. |
| `watch_joint_stream.py` | On the Orin, only to look at the numbers. Does not move arms. |
| `wifi_leader.py` | Same module as `groot-hirect/wifi_leader.py`. `--wireless` imports that name. |

## How the arms get the Pico data

The Pico does not open a session and it does not start the robot. After boot it joins Wi-Fi and, once it sees Dynamixels, it keeps sending UDP packets to `192.168.1.237:8765`.

The Orin receives them only while a program is listening on that port. On the Orin, from the groot-hirect root:

```bash
python direct_teleop.py --wireless --dry-run
```

`--dry-run` reads the Pico and prints leader angles. It does not connect the RobStride arms. Drop `--dry-run` only when you want those angles to move the arms.

That command waits until one packet contains all 16 leader IDs (1, 3, 5, …, 15 and 2, 4, 6, …, 16). No motors means it times out. `watch_joint_stream.py` is the same port, so do not run it at the same time.

`wireless_teleop/follower_server.py` is a different, older path (a PC with the Dynamixels on USB). `--wireless` does not use it.
