#!/bin/bash
# Make the Raspberry Pi system disk read-only (RAM overlay) while keeping the database.
#
# With the overlay on, everything written to the system disk is lost at reboot. The
# database therefore has to live on a separate partition. This script refuses to
# continue until one is mounted at /mnt/beevil_data through /etc/fstab.
set -euo pipefail
DATA=/mnt/beevil_data

if [ "$(id -u)" -ne 0 ]; then echo "Run as root: sudo bash setup_overlayfs.sh"; exit 1; fi

if ! mountpoint -q "$DATA" || ! grep -Eq "^[^#]*[[:space:]]$DATA[[:space:]]" /etc/fstab; then
  cat <<EOF
$DATA is not a mounted partition with an /etc/fstab entry, so nothing was changed.
Without it every reading would be lost at the next reboot. Create one first, e.g.:
  mkfs.ext4 -L beevil_data /dev/sdX1        # erases that partition
  mkdir -p $DATA
  echo 'LABEL=beevil_data $DATA ext4 defaults,noatime,nofail 0 2' >> /etc/fstab
  mount $DATA
EOF
  exit 1
fi
if [ "$(stat -c %d "$DATA")" = "$(stat -c %d /)" ]; then echo "$DATA is on the system disk. Nothing was changed."; exit 1; fi

OWNER="$(stat -c %U /home/pi 2>/dev/null || echo root)"
install -d -o "$OWNER" -g "$OWNER" "$DATA/db"
install -d -m 750 /etc/beevil
touch /etc/beevil/gateway.env
sed -i '/^BEEVIL_DB_PATH=/d' /etc/beevil/gateway.env
echo "BEEVIL_DB_PATH=$DATA/db/beevil_telemetry.db" >> /etc/beevil/gateway.env

# Do not start the gateway if the partition failed to mount.
install -d /etc/systemd/system/beevil-gateway.service.d
printf '[Unit]\nRequiresMountsFor=%s\n' "$DATA" > /etc/systemd/system/beevil-gateway.service.d/data.conf
systemctl daemon-reload

if command -v raspi-config >/dev/null 2>&1; then
  raspi-config nonint enable_overlayfs
else
  apt-get install -y overlayroot
  # recurse=0 leaves other mounts, including the data partition, writable
  echo 'overlayroot="tmpfs:swap=0,recurse=0"' >> /etc/overlayroot.conf
fi
echo "Read-only system disk enabled. Database: $DATA/db. Reboot, post a reading, reboot again and check it is still there."
