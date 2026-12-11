#!/usr/bin/env python3
"""
StickStore - All-in-One Lightweight App Store for OpenStick (MSM8916 Debian ARM64)
Zero external Python dependencies. Uses <15 MB RAM.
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
# 1. CURATED OPENSTICK APP CATALOG + SELF-CONTAINED INSTALL / UNINSTALL SCRIPTS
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
        "description": "Compresses RAM in memory (ZRAM) + adds 1GB swap on /mnt/hdd (if mounted) to prevent out-of-memory freezes.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq zram-tools
echo -e "ALGO=lz4\\nPERCENT=50" > /etc/default/zramswap
systemctl enable --now zramswap || service zramswap restart
if mountpoint -q /mnt/hdd && [ ! -f /mnt/hdd/.swapfile ]; then
    fallocate -l 1G /mnt/hdd/.swapfile
    chmod 600 /mnt/hdd/.swapfile
    mkswap /mnt/hdd/.swapfile
    swapon /mnt/hdd/.swapfile
fi
echo "Memory Booster active!"
""",
        "uninstall": """
set -e
swapoff /mnt/hdd/.swapfile 2>/dev/null || true
rm -f /mnt/hdd/.swapfile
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
        "description": "Google Drive-style web file manager to upload, download, and stream files from /mnt/hdd. Default login: admin / admin",
        "install": """
set -e
mkdir -p /mnt/hdd /opt/filebrowser
curl -fsSL https://raw.githubusercontent.com/filebrowser/get/master/get.sh | bash
cat <<EOF > /etc/systemd/system/filebrowser.service
[Unit]
Description=FileBrowser
After=network.target

[Service]
ExecStart=/usr/local/bin/filebrowser -a 0.0.0.0 -p 8080 -r /mnt/hdd -d /opt/filebrowser/filebrowser.db
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now filebrowser
echo "FileBrowser running on port 8080 (admin / admin)"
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
        "id": "samba",
        "name": "Samba Network Share (SMB)",
        "category": "Storage",
        "ram_mb": 20,
        "port": None,
        "requires_hdd": True,
        "check_cmd": "systemctl is-active --quiet smbd",
        "description": "Share /mnt/hdd over Windows, macOS, and Android file managers (\\\\<IP>\\OpenStick).",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq samba
mkdir -p /mnt/hdd/shared
chmod 777 /mnt/hdd/shared
if ! grep -q "\\[OpenStick\\]" /etc/samba/smb.conf; then
cat <<EOF >> /etc/samba/smb.conf

[OpenStick]
path = /mnt/hdd
browseable = yes
read only = no
guest ok = yes
force user = root
EOF
fi
systemctl enable --now smbd
systemctl restart smbd
echo "Samba share [OpenStick] active!"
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
        "description": "Private peer-to-peer continuous folder sync between your phones, laptops, and /mnt/hdd.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq syncthing
mkdir -p /mnt/hdd/syncthing
systemctl enable --now syncthing@root
sleep 2
sed -i 's/127.0.0.1:8384/0.0.0.0:8384/g' /root/.config/syncthing/config.xml 2>/dev/null || true
systemctl restart syncthing@root
echo "Syncthing running on port 8384"
""",
        "uninstall": """
set -e
systemctl disable --now syncthing@root 2>/dev/null || true
apt-get purge -y -qq syncthing
echo "Syncthing uninstalled."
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
        "description": "Ultra-lightweight HTTP/Magnet/Torrent downloader with web UI saving straight to /mnt/hdd/downloads.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq aria2 python3 unzip curl
mkdir -p /mnt/hdd/downloads /opt/ariang
curl -fsSL https://github.com/mayswind/AriaNg/releases/download/1.3.7/AriaNg-1.3.7.zip -o /tmp/ariang.zip
unzip -oq /tmp/ariang.zip -d /opt/ariang
rm -f /tmp/ariang.zip

cat <<EOF > /etc/systemd/system/aria2.service
[Unit]
Description=Aria2 RPC Daemon
After=network.target

[Service]
ExecStart=/usr/bin/aria2c --enable-rpc --rpc-listen-all=true --rpc-allow-origin-all --dir=/mnt/hdd/downloads --max-concurrent-downloads=3 --disk-cache=16M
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
echo "AriaNg Web UI running on port 8082"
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
        "description": "Lightweight headless BitTorrent client with built-in web UI saving to /mnt/hdd/torrents.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq transmission-daemon
systemctl stop transmission-daemon
mkdir -p /mnt/hdd/torrents /mnt/hdd/torrents/incomplete
sed -i 's|"download-dir":.*|"download-dir": "/mnt/hdd/torrents",|g' /etc/transmission-daemon/settings.json
sed -i 's|"rpc-whitelist-enabled":.*|"rpc-whitelist-enabled": false,|g' /etc/transmission-daemon/settings.json
sed -i 's|"rpc-authentication-required":.*|"rpc-authentication-required": false,|g' /etc/transmission-daemon/settings.json
systemctl enable --now transmission-daemon
echo "Transmission running on port 9091"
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
        "description": "Streams movies, music, and photos from /mnt/hdd/media directly to Smart TVs, VLC, and Kodi.",
        "install": """
set -e
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq minidlna
mkdir -p /mnt/hdd/media /mnt/hdd/cache/minidlna
cat <<EOF > /etc/minidlna.conf
media_dir=/mnt/hdd/media
db_dir=/mnt/hdd/cache/minidlna
log_dir=/var/log/minidlna
friendly_name=OpenStick-Media
inotify=yes
EOF
systemctl enable --now minidlna
systemctl restart minidlna
echo "MiniDLNA active! Place media inside /mnt/hdd/media"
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
        "description": "Self-hosted Spotify-like music server for MP3/FLAC files in /mnt/hdd/music (Subsonic app compatible).",
        "install": """
set -e
mkdir -p /opt/navidrome /mnt/hdd/music /mnt/hdd/cache/navidrome
curl -fsSL https://github.com/navidrome/navidrome/releases/download/v0.53.3/navidrome_0.53.3_linux_arm64.tar.gz -o /tmp/navidrome.tar.gz
tar -xzf /tmp/navidrome.tar.gz -C /opt/navidrome
rm -f /tmp/navidrome.tar.gz

cat <<EOF > /etc/systemd/system/navidrome.service
[Unit]
Description=Navidrome Music Server
After=network.target

[Service]
ExecStart=/opt/navidrome/navidrome --musicfolder /mnt/hdd/music --datafolder /mnt/hdd/cache/navidrome --port 4533
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now navidrome
echo "Navidrome running on port 4533"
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
# 2. EMBEDDED SINGLE-PAGE APP STORE UI
# ==============================================================================
HTML_UI = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>StickStore — OpenStick App Store</title>
  <style>
    :root { --bg: #0b1120; --card: #1e293b; --border: #334155; --text: #f8fafc; --muted: #94a3b8; --blue: #3b82f6; --green: #10b981; --red: #ef4444; }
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
    input[type="search"] { flex: 1; min-width: 220px; padding: 10px 14px; border-radius: 8px; border: 1px solid var(--border); background: var(--card); color: var(--text); font-size: 0.95rem; }
    .tabs { display: flex; gap: 6px; flex-wrap: wrap; }
    .tab { background: var(--card); color: var(--muted); border: 1px solid var(--border); padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 0.85rem; }
    .tab.active { background: var(--blue); color: white; border-color: var(--blue); font-weight: 600; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 16px; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px; display: flex; flex-direction: column; justify-content: space-between; transition: transform 0.1s; }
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
    #console-box { display: none; background: #020617; border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 20px; }
    #console-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; font-size: 0.85rem; color: #38bdf8; }
    #console-log { margin: 0; font-family: monospace; font-size: 0.8rem; color: #e2e8f0; white-space: pre-wrap; max-height: 240px; overflow-y: auto; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="title">
        <h1>StickStore <span>OpenStick ARM64</span></h1>
        <small style="color:var(--muted);">One-click native apps tuned for 512MB RAM &amp; /mnt/hdd</small>
      </div>
      <div class="stats" id="stats-bar">
        <div class="pill">Loading system info...</div>
      </div>
    </header>

    <div class="controls">
      <input type="search" id="search" placeholder="Search apps (e.g., torrent, media, vpn, sms)..." oninput="renderApps()" />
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

  <script>
    let allApps = [];
    let currentCategory = 'All';
    let busy = false;

    async function fetchState() {
      const res = await fetch('/api/state');
      const data = await res.json();
      allApps = data.apps;
      const s = data.stats;

      const hddClass = s.hdd_mounted ? 'ok' : 'warn';
      const hddText = s.hdd_mounted ? `/mnt/hdd Mounted (${s.hdd_free_gb} GB free)` : '/mnt/hdd Not Mounted';
      document.getElementById('stats-bar').innerHTML = `
        <div class="pill">RAM Free: <strong>${s.ram_free_mb}</strong> / ${s.ram_total_mb} MB</div>
        <div class="pill ${hddClass}">${hddText}</div>
        <div class="pill">CPU Temp: <strong>${s.cpu_temp}°C</strong></div>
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
      const proto = window.location.protocol;
      document.getElementById('app-grid').innerHTML = filtered.map(app => {
        const openProto = app.id === 'cockpit' ? 'https:' : 'http:';
        const openBtn = (app.installed && app.port)
          ? `<button class="btn btn-open" onclick="window.open('${openProto}//${host}:${app.port}', '_blank')">Open UI</button>`
          : '';
        const actionBtn = app.installed
          ? `<button class="btn btn-remove" ${busy ? 'disabled' : ''} onclick="triggerAction('uninstall', '${app.id}', '${app.name}')">Uninstall</button>`
          : `<button class="btn btn-install" ${busy ? 'disabled' : ''} onclick="triggerAction('install', '${app.id}', '${app.name}')">Install</button>`;

        return `
          <div class="card">
            <div>
              <div class="card-top">
                <h3>${app.name}</h3>
                <span class="status-dot ${app.installed ? 'status-installed' : 'status-avail'}">
                  ${app.installed ? '● Installed' : 'Available'}
                </span>
              </div>
              <div class="meta">${app.category} • ~${app.ram_mb} MB RAM ${app.requires_hdd ? '• Uses /mnt/hdd' : ''}</div>
              <p class="desc">${app.description}</p>
            </div>
            <div class="actions">${openBtn}${actionBtn}</div>
          </div>
        `;
      }).join('');
    }

    async function triggerAction(action, id, name) {
      if (busy) return;
      if (action === 'uninstall' && !confirm(`Uninstall ${name}?`)) return;
      busy = true;
      renderApps();

      const box = document.getElementById('console-box');
      const log = document.getElementById('console-log');
      document.getElementById('console-title').innerText = `${action.toUpperCase()}: ${name}`;
      box.style.display = 'block';
      log.innerText = `Running ${action} script for ${name}... (this may take 15-60 seconds on 4G/Wi-Fi)\\n`;

      try {
        const res = await fetch(`/api/${action}/${id}`, { method: 'POST' });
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
# 3. BACKEND HTTP SERVER & SYSTEM MONITOR
# ==============================================================================
def get_system_stats():
    stats = {"ram_total_mb": 0, "ram_free_mb": 0, "hdd_mounted": False, "hdd_free_gb": 0, "cpu_temp": "?"}
    try:
        with open("/proc/meminfo") as f:
            mem = dict(line.split(":") for line in f if ":" in line)
        stats["ram_total_mb"] = int(mem["MemTotal"].strip().split()[0]) // 1024
        stats["ram_free_mb"] = int(mem["MemAvailable"].strip().split()[0]) // 1024
    except Exception:
        pass

    if os.path.ismount("/mnt/hdd"):
        stats["hdd_mounted"] = True
        st = os.statvfs("/mnt/hdd")
        stats["hdd_free_gb"] = round((st.f_bavail * st.f_frsize) / (1024 ** 3), 1)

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
        pass  # Keep stdout clean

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

            if not INSTALL_LOCK.acquire(blocking=False):
                return self._send_json({"success": False, "error": "Another installation is already running."}, 429)

            try:
                proc = subprocess.run(
                    ["bash", "-c", app[action]],
                    capture_output=True,
                    text=True,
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
