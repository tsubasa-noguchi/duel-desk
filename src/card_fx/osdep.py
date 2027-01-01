"""OS ごとに違う処理（ブラウザを開く・画面の位置・読み上げ・カメラ）を、ここにまとめる。macOS と Windows。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"


# ---- 画像（Windows の OpenCV は日本語のファイル名を開けないので、読み書きは Python で行う）------------------
def imread(path):
    import cv2
    import numpy as np
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def imwrite(path, img) -> bool:
    import cv2
    ok, buf = cv2.imencode(Path(path).suffix or ".png", img)
    if ok:
        Path(path).write_bytes(buf.tobytes())
    return bool(ok)


# ---- カメラ ------------------------------------------------------------------------------------
def camera_backends() -> list[int]:
    """試す順。Windows の DirectShow は開くのが速い。だめなら OpenCV に任せる。"""
    import cv2
    if MAC:
        return [cv2.CAP_AVFOUNDATION]
    return [cv2.CAP_DSHOW, cv2.CAP_ANY] if WIN else [cv2.CAP_ANY]


# ---- フォルダ・ブラウザ ---------------------------------------------------------------------------
def open_path(path: Path) -> None:
    if WIN:
        os.startfile(str(path))   # noqa: S606
    else:
        subprocess.run(["open" if MAC else "xdg-open", str(path)], check=False)


def find_browser() -> Path:
    """ステージを映すブラウザ。Chrome、無ければ Edge（Windows には最初から入っている）。"""
    if WIN:
        bases = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
        tails = ["Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"]
        cands = [Path(b) / t for t in tails for b in bases if b]
    elif MAC:
        cands = [Path(f"/Applications/{n}.app/Contents/MacOS/{n}") for n in ("Google Chrome", "Microsoft Edge")]
    else:
        cands = [Path(p) for n in ("google-chrome", "chromium", "chromium-browser") if (p := shutil.which(n))]
    for c in cands:
        if c.exists():
            return c
    raise ValueError("Google Chrome か Microsoft Edge が見つかりません。インストールしてください")


def open_app_window(profile: Path, url: str, x: int, y: int, w: int, h: int, kiosk: bool = False) -> None:
    """普段のブラウザとは別の設定（タブ・ログインに触らない）で、枠の無い窓を開く。"""
    exe = find_browser()
    profile.mkdir(parents=True, exist_ok=True)
    cmd = [str(exe), f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
           "--autoplay-policy=no-user-gesture-required", f"--app={url}", f"--window-position={x},{y}", f"--window-size={w},{h}"]
    if kiosk:
        cmd.append("--kiosk")
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WIN else {"start_new_session": True}
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def close_app_window(profile: Path) -> bool:
    """open_app_window で開いた窓だけを閉じる（その設定フォルダを使っているブラウザだけを終わらせる）。"""
    if WIN:
        ps = ("$n=0; Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' OR Name='msedge.exe'\" | "
              "Where-Object { $_.CommandLine -and $_.CommandLine.Contains($env:CARDFX_PROFILE) } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $n++ }; "
              "if ($n -gt 0) { exit 0 } else { exit 1 }")
        ok = _powershell(ps, CARDFX_PROFILE=str(profile)).returncode == 0
    else:
        # 先頭が - だと pkill が引数と取り違える
        ok = subprocess.run(["pkill", "-f", f"user-data-dir={profile}"], check=False).returncode == 0
    if ok:
        time.sleep(0.8)   # 終わるのを待つ（同じ設定フォルダは同時に 1 つしか使えない）
    return ok


def _powershell(script: str, timeout: float = 20, **env) -> subprocess.CompletedProcess:
    """値は環境変数で渡す（日本語や記号を、命令の一部と取り違えない）。"""
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                          capture_output=True, timeout=timeout, env={**os.environ, **env}, creationflags=subprocess.CREATE_NO_WINDOW)


# ---- 画面（ディスプレイ）------------------------------------------------------------------------
def screens() -> list[dict]:
    """接続中の画面（name・左上の位置 x / top・大きさ w / h）。先頭がメイン画面。"""
    return _screens_win() if WIN else _screens_mac() if MAC else []


def _screens_mac() -> list[dict]:
    js = ('ObjC.import("AppKit"); var s=$.NSScreen.screens, o=[];'
          'for (var i=0;i<s.count;i++){var f=s.objectAtIndex(i).frame;'
          'o.push({name:ObjC.unwrap(s.objectAtIndex(i).localizedName),x:f.origin.x,y:f.origin.y,w:f.size.width,h:f.size.height});}'
          'JSON.stringify(o)')
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", js], capture_output=True, text=True, timeout=10)
    out = json.loads(r.stdout or "[]")
    if out:   # macOS の座標は左下が原点なので、メイン画面の高さを基準に左上原点へ直す
        main_h = out[0]["h"]
        for s in out:
            s["top"] = main_h - (s["y"] + s["h"])
    return out


def _screens_win() -> list[dict]:
    import ctypes
    from ctypes import wintypes

    class INFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

    user = ctypes.WinDLL("user32")
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    user.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(INFO)]
    user.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), PROC, wintypes.LPARAM]
    out: list[dict] = []

    def each(mon, _dc, _rect, _data):
        i = INFO()
        i.cbSize = ctypes.sizeof(INFO)
        if user.GetMonitorInfoW(mon, ctypes.byref(i)):
            r = i.rcMonitor
            out.append({"name": i.szDevice.replace("\\\\.\\", ""), "x": r.left, "top": r.top, "w": r.right - r.left,
                        "h": r.bottom - r.top, "main": bool(i.dwFlags & 1)})
        return True

    user.EnumDisplayMonitors(None, None, PROC(each), 0)
    return sorted(out, key=lambda s: not s["main"])


# ---- 読み上げ ------------------------------------------------------------------------------------
def say_to_wav(text: str, voice: str, out: Path) -> bool:
    """セリフを wav にする。Windows は日本語の声（Haruka など）を使う。声が無ければ False。"""
    if MAC:
        r = subprocess.run(["say", "-v", voice, "-r", "200", "-o", str(out), "--file-format=WAVE",
                            "--data-format=LEI16@48000", text], capture_output=True, timeout=20)
    elif WIN:
        ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$v=@($s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo }); "
              "$p=$v | Where-Object { $_.Name -like ('*'+$env:CARDFX_VOICE+'*') } | Select-Object -First 1; "
              "if (-not $p) { $p=$v | Where-Object { $_.Culture.Name -eq 'ja-JP' } | Select-Object -First 1 }; "
              "if (-not $p) { exit 1 }; $s.SelectVoice($p.Name); $s.Rate=1; "
              "$s.SetOutputToWaveFile($env:CARDFX_OUT); $s.Speak($env:CARDFX_TEXT); $s.Dispose()")
        r = _powershell(ps, CARDFX_VOICE=voice, CARDFX_TEXT=text, CARDFX_OUT=str(out))
    else:
        return False
    return r.returncode == 0 and out.exists()


# ---- 起動し直す ----------------------------------------------------------------------------------
def restart(argv: list[str]) -> None:
    """このプログラムを起動し直す（Windows の execv は元の窓から離れてしまうので、終わるまで待つ）。"""
    cmd = [sys.executable, "-m", "card_fx", *argv]
    if WIN:
        sys.exit(subprocess.call(cmd))
    os.execv(sys.executable, cmd)
