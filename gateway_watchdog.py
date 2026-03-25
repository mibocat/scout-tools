"""
OpenClaw Gateway Watchdog
Probes the gateway RPC every run. If unresponsive, restarts it.
Designed to be run every 2-3 minutes via Windows Task Scheduler.
"""
import subprocess, sys, urllib.request, json, time
from datetime import datetime

GATEWAY_URL = 'http://127.0.0.1:18789/'
LOG_FILE = r'C:\tmp\openclaw\watchdog.log'
TIMEOUT = 5  # seconds

def log(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    line = f"[{ts}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass

def probe_gateway():
    try:
        req = urllib.request.Request(GATEWAY_URL, headers={'Accept': 'application/json'})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            resp.read()
            return True
    except Exception as e:
        log(f"Probe failed: {e}")
        return False

def restart_gateway():
    log("Restarting gateway...")
    try:
        result = subprocess.run(
            ['openclaw', 'gateway', 'restart'],
            capture_output=True, text=True, timeout=30,
            shell=True
        )
        log(f"Restart stdout: {result.stdout.strip()}")
        if result.stderr.strip():
            log(f"Restart stderr: {result.stderr.strip()}")
        # Wait for it to come up
        time.sleep(8)
        if probe_gateway():
            log("Gateway back online after restart.")
            return True
        else:
            log("Gateway still not responding after restart.")
            return False
    except Exception as e:
        log(f"Restart failed: {e}")
        return False

if __name__ == '__main__':
    if probe_gateway():
        # Healthy - silent exit
        sys.exit(0)
    else:
        log("Gateway unresponsive. Attempting restart.")
        success = restart_gateway()
        sys.exit(0 if success else 1)
