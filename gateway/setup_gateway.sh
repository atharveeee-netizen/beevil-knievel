#!/bin/bash
# =============================================================================
# BEEVIL KNIEVEL - MASTER LINUX EDGE GATEWAY PROVISIONING SCRIPT
# =============================================================================
# Run on Raspberry Pi 3B+ (Debian 64-Bit Bookworm)
# Usage: sudo bash setup_gateway.sh
# =============================================================================

set -e

echo "================================================================="
echo "  BEEVIL KNIEVEL - GATEWAY SETUP"
echo "================================================================="

if [ "$EUID" -ne 0 ]; then
  echo "Please run as root (sudo bash setup_gateway.sh)"
  exit 1
fi

TARGET_USER="${SUDO_USER:-$USER}"
INSTALL_DIR="${BEEVIL_INSTALL_DIR:-/home/$TARGET_USER/beevil-knievel}"
mkdir -p "$INSTALL_DIR"

echo "Step 1: Updating APT repositories and installing core packages..."
apt-get update -y
apt-get install -y \
    python3-pip \
    python3-venv \
    python3-dev \
    sqlite3 \
    nginx \
    hostapd \
    dnsmasq \
    git \
    build-essential \
    libatlas-base-dev \
    spitools

echo "Step 2: Enabling Hardware SPI & UART in boot config..."
CONFIG_TXT="/boot/firmware/config.txt"
if [ ! -f "$CONFIG_TXT" ]; then
    CONFIG_TXT="/boot/config.txt"
fi

if ! grep -q "dtparam=spi=on" $CONFIG_TXT; then
    echo "dtparam=spi=on" >> $CONFIG_TXT
    echo "SPI enabled in $CONFIG_TXT"
fi

if ! grep -q "enable_uart=1" $CONFIG_TXT; then
    echo "enable_uart=1" >> $CONFIG_TXT
    echo "UART enabled in $CONFIG_TXT"
fi

echo "Step 3: Setting up Python Virtual Environment..."
if [ ! -d "$INSTALL_DIR/venv" ]; then
    python3 -m venv $INSTALL_DIR/venv
fi

$INSTALL_DIR/venv/bin/pip install --upgrade pip
$INSTALL_DIR/venv/bin/pip install \
    fastapi \
    "uvicorn[standard]" \
    pydantic \
    pyserial \
    spidev

# Secrets, kept outside the repository: the sender key for the radio service, the password for the
# dashboard, and the master key that signed radio frames are checked with.
install -d -m 750 /etc/beevil
touch /etc/beevil/gateway.env
grep -q '^BEEVIL_API_KEY=' /etc/beevil/gateway.env || echo "BEEVIL_API_KEY=$(openssl rand -hex 32)" >> /etc/beevil/gateway.env
grep -q '^BEEVIL_VIEW_PASSWORD=' /etc/beevil/gateway.env || echo "BEEVIL_VIEW_PASSWORD=$(openssl rand -hex 8)" >> /etc/beevil/gateway.env
# The radio key starts switched off, because nodes do not sign until they have been given a key.
grep -q 'BEEVIL_RADIO_KEY=' /etc/beevil/gateway.env || echo "#BEEVIL_RADIO_KEY=$(openssl rand -hex 32)" >> /etc/beevil/gateway.env
grep -q '^BEEVIL_DEMO_MODE=' /etc/beevil/gateway.env || echo "BEEVIL_DEMO_MODE=false" >> /etc/beevil/gateway.env
grep -q '^BEEVIL_API_HOST=' /etc/beevil/gateway.env || echo "BEEVIL_API_HOST=127.0.0.1" >> /etc/beevil/gateway.env  # nginx is the public side
chmod 640 /etc/beevil/gateway.env

echo "Step 4: Configuring Nginx Reverse Proxy..."
cp $INSTALL_DIR/gateway/nginx/beevil.conf /etc/nginx/sites-available/beevil.conf
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/beevil.conf /etc/nginx/sites-enabled/beevil.conf
systemctl restart nginx

echo "Step 5: Installing & Enabling Linux systemd Services..."
cp $INSTALL_DIR/gateway/systemd/*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable beevil-gateway.service
systemctl enable beevil-lora.service
systemctl restart beevil-gateway.service
systemctl restart beevil-lora.service

echo "================================================================="
echo "Setup finished."
echo "   Dashboard: http://beevil.local"
echo "   Password:  sudo grep VIEW_PASSWORD /etc/beevil/gateway.env"
echo "   Status:    systemctl status beevil-gateway beevil-lora"
echo "================================================================="
