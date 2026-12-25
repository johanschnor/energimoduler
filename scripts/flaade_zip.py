#!/usr/bin/env python3
"""Pak den lille udgave kun til flåden: python3 scripts/flaade_zip.py ud.zip"""

import sys
import zipfile
from pathlib import Path

ROD = Path(__file__).resolve().parent.parent
MAPPE = "energimoduler-flaade"
PAKKE = "custom_components/energimoduler"
FILER = [
    "LICENSE",
    *(f"lokal/{f}" for f in ("start.py", "flaade.py", "flaade.html", "flaade.js", "flaade-rapport.html", "flaade-rapport.js")),
    *(f"{PAKKE}/{f}.py" for f in ("beregn", "const", "energinet", "hentning", "husstand", "ladelog", "land", "maaler", "oekonomi")),
    f"{PAKKE}/frontend/visning.js",
]

MAC = """#!/bin/bash
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null; then
  echo "Python mangler / Python is missing: https://www.python.org/downloads/"
  exit 1
fi
exec python3 lokal/start.py "$@"
"""

# Kun ASCII, så teksten er rigtig uanset kommandopromptens tegnsæt.
WINDOWS = """@echo off
cd /d "%~dp0"
if not exist lokal\\start.py (
  echo Pak hele ZIP-filen ud, og start igen. / Unpack the whole ZIP file and start again.
  pause
  exit /b 1
)
set PY=py
where py >nul 2>nul || set PY=python
%PY% -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul
if errorlevel 1 (
  echo Python 3.9 eller nyere mangler / Python 3.9 or later is missing: https://www.python.org/downloads/
  pause
  exit /b 1
)
%PY% -c "import zoneinfo; zoneinfo.ZoneInfo('Europe/Copenhagen')" >nul 2>nul || %PY% -m pip install --quiet tzdata
%PY% lokal\\start.py %*
if errorlevel 1 pause
"""

LAES = """ENERGIMODULER: FLÅDE

1. Installer Python 3.9 eller nyere, hvis du ikke har det: https://www.python.org/downloads/
2. Pak hele ZIP-filen ud.
3. Mac: dobbeltklik på Start-Mac.command.
   Windows: dobbeltklik på Start-Windows.bat. Første gang hentes tidszoner med pip.
   Linux: kør python3 lokal/start.py
4. Siden åbner i browseren. Vælg en CSV-fil med ladninger, tankninger eller kørsel.

Mac kan afvise filen første gang, fordi den er hentet fra nettet. Åbn så Systemindstillinger,
Anonymitet & sikkerhed, og tryk Åbn alligevel. Windows kan vise en advarsel. Tryk Flere oplysninger
og Kør alligevel. Du kan også køre python3 lokal/start.py i en terminal.

Lad vinduet stå åbent, mens du bruger siden. Luk det for at stoppe.
Dine data ligger ukrypteret i mappen .energimoduler i din hjemmemappe og følger med, når du henter en ny udgave.


ENERGIMODULER: FLEET

1. Install Python 3.9 or later if you do not have it: https://www.python.org/downloads/
2. Unpack the whole ZIP file.
3. Mac: double-click Start-Mac.command.
   Windows: double-click Start-Windows.bat. The first time, time zones are fetched with pip.
   Linux: run python3 lokal/start.py
4. The page opens in your browser. Choose a CSV file with charging, refuelling or driving.

Your Mac may refuse the file the first time because it came from the internet. Open System Settings,
Privacy & Security, and click Open Anyway. Windows may show a warning. Click More info and Run anyway.
You can also run python3 lokal/start.py in a terminal.

Leave the window open while you use the page. Close it to stop.
Your data are stored unencrypted in the folder .energimoduler in your home folder and stay there when you download a new version.

https://github.com/johanschnor/energimoduler
"""


def pak(ud: Path) -> None:
    """Samme indhold giver samme fil."""

    def laeg(navn: str, tekst: str, rettigheder: int = 0o644) -> None:
        i = zipfile.ZipInfo(f"{MAPPE}/{navn}", (2026, 1, 1, 0, 0, 0))
        i.compress_type, i.create_system, i.external_attr = zipfile.ZIP_DEFLATED, 3, (0o100000 | rettigheder) << 16
        z.writestr(i, tekst.encode())

    with zipfile.ZipFile(ud, "w") as z:
        laeg("Start-Mac.command", MAC, 0o755)
        laeg("Start-Windows.bat", WINDOWS.replace("\n", "\r\n"))
        laeg("README.txt", LAES.replace("\n", "\r\n"))
        for f in FILER:
            laeg(f, (ROD / f).read_text(encoding="utf-8"))


if __name__ == "__main__":
    pak(Path(sys.argv[1]))
