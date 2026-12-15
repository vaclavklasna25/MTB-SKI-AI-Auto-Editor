"""
analyze.py - KROK 1: analyza videi

Co to dela:
  1. Najde videa ve slozce input/
  2. Pres ffprobe zjisti delku, FPS, rozliseni a orientaci
  3. Pres ffmpeg vytahne male snimky v pravidelnych intervalech (vychozi: kazdou 1 s)
  4. Slozi z nich kontaktni listy s casovymi znackami (previews/V1/sheet_01.jpg ...)
  5. Ulozi souhrn do previews/analysis.json

Spusteni z korene projektu:
  python editor/analyze.py
  python editor/analyze.py --interval 2      (snimek kazde 2 s, pro dlouha videa)
"""

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

PROJECT_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_DIR / "input"
PREVIEWS_DIR = PROJECT_DIR / "previews"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts", ".m2ts", ".webm"}

THUMB_SIZE = 320   # nejvetsi rozmer jednoho nahledu v pixelech
HEADER_HEIGHT = 34  # vyska pasu s nazvem nad kontaktnim listem


# ---------------------------------------------------------------- pomocne funkce

def read_image(path):
    """Cte obrazek i z cest s diakritikou (cv2.imread na Windows s nimi neumi)."""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def write_image(path, image):
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        raise RuntimeError(f"Nepodarilo se ulozit {path}")
    buffer.tofile(str(path))


def parse_fraction(text):
    try:
        if "/" in text:
            a, b = text.split("/")
            return float(a) / float(b) if float(b) != 0 else 0.0
        return float(text)
    except (ValueError, AttributeError):
        return 0.0


def to_ascii(text):
    """OpenCV umi psat jen ASCII, diakritika by se zobrazila jako ???."""
    return text.encode("ascii", "replace").decode("ascii")


def format_time(seconds, whole):
    minutes = int(seconds // 60)
    rest = seconds - minutes * 60
    if whole:
        return f"{minutes}:{int(round(rest)):02d}"
    return f"{minutes}:{rest:04.1f}"


# ---------------------------------------------------------------- ffprobe

def probe_video(path):
    cmd = [
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffprobe selhal")

    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    if not video_streams:
        raise RuntimeError("Soubor neobsahuje video stopu")
    v = video_streams[0]

    width, height = int(v["width"]), int(v["height"])

    # Telefony a kamery casto ukladaji video otocene pomoci metadat
    rotation = 0
    for side in v.get("side_data_list", []):
        if "rotation" in side:
            rotation = int(float(side["rotation"]))
    if "rotate" in v.get("tags", {}):
        rotation = int(float(v["tags"]["rotate"]))
    if abs(rotation) % 180 == 90:
        width, height = height, width

    duration = data.get("format", {}).get("duration") or v.get("duration") or 0
    fps = parse_fraction(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0")

    return {
        "duration": round(float(duration), 2),
        "fps": round(fps, 2),
        "width": width,
        "height": height,
        "orientation": "vertical" if height > width else "horizontal",
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


# ---------------------------------------------------------------- snimky

def extract_frames(video_path, frames_dir, interval):
    frames_dir.mkdir(parents=True, exist_ok=True)
    vf = (
        f"fps={1.0 / interval:.6f},"
        f"scale={THUMB_SIZE}:{THUMB_SIZE}:force_original_aspect_ratio=decrease"
    )
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(video_path),
        "-vf", vf, "-an", "-q:v", "4",
        str(frames_dir / "frame_%04d.jpg"),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg selhal")
    return sorted(frames_dir.glob("frame_*.jpg"))


# ---------------------------------------------------------------- kontaktni listy

def make_contact_sheets(video_id, video_name, frame_files, interval, orientation, out_dir):
    if not frame_files:
        return []

    first = read_image(frame_files[0])
    cell_h, cell_w = first.shape[:2]

    # vodorovna videa: 4x5 = 20 snimku, svisla: 6x3 = 18 snimku
    cols, rows = (6, 3) if orientation == "vertical" else (4, 5)
    per_sheet = cols * rows
    total_sheets = math.ceil(len(frame_files) / per_sheet)
    whole = abs(interval - round(interval)) < 1e-9

    sheets = []
    for sheet_index in range(total_sheets):
        chunk = frame_files[sheet_index * per_sheet:(sheet_index + 1) * per_sheet]
        used_rows = math.ceil(len(chunk) / cols)
        canvas = np.full(
            (HEADER_HEIGHT + used_rows * cell_h, cols * cell_w, 3), 30, dtype=np.uint8
        )

        for i, frame_file in enumerate(chunk):
            image = read_image(frame_file)
            if image is None:
                continue
            image = cv2.resize(image, (cell_w, cell_h))
            row, col = divmod(i, cols)
            y = HEADER_HEIGHT + row * cell_h
            x = col * cell_w
            canvas[y:y + cell_h, x:x + cell_w] = image

            # casova znacka v levem hornim rohu snimku
            t = (sheet_index * per_sheet + i) * interval
            label = format_time(t, whole)
            cv2.rectangle(canvas, (x, y), (x + 62, y + 20), (0, 0, 0), -1)
            cv2.putText(canvas, label, (x + 4, y + 15),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.rectangle(canvas, (x, y), (x + cell_w - 1, y + cell_h - 1), (30, 30, 30), 1)

        t_start = sheet_index * per_sheet * interval
        t_end = (sheet_index * per_sheet + len(chunk) - 1) * interval
        header = (
            f"{video_id} | {to_ascii(video_name)} | "
            f"{format_time(t_start, whole)} - {format_time(t_end, whole)} | "
            f"list {sheet_index + 1}/{total_sheets}"
        )
        cv2.putText(canvas, header, (8, 23),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)

        sheet_path = out_dir / f"sheet_{sheet_index + 1:02d}.jpg"
        write_image(sheet_path, canvas)
        sheets.append({
            "file": str(sheet_path.relative_to(PROJECT_DIR)).replace("\\", "/"),
            "t_start": round(t_start, 2),
            "t_end": round(t_end, 2),
            "frames": len(chunk),
        })
    return sheets


# ---------------------------------------------------------------- hlavni program

def main():
    parser = argparse.ArgumentParser(description="Analyza videi v input/")
    parser.add_argument("--interval", type=float, default=1.0,
                        help="rozestup snimku v sekundach (vychozi 1.0)")
    args = parser.parse_args()
    if args.interval <= 0:
        print("CHYBA: --interval musi byt vetsi nez 0")
        sys.exit(1)

    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            print(f"CHYBA: {tool} nenalezen v PATH. Spust nejdriv: python check_setup.py")
            sys.exit(1)

    INPUT_DIR.mkdir(exist_ok=True)
    PREVIEWS_DIR.mkdir(exist_ok=True)

    videos = sorted(
        (p for p in INPUT_DIR.iterdir()
         if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS),
        key=lambda p: p.name.lower(),
    )
    if not videos:
        print(f"Ve slozce {INPUT_DIR} nejsou zadna videa.")
        print("Vloz do ni 1-3 videa (mp4, mov, mkv...) a spust skript znovu.")
        sys.exit(1)

    # smazat vysledky z predchoziho behu (jen nase slozky V1, V2, ...)
    for old in PREVIEWS_DIR.iterdir():
        if old.is_dir() and re.fullmatch(r"V\d+", old.name):
            shutil.rmtree(old)

    print(f"Nalezeno videi: {len(videos)}  |  rozestup snimku: {args.interval} s\n")

    report = {"interval": args.interval, "videos": []}

    for index, video in enumerate(videos, start=1):
        video_id = f"V{index}"
        print(f"[{video_id}] {video.name}")
        try:
            info = probe_video(video)
            print(f"      {info['width']}x{info['height']} ({info['orientation']}), "
                  f"{info['fps']} FPS, {info['duration']} s, "
                  f"zvuk: {'ano' if info['has_audio'] else 'ne'}")
            if info["duration"] > 180 and args.interval < 2:
                print("      TIP: video je dlouhe, zvaz --interval 2 nebo 3")

            out_dir = PREVIEWS_DIR / video_id
            frame_files = extract_frames(video, out_dir / "frames", args.interval)
            sheets = make_contact_sheets(
                video_id, video.name, frame_files, args.interval,
                info["orientation"], out_dir,
            )
            print(f"      snimku: {len(frame_files)}, kontaktnich listu: {len(sheets)}")

            report["videos"].append({
                "id": video_id,
                "file": video.name,
                **info,
                "frames_dir": f"previews/{video_id}/frames",
                "contact_sheets": sheets,
            })
        except Exception as error:
            print(f"      CHYBA: {error}")

    report_path = PREVIEWS_DIR / "analysis.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    total_sheets = sum(len(v["contact_sheets"]) for v in report["videos"])
    print(f"\nHOTOVO. Zpracovano videi: {len(report['videos'])}, listu celkem: {total_sheets}")
    print(f"Kontaktni listy najdes ve slozce: {PREVIEWS_DIR}")
    print(f"Souhrn: {report_path}")


if __name__ == "__main__":
    main()
