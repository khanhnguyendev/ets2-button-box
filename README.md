# ETS2 Button Box

An iPad dashboard and touch button box for Euro Truck Simulator 2 on a Windows PC. The iPad uses Safari on the same LAN.

- A C++ telemetry plugin (SCS SDK) publishes game data to shared memory.
- A Python server that uses only the standard library streams that data to one offline web page over Server-Sent Events (SSE).
- The server turns button presses into keyboard input with `SendInput`.

The on-screen text is in Vietnamese.

| Driving | Trailer reversing assist | Fee statistics |
|---|---|---|
| ![Driving](docs/screenshots/drive.png) | ![Reversing assist](docs/screenshots/reverse.png) | ![Fee statistics](docs/screenshots/fees.png) |

*(Screenshots taken in `--mock` mode with simulated data.)*

```
config.example.json   settings template; on first run the server copies it to config.json (holds the token, not committed)
start.bat             builds the plugin and copies it into the game, then starts the server
plugin/               C++ telemetry plugin (src/), build.bat, deploy.ps1
server/               Python server (standard library only)
web/index.html        the iPad page (works without Internet access)
scripts/              creates the Desktop shortcut
third_party/scs-sdk/  SCS SDK 1.17 headers (licence included in the folder)
docs/screenshots/     screenshots
data/, logs/          fee statistics and server log, created at run time (not committed)
```

**Requirements:**

- Windows 10/11 x64.
- ETS2 1.62 or later (telemetry 1.22).
- Python 3.10+.
- To build the plugin: Visual Studio 2022 or Build Tools, with the "Desktop development with C++" workload.

## The iPad page

**Left side:**

- Speedometer. The arc turns red above the posted speed limit.
- Gear, with a shift-up / shift-down hint for manual gearboxes.
- RPM, G-force, brake air pressure.
- Cruise control, retarder, engine brake, and remaining fuel range.
- Warning lamps.
- Fuel, AdBlue, truck damage and cargo damage bars.
- Job card:
  - remaining distance and time, and a progress bar;
  - three tiles for deadline, next rest and fuel. Each tile turns green, amber or red.

**Reversing with a trailer (gear R):** the gauge panel switches to a reversing assist. It shows:

- a top-down view of the trailer angle. Left and right follow the mirrors, as on a reversing camera;
- a safe zone below 35° and a near-limit zone below 50°;
- the steering position;
- a steering tip.

**Right side:** buttons in four tabs:

- Xe (truck)
- Hỗ trợ lái (driving assistance)
- Camera & hiển thị (camera and display)
- Định vị & khác (navigation and other)

A fixed strip below the tabs holds the turn signals, hazard lights, horn and air horn.

**Alerts** appear as a coloured bar over the top bar, with a sound. Tap the bar to mute the alerts that are active. The page raises an alert for:

- speeding: more than 3 km/h over the limit for 1.5 s;
- hot brakes: 300 °C or more;
- low brake air pressure;
- not enough fuel to reach the destination, or low fuel;
- running late for the delivery deadline;
- rest needed;
- engine warnings.

**Sound:** Safari only plays audio after the first touch. If the top bar shows "Chạm để bật âm báo" (tap to enable sounds), tap the screen once. Tap "Âm báo bật/tắt" to switch sounds on or off.

**Event notifications** appear in the top-right corner and disappear after 8 s. Touches pass through them to the buttons below. They cover:

- fines;
- toll gates;
- ferries and trains;
- completed deliveries;
- cancelled jobs.

**Fee statistics:**

- Tap the "Phí phiên này" (fees this session) chip in the top bar.
- Choose a period: this session (since the server started), today, 7 days, or all time.
- Data is stored on the PC in `data\events.jsonl` (one event per line) and `data\odometer.json` (km driven per day).
- `--mock` mode writes nothing to disk.
- Delete the `data` folder to start over.

The SDK does not provide the following, so the page does not show them:

- fuel and repair costs;
- account balance;
- lane assist and ACC state;
- cabin light state;
- wiper speed level.

## Running

**One click:** run `scripts\create-shortcut.ps1` once:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\create-shortcut.ps1
```

It creates an **ETS2 Button Box** shortcut on the Desktop that points to `start.bat`. The shortcut:

1. Rebuilds the plugin if its sources changed, and copies the new DLL into the game. The DLL is overwritten if it differs. If ETS2 is running, the copy step is skipped with a warning.
2. Starts the server. Close that window (or press `Ctrl+C`) to stop it.

**Manually:**

```powershell
cd server
python server.py
```

The server prints addresses like `http://192.168.1.20:8765/?t=XXXX`. Open **exactly that address** on the iPad. Pick the IP on the same Wi-Fi network as the iPad, usually `192.168.x.x`. Requests without the correct `?t=` token are refused with 403.

Options:

| Command | Effect |
|---|---|
| `python server.py --mock` | Simulated data for testing the page; a **MOCK** badge is shown |
| `python server.py --dry-run` | Logs key presses instead of sending them |
| `python server.py --port 9000` | Use another port for this run |

Stop the server with `Ctrl+C`; every held key is released.

**Note:** the game only receives keys while its window is focused. If ETS2 runs as Administrator, the server must run as Administrator too.

### Add to the iPad Home Screen

Open the address in Safari, then tap Share → **Add to Home Screen**. The new icon opens full screen, and the token is saved in it.

## Telemetry plugin (game data)

1. Build it. This needs Visual Studio with "Desktop development with C++":
   ```powershell
   plugin\build.bat
   ```
   The output is `plugin\build\ets2_buttonbox.dll`.
2. Close the game, then run **`plugin\deploy.bat`**. You can double-click it. The script:
   - finds ETS2 in your Steam libraries;
   - builds the DLL if it is missing;
   - creates `bin\win_x64\plugins` and copies the DLL there, overwriting an older one.

   Options (from PowerShell):

   | Command | Effect |
   |---|---|
   | `.\deploy.ps1 -WhatIf` | Show what would happen without changing anything |
   | `.\deploy.ps1 -Build` | Rebuild, then copy |
   | `.\deploy.ps1 -Remove` | Remove the DLL from the game |
   | `.\deploy.ps1 -GameDir "D:\...\Euro Truck Simulator 2"` | Use this game folder |
3. Start the game. It shows a dialog saying it uses "SDK features". Click **OK**.
4. Check that `Documents\Euro Truck Simulator 2\game.log.txt` contains `[buttonbox] ... Initialized`.

To deploy a rebuilt plugin, close the game and run `.\deploy.ps1 -Build`.

The server and the plugin must use the same shared-memory layout version (currently v3). On a mismatch, the server reports `unexpected layout ... rebuild/redeploy the plugin`.

## Firewall (private network only)

1. Make the PC's Wi-Fi/LAN a **private** network: Settings → Network & internet → Wi-Fi (or Ethernet) → network name → *Network profile type* = **Private network**.
2. Open the port for private networks. Run PowerShell **as Administrator**:

```powershell
netsh advfirewall firewall add rule name="ETS2 Button Box" dir=in action=allow protocol=TCP localport=8765 profile=private
```

If Windows asks whether to allow Python, tick **Private networks** only.

## Button keys

The server **reads your own ETS2 key bindings**. It uses the `controls.sii` of the most recently used profile, at start and again whenever you change bindings in the game (Options → Controls). Nothing else needs editing. The server window prints the key table in use.

- **Buttons for actions with no key in the game** are dimmed and show "chưa gán phím" (no key assigned). To use one, assign a key to that action in the game; the iPad updates within a few seconds.
- **Wipers:**
  - Each tap moves the wipers up one step.
  - At the top step (`wiper_levels`, default 4), the next tap steps back down to off. This uses the game's "wipers back" key.
  - The SDK does not report the wiper step, so the server counts it. The count resets when the game reports the wipers off.
- **To force a different key,** add it to `key_overrides` in `config.json`, for example `{"horn": "G", "beacon": "LShift+O"}`. An empty string `""` disables that button. Valid key names are listed in `_note`.
- **The ETS2 window must be focused** for the game to receive keys.

To change the token, set `"token"` to `""` and restart the server; it generates a new one. Addresses saved on the iPad with the old token stop working.

**Troubleshooting buttons:**

- Add `&debug=1` to the end of the iPad address to see a log of touches and commands in a corner of the screen.
- A command that fails always shows a red "Lỗi gửi lệnh: …" (command error) line under the title.

**Server log:** the server log is also written to `logs\server.log`. The file contains the token, so do not share it. It records:

- every key sent;
- a `WARNING ... foreground window is ...` line when a button was pressed while the game window was not focused;
- a `Game state: ...` line whenever lights, wipers and similar states change in the game.

## Safety

- The server accepts only the fixed list of commands in `bindings.py`. Keys come from the game's bindings and `config.json` on the PC; the iPad never sends key codes.
- While a button is held (for example the horn), the iPad sends a "still holding" signal every 0.3 s. The key is released at once if:
  - no signal arrives for 1 s;
  - the connection drops;
  - the server stops.

## Uninstall

1. Stop the server (`Ctrl+C`).
2. Delete the firewall rule (PowerShell as Administrator):
   ```powershell
   netsh advfirewall firewall delete rule name="ETS2 Button Box"
   ```
3. Remove the plugin, with the game closed: `plugin\deploy.bat -Remove`.
4. Delete the repository folder. On the iPad, press and hold the icon → Remove.

## Third-party code

`third_party/scs-sdk/include` holds the unmodified SCS Software SDK headers, under the licence in `third_party/scs-sdk/LICENSE.txt`.
