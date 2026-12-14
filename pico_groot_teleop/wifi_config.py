# Copy of groot-hirect/wireless_teleop/pico/wifi_config.py.
# Copy this file to the Pico next to main.py (the sender).
# The Pico 2 W only joins 2.4 GHz. The DGX must be on that same LAN
# (Ethernet on the same router is fine). On the DGX: hostname -I

WIFI_SSID = "Robotics"
WIFI_PASSWORD = "HirecT@1958"

# Jetson Orin. This Pico sends joint packets here.
# DHCP can change this. Re-copy this file to the Pico if it does.
DGX_IP = "192.168.1.237"
DGX_PORT = 8765

# Match direct_teleop.py. Change only if these Dynamixels were set to another rate.
BAUD = 57600

# Pico UART0. GP0 is physical pin 1, GP1 is physical pin 2.
TX_PIN = 0
RX_PIN = 1

# IDs probed once at startup. Raised if your leader uses higher IDs.
SCAN_MAX_ID = 32
