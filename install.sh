#!/bin/bash
set -e
mkdir -p /opt/stickstore
curl -fsSL https://raw.githubusercontent.com/rdeva08/stickstore/main/stickstore.py -o /opt/stickstore/stickstore.py
chmod +x /opt/stickstore/stickstore.py

cat <<EOF > /etc/systemd/system/stickstore.service
[Unit]
Description=StickStore App Store for OpenStick
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 /opt/stickstore/stickstore.py
Restart=always
MemoryMax=40M

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now stickstore
echo "StickStore installed! Open http://$(hostname -I | awk '{print $1}'):8888"
