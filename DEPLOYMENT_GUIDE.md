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
   This installs the services and nginx and writes a random sender key and dashboard password to
   `/etc/beevil/gateway.env`.
   The gateway starts in live mode with an empty database. The service files assume the user `pi`.

2. **Connect the receiver.** Plug in a second RAK4631 with the receiver firmware (`pio run -e receiver -t upload`)
   and add this to the end of the `ExecStart` line in `beevil-lora.service`:
   `--port /dev/ttyACM0 --baud 115200 --version 2 --rssi on`

3. **Check one node.** Watch `journalctl -u beevil-lora -f`, open `http://beevil.local` and log in. The
   password is in `/etc/beevil/gateway.env`.

4. **Sign the radio frames.** Until you do this, anyone nearby with a radio could send false readings.
   Remove the `#` before `BEEVIL_RADIO_KEY` in `/etc/beevil/gateway.env`. For each node, load the variable
   and run `python -m gateway.node_key <hive number>`, connect the node by USB with the bench build, and
   send it the printed line. The key stays in the node when you flash the field build over it, which still
   has to be checked on a board. Then restart `beevil-lora`. From then on unsigned frames are refused. If
   you replace a node, run the same command with `--reset`.

5. **Protect the card (optional).** `sudo bash setup_overlayfs.sh` makes the system disk read-only. It
   refuses to run until a separate partition is mounted at `/mnt/beevil_data`, because everything on the
   system disk is lost at each reboot. Afterwards, reboot twice and check that a reading is still there.

Keep the gateway on a trusted network. The dashboard has a password, but it is sent without encryption
unless you add a certificate to nginx.
