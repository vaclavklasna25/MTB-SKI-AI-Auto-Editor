"""
Kontrola, ze vse potrebne funguje: Python, FFmpeg, FFprobe, OpenCV, PySceneDetect.
Spusteni:  python check_setup.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
TEST_VIDEO = PROJECT_DIR / "output" / "_test.mp4"

errors = 0


def ok(text):
    print(f"[OK]     {text}")


def fail(text):
    global errors
    errors += 1
    print(f"[CHYBA]  {text}")


def check_program(name):
    path = shutil.which(name)
    if not path:
        fail(f"{name} nenalezen v PATH")
        return False
    try:
        result = subprocess.run(
            [name, "-version"], capture_output=True, text=True, timeout=20
        )
        first_line = result.stdout.splitlines()[0]
        ok(f"{name}: {first_line}")
        print(f"         cesta: {path}")
        return True
    except Exception as e:
        fail(f"{name} nejde spustit: {e}")
        return False


print(f"Python: {sys.version.split()[0]}")
if sys.version_info >= (3, 9):
    ok("Verze Pythonu je dostatecna")
else:
    fail("Python je prilis stary, potrebuji 3.9 nebo novejsi")

ffmpeg_ok = check_program("ffmpeg")
check_program("ffprobe")

try:
    import numpy
    ok(f"numpy {numpy.__version__}")
except ImportError:
    fail("numpy neni nainstalovany (spust: python -m pip install -r requirements.txt)")

try:
    import cv2
    ok(f"OpenCV {cv2.__version__}")
except ImportError:
    cv2 = None
    fail("OpenCV neni nainstalovany (spust: python -m pip install -r requirements.txt)")

try:
    import scenedetect
    ok(f"PySceneDetect {scenedetect.__version__}")
except ImportError:
    fail("PySceneDetect neni nainstalovany (spust: python -m pip install -r requirements.txt)")

# Skutecny test: FFmpeg vyrobi 2s testovaci video a OpenCV ho precte
if ffmpeg_ok and cv2 is not None:
    TEST_VIDEO.parent.mkdir(exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc=duration=2:size=640x360:rate=30",
        "-pix_fmt", "yuv420p", str(TEST_VIDEO),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not TEST_VIDEO.exists():
        fail(f"FFmpeg nedokazal vytvorit testovaci video: {result.stderr.strip()}")
    else:
        ok("FFmpeg vytvoril testovaci video")
        cap = cv2.VideoCapture(str(TEST_VIDEO))
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        cap.release()
        if frames > 0:
            ok(f"OpenCV precetl video: {frames} snimku, {fps:.0f} FPS")
        else:
            fail("OpenCV nedokazal precist testovaci video")
        try:
            TEST_VIDEO.unlink()
        except OSError:
            pass

print()
if errors == 0:
    print("VSE FUNGUJE. Muzeme pokracovat dalsim krokem.")
else:
    print(f"Pocet chyb: {errors}. Posli mi cely tento vypis.")