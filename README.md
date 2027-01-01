# Laptop Monitor

A small dashboard for your Windows laptop. It opens in your browser and shows:

- CPU, memory, storage, battery and temperature
- The apps using the most CPU and memory
- WiFi, Bluetooth, microphone and speaker status
- VPN status and live network traffic
- An internet speed test

Everything stays on your computer. Nobody else on your network can open the page.

## What you need

- **Windows 10 or 11**
- **Python 3.10 or newer.** Get it from [python.org](https://www.python.org/downloads/).
  When you install it, tick **"Add python.exe to PATH"**.

You don't need anything else.

## How to run it

1. **Download** this project: click the green **Code** button, then **Download ZIP**,
   and unzip the file.
2. Open the unzipped folder and **double-click `launch.bat`**.
3. Your browser opens **http://localhost:8000** with the dashboard.

The first start takes a minute or two while it installs what it needs. After that it
starts in a few seconds.

**To stop it:** close the minimized "Laptop Monitor" window in your taskbar.

## Optional: desktop icon and hotkey

Double-click **`create-shortcut.bat`** once. It puts a **Laptop Monitor** icon on
your desktop. After that, you can open the dashboard by double-clicking the icon or
pressing **Ctrl+Alt+M**.

If you move the folder, run `create-shortcut.bat` again.

## If something goes wrong

| Problem | What to do |
| --- | --- |
| "Python 3.10 or newer is needed" | Install Python (see above) and tick "Add python.exe to PATH". Then try again. |
| The page doesn't open | Look at the "Laptop Monitor" window in the taskbar. The error message is there. |
| Temperature says "Not reported" | Some laptops don't share their temperature with Windows. That's normal. |

---

## For developers

- **Backend:** Python, FastAPI (`backend/`)
- **Frontend:** React and Vite (`frontend/`). The built page is included in
  `frontend/dist`, so Node.js is only needed if you change the frontend.

Change the frontend (needs Node.js, with the backend running):

    cd frontend
    npm install
    npm run dev      # http://localhost:5173
    npm run build    # updates frontend/dist

Run the tests from the `backend` folder:

    .venv\Scripts\python -m unittest

**API**

- `GET /api/status`: current readings and the last 2 minutes of history
- `POST /api/speedtest`: a speed test of about 10 seconds against speed.cloudflare.com

**VPN detection:** any active virtual network adapter counts as a VPN unless it matches
`NOT_VPN` in `backend/monitor.py`. To give a VPN a friendlier name, add it to `VPN_NAMES`
in the same file.

**Security:** the app has no login, so it only listens on 127.0.0.1 and rejects other
websites' requests. Don't change the address in `start.bat` to `0.0.0.0`: that would
show this computer's details to everyone on your network.
