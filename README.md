# StickStore

<img src="Gitimage.png" alt="Project Screenshot" width="400">


**StickStore** is an ultra-lightweight, zero-dependency web app store and server manager built specifically for **OpenStick** (Qualcomm MSM8916 / Snapdragon 410 4G LTE USB dongles running Debian ARM64).

Unlike heavy Docker-based dashboards (such as CasaOS or Umbrel) that exhaust 512 MB of RAM, StickStore runs as a single native Python script using **under 15 MB of RAM**, installs native `aarch64` packages and binaries directly via `systemd`, and automatically routes heavy app storage to `/mnt/hdd` to protect the OpenStick's internal 4 GB eMMC flash.

---

## Features

* **Ultra-Low Memory Footprint:** Runs on Python 3's built-in standard library (~12–15 MB RAM, capped at 40 MB via `systemd`).
* **Hardware Telemetry Bar:** Live monitoring of free RAM, CPU thermal zone temperature, and `/mnt/hdd` mount/free-space status.
* **External HDD Aware:** Automatically creates media, download, and cache directories inside `/mnt/hdd` so internal flash never fills up.
* **One-Click Install & Uninstall:** Installs clean `systemd` background services and provides direct **Open UI** shortcuts for web apps.

---

## Quick Install

Connect to your OpenStick via SSH (ensure it is connected to Wi-Fi or Ethernet with internet access) and run:

```bash
curl -fsSL [https://raw.githubusercontent.com/rdeva08/stickstore/main/install.sh](https://raw.githubusercontent.com/rdeva08/stickstore/main/install.sh) | sudo bash


