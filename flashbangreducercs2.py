from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import time
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume
import pythoncom
from pystray import Icon, MenuItem, Menu
from PIL import Image, ImageDraw
import os

def quit_app(icon, item):
    icon.stop()       # stop the tray
    os._exit(0)       # force exit the whole script

# =====================
# Config
# =====================
PROC_NAME = "cs2.exe"
PORT = 3202
FLASH_VOLUME = 0.0
NORMAL_VOLUME = 1.0
BOMB_VOLUME = 0.0
CHECK_INTERVAL = 0.01
ROUND_WIN_VOLUME = 0.0
DEATH_VOLUME = 0.0

# =====================
# Audio helper
# =====================
def set_volume(level: float):
    level = max(0.0, min(1.0, float(level)))
    pythoncom.CoInitialize()
    sessions = AudioUtilities.GetAllSessions()
    for session in sessions:
        try:
            if session.Process and session.Process.name().lower() == PROC_NAME:
                s = session._ctl.QueryInterface(ISimpleAudioVolume)
                s.SetMute(0, None)
                s.SetMasterVolume(level, None)
        except Exception:
            pass

# =====================
# State
# =====================
player_state = {"flashed": 0, "health": 100}
round_state = {"phase": ""}
bomb_exploded = False
round_won = False
lock = threading.Lock()
current_volume = NORMAL_VOLUME
prev_health = 100  # track previous health for death detection
is_dead = False    # track death state until next round
prev_phase = ""    # track previous phase to detect phase changes

# =====================
# HTTP handler
# =====================
class GSIHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        global player_state, round_state, bomb_exploded, round_won, is_dead, current_volume, prev_phase
        length = int(self.headers.get("Content-Length", "0") or 0)
        data = self.rfile.read(length)
        try:
            js = json.loads(data)
            with lock:
                old_phase = round_state.get("phase", "")
                
                player_state = js.get("player", {}).get("state", {}) or {}
                round_state = js.get("round", {}) or {}

                bomb_info = round_state.get("bomb")
                if bomb_info == "exploded":
                    bomb_exploded = True

                phase = round_state.get("phase", "")
                if phase == "over":
                    round_won = True
                elif phase in ("freezetime", "live"):
                    round_won = False
                    if old_phase != phase:
                        is_dead = False
                        set_volume(NORMAL_VOLUME)
                        current_volume = NORMAL_VOLUME
                        prev_phase = phase

        except Exception as e:
            print("GSI parse error:", e)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        return

# =====================
# Monitor
# =====================
def monitor():
    global bomb_exploded, current_volume, round_won, prev_health, is_dead, prev_phase
    while True:
        with lock:
            flashed = player_state.get("flashed", 0)
            health = player_state.get("health", 100)
            phase = round_state.get("phase", "")

        # Death detection
        if prev_health > 0 and health <= 0 and not is_dead:
            set_volume(DEATH_VOLUME)
            current_volume = DEATH_VOLUME
            is_dead = True

        prev_health = health

        if flashed > 0 and not is_dead:
            if current_volume != FLASH_VOLUME:
                set_volume(FLASH_VOLUME)
                current_volume = FLASH_VOLUME
                time.sleep(2.55)

        elif bomb_exploded and not is_dead:
            if current_volume != BOMB_VOLUME:
                set_volume(BOMB_VOLUME)
                current_volume = BOMB_VOLUME

                # 7 evenly spaced checks instead of hardcoded 7.1s
                for _ in range(7):
                    time.sleep(7.1 / 7.0)
                    with lock:
                        phase = round_state.get("phase", "")
                    if phase in ("freezetime", "live"):
                        break

                bomb_exploded = False
                if not is_dead:
                    set_volume(NORMAL_VOLUME)
                    current_volume = NORMAL_VOLUME

        elif round_won and not is_dead:
            if current_volume != ROUND_WIN_VOLUME:
                set_volume(ROUND_WIN_VOLUME)
                current_volume = ROUND_WIN_VOLUME
        elif is_dead:
            if current_volume != DEATH_VOLUME:
                set_volume(DEATH_VOLUME)
                current_volume = DEATH_VOLUME
        elif not is_dead:
            if current_volume != NORMAL_VOLUME:
                set_volume(NORMAL_VOLUME)
                current_volume = NORMAL_VOLUME

        time.sleep(CHECK_INTERVAL)

# =====================
# Tray icon
# =====================
def create_icon():
    img = Image.new("RGB", (64, 64), "black")
    draw = ImageDraw.Draw(img)
    draw.rectangle([16, 16, 48, 48], fill="white")

    menu = Menu(MenuItem("Quit", quit_app))
    icon = Icon("CS2 Sound Fix", img, "CS2 Sound Fix", menu)
    threading.Thread(target=icon.run, daemon=True).start()

# =====================
# Main
# =====================
def run_server():
    server = HTTPServer(("", PORT), GSIHandler)
    server.serve_forever()

if __name__ == "__main__":
    create_icon()
    threading.Thread(target=monitor, daemon=True).start()
    run_server()