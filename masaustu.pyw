"""Profil İmalat Raporları: masaüstü uygulaması başlatıcısı (Windows).

pythonw ile çalışır, konsol penceresi açmaz:
1. Pano sunucusu (Streamlit, port 8600) çalışmıyorsa gizlice başlatır.
2. Panoyu Edge'in uygulama penceresinde açar (adres çubuğu, sekme yok).
3. Pencere kapanınca, sunucuyu bu başlatıcı açtıysa onu da kapatır.

Raporlar.bat'ı ve senkron görevini etkilemez; ikisi aynı anda da çalışabilir.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

PORT = 8600
ADRES = f"http://localhost:{PORT}"
KLASOR = Path(__file__).resolve().parent
# Ayrı Edge profili: pencere kendi uygulaması gibi davranır, kapanınca süreç biter
PROFIL = Path(os.environ.get("LOCALAPPDATA", KLASOR)) / "ProfilImalatRaporlari" / "edge"
GIZLI = 0x08000000  # CREATE_NO_WINDOW


def _port_acik():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def _sunucu_baslat():
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":  # streamlit'i konsolsuz python ile değil, python ile
        aday = python.with_name("python.exe")
        python = aday if aday.exists() else python
    log = open(KLASOR / "masaustu.log", "w", encoding="utf-8")
    return subprocess.Popen(
        [str(python), "-m", "streamlit", "run", "app.py", "--server.port", str(PORT),
         "--server.headless", "true", "--browser.gatherUsageStats", "false"],
        cwd=KLASOR, stdout=log, stderr=subprocess.STDOUT, creationflags=GIZLI)


def _tarayici():
    adaylar = [shutil.which("msedge")]
    for kok in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                os.environ.get("LOCALAPPDATA")):
        if kok:
            adaylar += [Path(kok) / "Microsoft/Edge/Application/msedge.exe",
                        Path(kok) / "Google/Chrome/Application/chrome.exe"]
    return next((str(a) for a in adaylar if a and Path(a).exists()), None)


def main():
    sunucu = None
    if not _port_acik():
        sunucu = _sunucu_baslat()
        for _ in range(120):  # en çok 60 sn bekle
            if _port_acik() or sunucu.poll() is not None:
                break
            time.sleep(0.5)

    tarayici = _tarayici()
    if tarayici is None:
        webbrowser.open(ADRES)  # Edge/Chrome yoksa varsayılan tarayıcı
        return
    pencere = subprocess.Popen([tarayici, f"--app={ADRES}", f"--user-data-dir={PROFIL}",
                                "--start-maximized", "--no-first-run",
                                "--no-default-browser-check"])
    if sunucu is not None:
        pencere.wait()  # pencere kapanana kadar bekle, sonra sunucuyu kapat
        sunucu.terminate()


if __name__ == "__main__":
    main()
