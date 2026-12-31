# Set up the gateway

For a Raspberry Pi 3B+ with Raspberry Pi OS Lite (64-bit, Bookworm). The scripts have been checked for
syntax and the software has been tested on a PC. They have not been run on a Pi since the last changes,
so try them on a spare card first.

1. **Install.**
   ```bash
   git clone https://github.com/atharveeee-netizen/beevil-knievel.git ~/beevil-knievel
   cd ~/beevil-knievel/gateway
   sudo BEEVIL_INSTALL_DIR="$HOME/beevil-knievel" bash setup_gateway.sh
   ```
   This installs the services and nginx and writes a random sender key to `/etc/beevil/gateway.env`.
   The gateway starts in live mode with an empty database. The service files assume the user `pi`.

2. **Connect the receiver.** Plug in a second RAK4631 with the receiver firmware (`pio run -e receiver -t upload`)
   and add this to the end of the `ExecStart` line in `beevil-lora.service`:
   `--port /dev/ttyACM0 --baud 115200 --version 2 --rssi on`

3. **Check one node.** Watch `journalctl -u beevil-lora -f` and open `http://beevil.local/api/v1/hives`.

4. **Protect the card (optional).** `sudo bash setup_overlayfs.sh` makes the system disk read-only. It
   refuses to run until a separate partition is mounted at `/mnt/beevil_data`, because everything on the
   system disk is lost at each reboot. Afterwards, reboot twice and check that a reading is still there.

Keep the gateway on a trusted network. Posting needs the key, reading does not.
