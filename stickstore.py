#!/usr/bin/env python3
"""
StickStore - All-in-One Lightweight App Store for OpenStick (MSM8916 Debian ARM64)
Zero external Python dependencies. Uses <15 MB RAM.
Includes 24 curated ARM64 apps + external storage detection & path prompt.
Run: sudo python3 stickstore.py
"""

import json
import os
import subprocess
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn

PORT = 8888
INSTALL_LOCK = threading.Lock()

# ==============================================================================
# 1. CURATED 24-APP OPENSTICK CATALOG (USES $STORAGE_DIR PASSED BY USER PROMPT)
# ==============================================================================
APPS = [
    {
        "id": "zram-swap",
        "name": "Memory Booster (ZRAM + Swap)",
        "category": "System",
        "ram_mb": 2,
        "port": None,
        "requires_hdd": False,
        "check_cmd": "swapon --show | grep -q zram",
        "description": "Compresses RAM in memory (ZRAM) + adds 1GB swap on external storage (if selected) to prevent out-of-memory freezes.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq zram-tools
echo -e "ALGO=lz4\\nPERCENT=50" > /etc/default/zramswap
systemctl enable --now zramswap || service zramswap restart
if [ -n "$STORAGE_DIR" ] && mountpoint -q "$STORAGE_DIR" && [ ! -f "$STORAGE_DIR/.swapfile" ]; then
    fallocate -l 1G "$STORAGE_DIR/.swapfile"
    chmod 600 "$STORAGE_DIR/.swapfile"
    mkswap "$STORAGE_DIR/.swapfile"
    swapon "$STORAGE_DIR/.swapfile"
    echo "1GB swapfile created at $STORAGE_DIR/.swapfile"
fi
echo "Memory Booster active!"
""",
        "uninstall": """
set -e
for sf in /mnt/*/.swapfile /media/*/.swapfile /opt/stickstore_data/.swapfile; do
    if [ -f "$sf" ]; then
        swapoff "$sf" 2>/dev/null || true
        rm -f "$sf"
    fi
done
systemctl disable --now zramswap 2>/dev/null || true
apt-get purge -y -qq zram-tools
echo "Memory Booster removed."
"""
    },
    {
        "id": "filebrowser",
        "name": "FileBrowser Web UI",
        "category": "Storage",
        "ram_mb": 15,
        "port": 8080,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet filebrowser",
        "description": "Google Drive-style web file manager to upload, download, and stream files from your storage. Default login: admin / admin",
        "install": """
set -e
mkdir -p "$STORAGE_DIR" /opt/filebrowser
curl -fsSL https://raw.githubusercontent.com/filebrowser/get/master/get.sh | bash
cat <<EOF > /etc/systemd/system/filebrowser.service
[Unit]
Description=FileBrowser
After=network.target

[Service]
ExecStart=/usr/local/bin/filebrowser -a 0.0.0.0 -p 8080 -r "$STORAGE_DIR" -d /opt/filebrowser/filebrowser.db
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now filebrowser
echo "FileBrowser running on port 8080 pointing to $STORAGE_DIR (admin / admin)"
""",
        "uninstall": """
set -e
systemctl disable --now filebrowser 2>/dev/null || true
rm -f /etc/systemd/system/filebrowser.service /usr/local/bin/filebrowser
rm -rf /opt/filebrowser
systemctl daemon-reload
echo "FileBrowser uninstalled."
"""
    },
    {
        "id": "dufs",
        "name": "Dufs WebDAV & File Server",
        "category": "Storage",
        "ram_mb": 5,
        "port": 5000,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet dufs",
        "description": "Ultra-tiny (<5MB RAM) Rust file & WebDAV server with drag-and-drop folder uploads.",
        "install": """
set -e
mkdir -p "$STORAGE_DIR"
curl -fsSL https://github.com/sigoden/dufs/releases/download/v0.47.0/dufs-v0.47.0-aarch64-unknown-linux-musl.tar.gz -o /tmp/dufs.tar.gz
tar -xzf /tmp/dufs.tar.gz -C /usr/local/bin dufs
chmod +x /usr/local/bin/dufs
rm -f /tmp/dufs.tar.gz

cat <<EOF > /etc/systemd/system/dufs.service
[Unit]
Description=Dufs File Server
After=network.target

[Service]
ExecStart=/usr/local/bin/dufs "$STORAGE_DIR" -p 5000 -A
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now dufs
echo "Dufs running on port 5000 serving $STORAGE_DIR"
""",
        "uninstall": """
set -e
systemctl disable --now dufs 2>/dev/null || true
rm -f /etc/systemd/system/dufs.service /usr/local/bin/dufs
systemctl daemon-reload
echo "Dufs uninstalled."
"""
    },
    {
        "id": "copyparty",
        "name": "Copyparty Media & File Hub",
        "category": "Storage",
        "ram_mb": 22,
        "port": 3923,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet copyparty",
        "description": "Feature-packed single-file Python file server with zip downloads, WebDAV, media previews, and resumable uploads.",
        "install": """
set -e
mkdir -p /opt/copyparty "$STORAGE_DIR"
curl -fsSL https://github.com/9001/copyparty/releases/latest/download/copyparty-sfx.py -o /opt/copyparty/copyparty-sfx.py

cat <<EOF > /etc/systemd/system/copyparty.service
[Unit]
Description=Copyparty File Server
After=network.target

[Service]
ExecStart=/usr/bin/python3 /opt/copyparty/copyparty-sfx.py -p 3923 -v "$STORAGE_DIR::rw"
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now copyparty
echo "Copyparty running on port 3923 serving $STORAGE_DIR"
""",
        "uninstall": """
set -e
systemctl disable --now copyparty 2>/dev/null || true
rm -f /etc/systemd/system/copyparty.service
rm -rf /opt/copyparty
systemctl daemon-reload
echo "Copyparty uninstalled."
"""
    },
    {
        "id": "samba",
        "name": "Samba Network Share (SMB)",
        "category": "Storage",
        "ram_mb": 20,
        "port": None,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet smbd",
        "description": "Share your external drive over Windows, macOS, and Android file managers (\\\\<IP>\\OpenStick).",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq samba
mkdir -p "$STORAGE_DIR/shared"
chmod 777 "$STORAGE_DIR/shared"
sed -i '/\\[OpenStick\\]/,$d' /etc/samba/smb.conf
cat <<EOF >> /etc/samba/smb.conf

[OpenStick]
path = $STORAGE_DIR
browseable = yes
read only = no
guest ok = yes
force user = root
EOF
systemctl enable --now smbd
systemctl restart smbd
echo "Samba share [OpenStick] active at $STORAGE_DIR!"
""",
        "uninstall": """
set -e
systemctl disable --now smbd 2>/dev/null || true
apt-get purge -y -qq samba
echo "Samba uninstalled."
"""
    },
    {
        "id": "syncthing",
        "name": "Syncthing P2P Sync",
        "category": "Storage",
        "ram_mb": 40,
        "port": 8384,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet syncthing@root",
        "description": "Private peer-to-peer continuous folder sync between your phones, laptops, and external storage.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq syncthing
mkdir -p "$STORAGE_DIR/syncthing"
systemctl enable --now syncthing@root
sleep 2
sed -i 's/127.0.0.1:8384/0.0.0.0:8384/g' /root/.config/syncthing/config.xml 2>/dev/null || true
sed -i "s|/root/Sync|$STORAGE_DIR/syncthing|g" /root/.config/syncthing/config.xml 2>/dev/null || true
systemctl restart syncthing@root
echo "Syncthing running on port 8384 (sync folder: $STORAGE_DIR/syncthing)"
""",
        "uninstall": """
set -e
systemctl disable --now syncthing@root 2>/dev/null || true
apt-get purge -y -qq syncthing
echo "Syncthing uninstalled."
"""
    },
    {
        "id": "rclone",
        "name": "Rclone Cloud Sync & Mount",
        "category": "Storage",
        "ram_mb": 15,
        "port": None,
        "requires_hdd": True,
        "check_cmd": "command -v rclone >/dev/null 2>&1",
        "description": "Sync or backup external storage to Google Drive, OneDrive, S3, or WebDAV.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq rclone
echo "Rclone installed! Run 'rclone config' in SSH to link your cloud storage to $STORAGE_DIR."
""",
        "uninstall": """
set -e
apt-get purge -y -qq rclone
echo "Rclone uninstalled."
"""
    },
    {
        "id": "aria2",
        "name": "Aria2 + AriaNg Downloader",
        "category": "Downloads",
        "ram_mb": 18,
        "port": 8082,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet aria2",
        "description": "Ultra-lightweight HTTP/Magnet/Torrent downloader with web UI saving straight to your external storage.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq aria2 python3 unzip curl
mkdir -p "$STORAGE_DIR/downloads" /opt/ariang
curl -fsSL https://github.com/mayswind/AriaNg/releases/download/1.3.15/AriaNg-1.3.15.zip -o /tmp/ariang.zip
unzip -oq /tmp/ariang.zip -d /opt/ariang
rm -f /tmp/ariang.zip

cat <<EOF > /etc/systemd/system/aria2.service
[Unit]
Description=Aria2 RPC Daemon
After=network.target

[Service]
ExecStart=/usr/bin/aria2c --enable-rpc --rpc-listen-all=true --rpc-allow-origin-all --dir="$STORAGE_DIR/downloads" --max-concurrent-downloads=3 --disk-cache=16M
Restart=always

[Install]
WantedBy=multi-user.target
EOF

cat <<EOF > /etc/systemd/system/ariang-ui.service
[Unit]
Description=AriaNg Web UI
After=network.target

[Service]
ExecStart=/usr/bin/python3 -m http.server 8082 --directory /opt/ariang
Restart=always

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now aria2 ariang-ui
echo "AriaNg Web UI running on port 8082 (saving to $STORAGE_DIR/downloads)"
""",
        "uninstall": """
set -e
systemctl disable --now aria2 ariang-ui 2>/dev/null || true
rm -f /etc/systemd/system/aria2.service /etc/systemd/system/ariang-ui.service
rm -rf /opt/ariang
apt-get purge -y -qq aria2
systemctl daemon-reload
echo "Aria2 + AriaNg uninstalled."
"""
    },
    {
        "id": "transmission",
        "name": "Transmission BitTorrent",
        "category": "Downloads",
        "ram_mb": 28,
        "port": 9091,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet transmission-daemon",
        "description": "Lightweight headless BitTorrent client with built-in web UI saving to your external storage.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq transmission-daemon
systemctl stop transmission-daemon
mkdir -p "$STORAGE_DIR/torrents" "$STORAGE_DIR/torrents/incomplete"
chmod -R 777 "$STORAGE_DIR/torrents"
sed -i "s|\\"download-dir\\":.*|\\"download-dir\\": \\"$STORAGE_DIR/torrents\\",|g" /etc/transmission-daemon/settings.json
sed -i 's|"rpc-whitelist-enabled":.*|"rpc-whitelist-enabled": false,|g' /etc/transmission-daemon/settings.json
sed -i 's|"rpc-authentication-required":.*|"rpc-authentication-required": false,|g' /etc/transmission-daemon/settings.json
systemctl enable --now transmission-daemon
echo "Transmission running on port 9091 (saving to $STORAGE_DIR/torrents)"
""",
        "uninstall": """
set -e
systemctl disable --now transmission-daemon 2>/dev/null || true
apt-get purge -y -qq transmission-daemon
echo "Transmission uninstalled."
"""
    },
    {
        "id": "minidlna",
        "name": "MiniDLNA Media Server",
        "category": "Media",
        "ram_mb": 12,
        "port": 8200,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet minidlna",
        "description": "Streams movies, music, and photos from your external drive directly to Smart TVs, VLC, and Kodi.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq minidlna
mkdir -p "$STORAGE_DIR/media" "$STORAGE_DIR/cache/minidlna"
cat <<EOF > /etc/minidlna.conf
media_dir=$STORAGE_DIR/media
db_dir=$STORAGE_DIR/cache/minidlna
log_dir=/var/log/minidlna
friendly_name=OpenStick-Media
inotify=yes
EOF
systemctl enable --now minidlna
systemctl restart minidlna
echo "MiniDLNA active! Place media inside $STORAGE_DIR/media"
""",
        "uninstall": """
set -e
systemctl disable --now minidlna 2>/dev/null || true
apt-get purge -y -qq minidlna
echo "MiniDLNA uninstalled."
"""
    },
    {
        "id": "navidrome",
        "name": "Navidrome Music Server",
        "category": "Media",
        "ram_mb": 30,
        "port": 4533,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet navidrome",
        "description": "Self-hosted Spotify-like music server for MP3/FLAC files on your external storage (Subsonic compatible).",
        "install": """
set -e
mkdir -p /opt/navidrome "$STORAGE_DIR/music" "$STORAGE_DIR/cache/navidrome"
curl -fsSL https://github.com/navidrome/navidrome/releases/download/v0.64.0/navidrome_0.64.0_linux_arm64.tar.gz -o /tmp/navidrome.tar.gz
tar -xzf /tmp/navidrome.tar.gz -C /opt/navidrome
rm -f /tmp/navidrome.tar.gz

cat <<EOF > /etc/systemd/system/navidrome.service
[Unit]
Description=Navidrome Music Server
After=network.target

[Service]
ExecStart=/opt/navidrome/navidrome --musicfolder "$STORAGE_DIR/music" --datafolder "$STORAGE_DIR/cache/navidrome" --port 4533
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now navidrome
echo "Navidrome running on port 4533 (music folder: $STORAGE_DIR/music)"
""",
        "uninstall": """
set -e
systemctl disable --now navidrome 2>/dev/null || true
rm -f /etc/systemd/system/navidrome.service
rm -rf /opt/navidrome
systemctl daemon-reload
echo "Navidrome uninstalled."
"""
    },
    {
        "id": "memos",
        "name": "Memos Quick Notes",
        "category": "Productivity",
        "ram_mb": 25,
        "port": 5230,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet memos",
        "description": "Lightweight self-hosted note-taking and knowledge hub stored on your external storage.",
        "install": """
set -e
mkdir -p /opt/memos "$STORAGE_DIR/memos"
curl -fsSL https://github.com/usememos/memos/releases/download/v26.11.3/memos_26.11.3_linux_arm64.tar.gz -o /tmp/memos.tar.gz
tar -xzf /tmp/memos.tar.gz -C /opt/memos
rm -f /tmp/memos.tar.gz

cat <<EOF > /etc/systemd/system/memos.service
[Unit]
Description=Memos Note Server
After=network.target

[Service]
ExecStart=/opt/memos/memos --port 5230 --data "$STORAGE_DIR/memos"
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now memos
echo "Memos running on port 5230 (data: $STORAGE_DIR/memos)"
""",
        "uninstall": """
set -e
systemctl disable --now memos 2>/dev/null || true
rm -f /etc/systemd/system/memos.service
rm -rf /opt/memos
systemctl daemon-reload
echo "Memos uninstalled."
"""
    },
    {
        "id": "cloudflared",
        "name": "Cloudflare Tunnel",
        "category": "Network",
        "ram_mb": 25,
        "port": None,
        "requires_hdd": False,
        "check_cmd": "command -v cloudflared >/dev/null 2>&1",
        "description": "Bypass 4G LTE CGNAT and expose StickStore web apps securely over HTTPS without port forwarding.",
        "install": """
set -e
curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64 -o /usr/local/bin/cloudflared
chmod +x /usr/local/bin/cloudflared
echo "cloudflared installed! Run 'cloudflared tunnel --url http://localhost:8888' to test a quick public link."
""",
        "uninstall": """
set -e
systemctl disable --now cloudflared 2>/dev/null || true
rm -f /usr/local/bin/cloudflared
echo "Cloudflare Tunnel removed."
"""
    },
    {
        "id": "tailscale",
        "name": "Tailscale Mesh VPN",
        "category": "Network",
        "ram_mb": 22,
        "port": None,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet tailscaled",
        "description": "Access your OpenStick SSH, Samba, and web apps securely from anywhere without port forwarding.",
        "install": """
set -e
curl -fsSL https://tailscale.com/install.sh | sh
systemctl enable --now tailscaled
echo "Tailscale installed! Run 'sudo tailscale up' in SSH to link your account."
""",
        "uninstall": """
set -e
systemctl disable --now tailscaled 2>/dev/null || true
apt-get purge -y -qq tailscale
echo "Tailscale uninstalled."
"""
    },
    {
        "id": "wireguard",
        "name": "WireGuard Kernel VPN",
        "category": "Network",
        "ram_mb": 5,
        "port": None,
        "requires_hdd": False,
        "check_cmd": "command -v wg >/dev/null 2>&1",
        "description": "Ultra-fast, near-zero RAM kernel VPN tunnel for connecting your OpenStick to your home server or VPS.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq wireguard wireguard-tools
echo "WireGuard installed! Place your wg0.conf in /etc/wireguard/ and run 'wg-quick up wg0'."
""",
        "uninstall": """
set -e
wg-quick down wg0 2>/dev/null || true
apt-get purge -y -qq wireguard wireguard-tools
echo "WireGuard uninstalled."
"""
    },
    {
        "id": "adguard",
        "name": "AdGuard Home DNS Blocker",
        "category": "Network",
        "ram_mb": 40,
        "port": 3000,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet AdGuardHome",
        "description": "Network-wide ad & tracker blocking DNS server with a sleek web dashboard (setup on port 3000).",
        "install": """
set -e
mkdir -p /opt/AdGuardHome
curl -fsSL https://static.adtidy.org/adguardhome/release/AdGuardHome_linux_arm64.tar.gz -o /tmp/agh.tar.gz
tar -xzf /tmp/agh.tar.gz -C /opt
rm -f /tmp/agh.tar.gz
/opt/AdGuardHome/AdGuardHome -s install
echo "AdGuard Home installed! Complete setup at http://<IP>:3000"
""",
        "uninstall": """
set -e
/opt/AdGuardHome/AdGuardHome -s uninstall 2>/dev/null || true
rm -rf /opt/AdGuardHome
echo "AdGuard Home uninstalled."
"""
    },
    {
        "id": "gatus",
        "name": "Gatus Uptime Monitor",
        "category": "Network",
        "ram_mb": 15,
        "port": 8090,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet gatus",
        "description": "Automated health & uptime status dashboard for monitoring your local devices, routers, and websites.",
        "install": """
set -e
mkdir -p /opt/gatus/config
curl -fsSL https://github.com/TwiN/gatus/releases/download/v5.38.0/gatus-linux-arm64 -o /opt/gatus/gatus
chmod +x /opt/gatus/gatus

cat <<EOF > /opt/gatus/config/config.yaml
web:
  port: 8090
endpoints:
  - name: StickStore
    url: "http://127.0.0.1:8888"
    interval: 60s
    conditions:
      - "[STATUS] == 200"
  - name: Internet DNS
    url: "https://1.1.1.1"
    interval: 60s
    conditions:
      - "[STATUS] == 200"
EOF

cat <<EOF > /etc/systemd/system/gatus.service
[Unit]
Description=Gatus Uptime Monitor
After=network.target

[Service]
WorkingDirectory=/opt/gatus
ExecStart=/opt/gatus/gatus
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now gatus
echo "Gatus status page running on port 8090"
""",
        "uninstall": """
set -e
systemctl disable --now gatus 2>/dev/null || true
rm -f /etc/systemd/system/gatus.service
rm -rf /opt/gatus
systemctl daemon-reload
echo "Gatus uninstalled."
"""
    },
    {
        "id": "caddy",
        "name": "Caddy Reverse Proxy",
        "category": "Network",
        "ram_mb": 20,
        "port": 80,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet caddy",
        "description": "Modern web server and reverse proxy with automatic HTTPS certificates.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq caddy
systemctl enable --now caddy
echo "Caddy running on port 80"
""",
        "uninstall": """
set -e
systemctl disable --now caddy 2>/dev/null || true
apt-get purge -y -qq caddy
echo "Caddy uninstalled."
"""
    },
    {
        "id": "gotify",
        "name": "Gotify Push Notifications",
        "category": "IoT & Hardware",
        "ram_mb": 12,
        "port": 8070,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet gotify",
        "description": "Self-hosted push notification server (Android app + REST API) for alerts, scripts, and 4G SMS forwarding.",
        "install": """
set -e
apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq unzip
mkdir -p /opt/gotify
curl -fsSL https://github.com/gotify/server/releases/latest/download/gotify-linux-arm64.zip -o /tmp/gotify.zip
unzip -oq /tmp/gotify.zip -d /opt/gotify
chmod +x /opt/gotify/gotify-linux-arm64
rm -f /tmp/gotify.zip

cat <<EOF > /etc/systemd/system/gotify.service
[Unit]
Description=Gotify Push Server
After=network.target

[Service]
WorkingDirectory=/opt/gotify
Environment="GOTIFY_SERVER_PORT=8070"
ExecStart=/opt/gotify/gotify-linux-arm64
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now gotify
echo "Gotify running on port 8070 (default login: admin / admin)"
""",
        "uninstall": """
set -e
systemctl disable --now gotify 2>/dev/null || true
rm -f /etc/systemd/system/gotify.service
rm -rf /opt/gotify
systemctl daemon-reload
echo "Gotify uninstalled."
"""
    },
    {
        "id": "mosquitto",
        "name": "Mosquitto MQTT Broker",
        "category": "IoT & Hardware",
        "ram_mb": 5,
        "port": None,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet mosquitto",
        "description": "Ultra-lightweight MQTT message broker for ESP32, ESP8266, Tasmota, and smart home sensors.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq mosquitto mosquitto-clients
cat <<EOF > /etc/mosquitto/conf.d/openstick.conf
listener 1883 0.0.0.0
allow_anonymous true
EOF
systemctl enable --now mosquitto
systemctl restart mosquitto
echo "Mosquitto MQTT listening on port 1883"
""",
        "uninstall": """
set -e
systemctl disable --now mosquitto 2>/dev/null || true
apt-get purge -y -qq mosquitto mosquitto-clients
echo "Mosquitto uninstalled."
"""
    },
    {
        "id": "gammu-sms",
        "name": "4G Modem SMS Tools (Gammu)",
        "category": "IoT & Hardware",
        "ram_mb": 8,
        "port": None,
        "requires_hdd": False,
        "check_cmd": "command -v gammu >/dev/null 2>&1",
        "description": "Send and read SMS messages directly using the OpenStick's onboard 4G LTE SIM slot.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq gammu gammu-smsd
echo "Gammu installed! Configure /etc/gammurc for your modem AT port."
""",
        "uninstall": """
set -e
apt-get purge -y -qq gammu gammu-smsd
echo "Gammu uninstalled."
"""
    },
    {
        "id": "ttyd",
        "name": "ttyd Web Terminal",
        "category": "System",
        "ram_mb": 8,
        "port": 7681,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet ttyd",
        "description": "Access a full OpenStick Linux terminal right from any web browser without an SSH client.",
        "install": """
set -e
curl -fsSL https://github.com/tsl0922/ttyd/releases/download/1.7.7/ttyd.aarch64 -o /usr/local/bin/ttyd
chmod +x /usr/local/bin/ttyd

cat <<EOF > /etc/systemd/system/ttyd.service
[Unit]
Description=ttyd Web Terminal
After=network.target

[Service]
ExecStart=/usr/local/bin/ttyd -W -p 7681 login
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now ttyd
echo "ttyd Web Terminal running on port 7681"
""",
        "uninstall": """
set -e
systemctl disable --now ttyd 2>/dev/null || true
rm -f /etc/systemd/system/ttyd.service /usr/local/bin/ttyd
systemctl daemon-reload
echo "ttyd uninstalled."
"""
    },
    {
        "id": "cockpit",
        "name": "Cockpit Web Admin",
        "category": "System",
        "ram_mb": 35,
        "port": 9090,
        "requires_hdd": False,
        "check_cmd": "systemctl is-active --quiet cockpit.socket",
        "description": "Full web dashboard for CPU/RAM graphs, Linux terminal, systemd services, and disk mounts (HTTPS port 9090).",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends cockpit
systemctl enable --now cockpit.socket
echo "Cockpit running at https://<IP>:9090"
""",
        "uninstall": """
set -e
systemctl disable --now cockpit.socket 2>/dev/null || true
apt-get purge -y -qq cockpit
echo "Cockpit uninstalled."
"""
    },
    {
        "id": "hd-idle",
        "name": "HDD Auto Spin-Down (Low Power)",
        "category": "System",
        "ram_mb": 2,
        "port": None,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet hd-idle",
        "description": "Automatically puts your external USB HDD into standby spin-down mode after 10 minutes of inactivity.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq hd-idle
cat <<EOF > /etc/default/hd-idle
START_HD_IDLE=true
HD_IDLE_OPTS="-i 600"
EOF
systemctl enable --now hd-idle
systemctl restart hd-idle
echo "hd-idle active! USB drives will spin down after 10 minutes idle."
""",
        "uninstall": """
set -e
systemctl disable --now hd-idle 2>/dev/null || true
apt-get purge -y -qq hd-idle
echo "hd-idle uninstalled."
"""
    }
]

APP_MAP = {app["id"]: app for app in APPS}

# ==============================================================================
# 2. EMBEDDED SINGLE-PAGE APP STORE UI (WITH EXTERNAL STORAGE PROMPT MODAL)
# ==============================================================================
HTML_UI = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>StickStore — OpenStick App Store</title>
  <style>
    :root { --bg: #0b1120; --card: #1e293b; --border: #334155; --text: #f8fafc; --muted: #94a3b8; --blue: #3b82f6; --green: #10b981; --red: #ef4444; --amber: #f59e0b; }
    * { box-sizing: border-box; }
    body { font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 20px; }
    .container { max-width: 1040px; margin: 0 auto; }
    header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; border-bottom: 1px solid var(--border); padding-bottom: 16px; }
    .title h1 { margin: 0; font-size: 1.5rem; display: flex; align-items: center; gap: 8px; }
    .title span { font-size: 0.75rem; background: #1d4ed8; padding: 2px 8px; border-radius: 99px; }
    .stats { display: flex; gap: 10px; flex-wrap: wrap; }
    .pill { background: var(--card); border: 1px solid var(--border); padding: 6px 12px; border-radius: 8px; font-size: 0.85rem; }
    .pill.ok { border-color: #059669; color: #34d399; }
    .pill.warn { border-color: #d97706; color: #fbbf24; }
    .controls { display: flex; flex-wrap: wrap; gap: 10px; margin: 20px 0; }
    input[type="search"], input[type="text"], select { padding: 10px 14px; border-radius: 8px; border: 1px solid var(--border); background: var(--bg); color: var(--text); font-size: 0.92rem; }
    input[type="search"] { flex: 1; min-width: 220px; background: var(--card); }
    .tabs { display: flex; gap: 6px; flex-wrap: wrap; }
    .tab { background: var(--card); color: var(--muted); border: 1px solid var(--border); padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 0.85rem; }
    .tab.active { background: var(--blue); color: white; border-color: var(--blue); font-weight: 600; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 16px; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px; display: flex; flex-direction: column; justify-content: space-between; }
    .card:hover { border-color: #475569; }
    .card-top { display: flex; justify-content: space-between; align-items: start; gap: 8px; }
    .card h3 { margin: 0; font-size: 1.1rem; }
    .status-dot { font-size: 0.72rem; padding: 3px 8px; border-radius: 99px; font-weight: 600; white-space: nowrap; }
    .status-installed { background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.4); }
    .status-avail { background: rgba(148, 163, 184, 0.12); color: var(--muted); }
    .meta { font-size: 0.8rem; color: var(--muted); margin: 8px 0 10px 0; }
    .desc { font-size: 0.88rem; color: #cbd5e1; line-height: 1.45; margin: 0 0 16px 0; }
    .actions { display: flex; gap: 8px; }
    button.btn { flex: 1; padding: 9px 12px; border: none; border-radius: 8px; font-weight: 600; font-size: 0.88rem; cursor: pointer; }
    button.btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .btn-install { background: var(--blue); color: white; }
    .btn-open { background: var(--green); color: #022c22; }
    .btn-remove { background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); }
    .btn-cancel { background: #334155; color: var(--text); }
    #console-box { display: none; background: #020617; border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 20px; }
    #console-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; font-size: 0.85rem; color: #38bdf8; }
    #console-log { margin: 0; font-family: monospace; font-size: 0.8rem; color: #e2e8f0; white-space: pre-wrap; max-height: 240px; overflow-y: auto; }

    /* Storage Selection Modal */
    .modal-backdrop { display: none; position: fixed; inset: 0; background: rgba(2, 6, 23, 0.8); z-index: 50; align-items: center; justify-content: center; padding: 16px; }
    .modal { background: var(--card); border: 1px solid var(--border); border-radius: 14px; max-width: 460px; width: 100%; padding: 22px; box-shadow: 0 20px 40px rgba(0,0,0,0.5); }
    .modal h2 { margin: 0 0 8px 0; font-size: 1.2rem; }
    .modal p { font-size: 0.88rem; color: #cbd5e1; margin: 0 0 14px 0; line-height: 1.45; }
    .alert-box { background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.45); color: #fcd34d; padding: 10px 12px; border-radius: 8px; font-size: 0.83rem; margin-bottom: 14px; line-height: 1.4; }
    .alert-ok { background: rgba(16, 185, 129, 0.12); border: 1px solid rgba(16, 185, 129, 0.4); color: #6ee7b7; padding: 10px 12px; border-radius: 8px; font-size: 0.83rem; margin-bottom: 14px; }
    .field-group { display: flex; flex-direction: column; gap: 6px; margin-bottom: 16px; }
    .field-group label { font-size: 0.82rem; color: var(--muted); font-weight: 600; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="title">
        <h1>StickStore <span>OpenStick ARM64 • 24 Apps</span></h1>
        <small style="color:var(--muted);">One-click native apps tuned for 512MB RAM &amp; External Storage</small>
      </div>
      <div class="stats" id="stats-bar">
        <div class="pill">Loading system info...</div>
      </div>
    </header>

    <div class="controls">
      <input type="search" id="search" placeholder="Search 24 apps (e.g., torrent, media, vpn, terminal, notes)..." oninput="renderApps()" />
      <div class="tabs" id="category-tabs"></div>
    </div>

    <div id="console-box">
      <div id="console-header">
        <strong id="console-title">Output</strong>
        <button onclick="document.getElementById('console-box').style.display='none'" style="background:none;border:none;color:#94a3b8;cursor:pointer;">✕ Close</button>
      </div>
      <pre id="console-log"></pre>
    </div>

    <div class="grid" id="app-grid"></div>
  </div>

  <!-- External Storage Confirmation Modal -->
  <div class="modal-backdrop" id="install-modal">
    <div class="modal">
      <h2 id="modal-title">Install App</h2>
      <p id="modal-desc"></p>
      <div id="modal-storage-alert"></div>
      <div class="field-group" id="modal-path-section">
        <label for="storage-preset">Select Storage Location:</label>
        <select id="storage-preset" onchange="onPresetChange()">
          <option value="/mnt/hdd">/mnt/hdd (Default External HDD / USB)</option>
          <option value="custom">Custom external mount path...</option>
          <option value="/opt/stickstore_data">/opt/stickstore_data (Internal 4GB Flash - Not Recommended)</option>
        </select>
        <input type="text" id="storage-path" value="/mnt/hdd" placeholder="/mnt/usb" style="margin-top:6px;" />
      </div>
      <div class="actions">
        <button class="btn btn-cancel" onclick="closeModal()">Cancel</button>
        <button class="btn btn-install" id="modal-confirm-btn" onclick="confirmInstall()">Confirm &amp; Install</button>
      </div>
    </div>
  </div>

  <script>
    let allApps = [];
    let sysStats = {};
    let currentCategory = 'All';
    let busy = false;
    let pendingApp = null;

    async function fetchState() {
      const res = await fetch('/api/state');
      const data = await res.json();
      allApps = data.apps;
      sysStats = data.stats;

      const extCount = sysStats.external_mounts ? sysStats.external_mounts.length : 0;
      const hddClass = extCount > 0 ? 'ok' : 'warn';
      const hddText = extCount > 0
        ? `External: ${sysStats.external_mounts[0].path} (${sysStats.external_mounts[0].free_gb} GB free)`
        : 'No External Storage Mounted';

      document.getElementById('stats-bar').innerHTML = `
        <div class="pill">RAM Free: <strong>${sysStats.ram_free_mb}</strong> / ${sysStats.ram_total_mb} MB</div>
        <div class="pill ${hddClass}">${hddText}</div>
        <div class="pill">CPU Temp: <strong>${sysStats.cpu_temp}°C</strong></div>
      `;

      renderTabs();
      renderApps();
    }

    function renderTabs() {
      const cats = ['All', 'Installed', ...new Set(allApps.map(a => a.category))];
      document.getElementById('category-tabs').innerHTML = cats.map(c =>
        `<button class="tab ${c === currentCategory ? 'active' : ''}" onclick="setCat('${c}')">${c}</button>`
      ).join('');
    }

    function setCat(cat) {
      currentCategory = cat;
      renderTabs();
      renderApps();
    }

    function renderApps() {
      const q = document.getElementById('search').value.toLowerCase();
      const filtered = allApps.filter(app => {
        const matchCat = currentCategory === 'All'
          || (currentCategory === 'Installed' && app.installed)
          || app.category === currentCategory;
        const matchQuery = app.name.toLowerCase().includes(q) || app.description.toLowerCase().includes(q);
        return matchCat && matchQuery;
      });

      const host = window.location.hostname;
      document.getElementById('app-grid').innerHTML = filtered.map(app => {
        const openProto = app.id === 'cockpit' ? 'https:' : 'http:';
        const openBtn = (app.installed && app.port)
          ? `<button class="btn btn-open" onclick="window.open('${openProto}//${host}:${app.port}', '_blank')">Open UI</button>`
          : '';
        const actionBtn = app.installed
          ? `<button class="btn btn-remove" ${busy ? 'disabled' : ''} onclick="triggerUninstall('${app.id}', '${app.name}')">Uninstall</button>`
          : `<button class="btn btn-install" ${busy ? 'disabled' : ''} onclick="openInstallModal('${app.id}')">Install</button>`;

        return `
          <div class="card">
            <div>
              <div class="card-top">
                <h3>${app.name}</h3>
                <span class="status-dot ${app.installed ? 'status-installed' : 'status-avail'}">
                  ${app.installed ? '● Installed' : 'Available'}
                </span>
              </div>
              <div class="meta">${app.category} • ~${app.ram_mb} MB RAM ${app.requires_hdd ? '• External Storage' : ''}</div>
              <p class="desc">${app.description}</p>
            </div>
            <div class="actions">${openBtn}${actionBtn}</div>
          </div>
        `;
      }).join('');
    }

    function openInstallModal(appId) {
      if (busy) return;
      pendingApp = allApps.find(a => a.id === appId);
      if (!pendingApp) return;

      document.getElementById('modal-title').innerText = `Install ${pendingApp.name}`;
      document.getElementById('modal-desc').innerText = pendingApp.description;

      const mounts = sysStats.external_mounts || [];
      const preset = document.getElementById('storage-preset');
      const pathInput = document.getElementById('storage-path');
      const alertBox = document.getElementById('modal-storage-alert');
      const pathSection = document.getElementById('modal-path-section');

      preset.innerHTML = '';
      mounts.forEach(m => {
        const opt = document.createElement('option');
        opt.value = m.path;
        opt.text = `${m.path} (External Drive — ${m.free_gb} GB free)`;
        preset.appendChild(opt);
      });

      const customOpt = document.createElement('option');
      customOpt.value = 'custom';
      customOpt.text = 'Enter custom external path...';
      preset.appendChild(customOpt);

      const internalOpt = document.createElement('option');
      internalOpt.value = '/opt/stickstore_data';
      internalOpt.text = '/opt/stickstore_data (Internal 4GB eMMC — Not Recommended)';
      preset.appendChild(internalOpt);

      if (mounts.length > 0) {
        preset.value = mounts[0].path;
        pathInput.value = mounts[0].path;
        alertBox.className = 'alert-ok';
        alertBox.innerHTML = `<strong>External storage detected:</strong> App data will be stored safely on <code>${mounts[0].path}</code> (${mounts[0].free_gb} GB available).`;
      } else {
        preset.value = '/mnt/hdd';
        pathInput.value = '/mnt/hdd';
        if (pendingApp.requires_hdd) {
          alertBox.className = 'alert-box';
          alertBox.innerHTML = `<strong>No external HDD/USB detected!</strong> This app stores media or downloads and can quickly fill the OpenStick's 4GB internal flash. Please connect/mount your external drive to <code>/mnt/hdd</code> first, or choose a storage path below.`;
        } else {
          alertBox.className = 'alert-ok';
          alertBox.innerHTML = `This lightweight system/network tool installs directly on the system without needing large external storage.`;
        }
      }

      pathSection.style.display = (pendingApp.requires_hdd || pendingApp.id === 'zram-swap') ? 'flex' : 'none';
      document.getElementById('install-modal').style.display = 'flex';
    }

    function onPresetChange() {
      const val = document.getElementById('storage-preset').value;
      const pathInput = document.getElementById('storage-path');
      if (val !== 'custom') {
        pathInput.value = val;
      } else {
        pathInput.focus();
      }
    }

    function closeModal() {
      document.getElementById('install-modal').style.display = 'none';
      pendingApp = null;
    }

    async function confirmInstall() {
      if (!pendingApp) return;
      const app = pendingApp;
      const storageDir = document.getElementById('storage-path').value.trim() || '/mnt/hdd';
      closeModal();
      await runAction('install', app.id, app.name, storageDir);
    }

    async function triggerUninstall(id, name) {
      if (busy) return;
      if (!confirm(`Uninstall ${name}? (Your files on external storage will not be deleted)`)) return;
      await runAction('uninstall', id, name, '/mnt/hdd');
    }

    async function runAction(action, id, name, storageDir) {
      busy = true;
      renderApps();

      const box = document.getElementById('console-box');
      const log = document.getElementById('console-log');
      document.getElementById('console-title').innerText = `${action.toUpperCase()}: ${name} (Storage: ${storageDir})`;
      box.style.display = 'block';
      log.innerText = `Running ${action} script for ${name} using storage path ${storageDir}...\\n`;

      try {
        const res = await fetch(`/api/${action}/${id}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ storage_dir: storageDir })
        });
        const data = await res.json();
        log.innerText += '\\n' + (data.log || data.error || 'Finished.');
      } catch (err) {
        log.innerText += '\\nNetwork error: ' + err;
      }

      busy = false;
      await fetchState();
    }

    fetchState();
  </script>
</body>
</html>
"""

# ==============================================================================
# 3. BACKEND HTTP SERVER & EXTERNAL STORAGE DETECTOR
# ==============================================================================
def get_external_mounts():
    mounts = []
    seen = set()
    try:
        with open("/proc/mounts") as f:
            for line in f:
                parts = line.split()
                if len(parts) < 3:
                    continue
                dev, mnt, fstype = parts[0], parts[1], parts[2]
                is_external_dev = dev.startswith("/dev/sd") or dev.startswith("/dev/mapper/") or dev.startswith("/dev/nvme")
                is_external_dir = mnt.startswith("/mnt/") or mnt.startswith("/media/")
                if (is_external_dev or is_external_dir) and mnt not in seen and mnt != "/":
                    seen.add(mnt)
                    st = os.statvfs(mnt)
                    free_gb = round((st.f_bavail * st.f_frsize) / (1024 ** 3), 1)
                    total_gb = round((st.f_blocks * st.f_frsize) / (1024 ** 3), 1)
                    mounts.append({"device": dev, "path": mnt, "free_gb": free_gb, "total_gb": total_gb})
    except Exception:
        pass
    return mounts

def get_system_stats():
    stats = {"ram_total_mb": 0, "ram_free_mb": 0, "external_mounts": [], "cpu_temp": "?"}
    try:
        with open("/proc/meminfo") as f:
            mem = dict(line.split(":") for line in f if ":" in line)
        stats["ram_total_mb"] = int(mem["MemTotal"].strip().split()[0]) // 1024
        stats["ram_free_mb"] = int(mem["MemAvailable"].strip().split()[0]) // 1024
    except Exception:
        pass

    stats["external_mounts"] = get_external_mounts()

    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            raw = int(f.read().strip())
            stats["cpu_temp"] = round(raw / 1000 if raw > 1000 else raw, 1)
    except Exception:
        pass

    return stats

def check_installed(app):
    res = subprocess.run(["bash", "-c", app["check_cmd"]], capture_output=True)
    return res.returncode == 0

class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True

class StickStoreHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            body = HTML_UI.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/state":
            app_list = []
            for app in APPS:
                item = {k: v for k, v in app.items() if k not in ("install", "uninstall", "check_cmd")}
                item["installed"] = check_installed(app)
                app_list.append(item)
            self._send_json({"stats": get_system_stats(), "apps": app_list})
        else:
            self.send_error(404)

    def do_POST(self):
        parts = self.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] in ("install", "uninstall"):
            action, app_id = parts[1], parts[2]
            app = APP_MAP.get(app_id)
            if not app:
                return self._send_json({"success": False, "error": "Unknown app ID"}, 404)

            content_len = int(self.headers.get("Content-Length", 0))
            storage_dir = "/mnt/hdd"
            if content_len > 0:
                try:
                    payload = json.loads(self.rfile.read(content_len).decode("utf-8"))
                    candidate = payload.get("storage_dir", "").strip()
                    if candidate.startswith("/") and ".." not in candidate:
                        storage_dir = candidate.rstrip("/") or "/mnt/hdd"
                except Exception:
                    pass

            if not INSTALL_LOCK.acquire(blocking=False):
                return self._send_json({"success": False, "error": "Another installation is already running."}, 429)

            try:
                env = os.environ.copy()
                env["STORAGE_DIR"] = storage_dir
                proc = subprocess.run(
                    ["bash", "-c", app[action]],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=600
                )
                self._send_json({
                    "success": proc.returncode == 0,
                    "log": (proc.stdout + "\n" + proc.stderr).strip()
                })
            except subprocess.TimeoutExpired:
                self._send_json({"success": False, "error": "Script timed out after 10 minutes."}, 500)
            finally:
                INSTALL_LOCK.release()
        else:
            self.send_error(404)

if __name__ == "__main__":
    if os.geteuid() != 0:
        print("Warning: Run with sudo (sudo python3 stickstore.py) so apt and systemd can install apps.")
    print(f"StickStore running! Open http://0.0.0.0:{PORT} in your browser.")
    ThreadedHTTPServer(("0.0.0.0", PORT), StickStoreHandler).serve_forever()
