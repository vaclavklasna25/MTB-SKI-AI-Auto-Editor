
import json
import subprocess
import sys
from pathlib import Path


# ==========================================
# MTB & SKI AI AUTO EDITOR
# Renderovani + uvodni titulkova obrazovka
# ==========================================

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
PLAN_FILE = ROOT / "edit_plan.json"

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

# Nastaveni uvodni obrazovky
TITLE = "PRVNÍ POŘÁDNÝ SNÍH"
SUBTITLE = "KLÍNOVEC"
TITLE_DURATION = 2.5


def run_command(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )

    if result.returncode != 0:
        print("\nCHYBA FFmpeg:")
        print(result.stderr[-6000:])
        raise RuntimeError("FFmpeg nedokazal zpracovat video.")

    return result


def check_tools():
    for tool in (FFMPEG, FFPROBE):
        result = subprocess.run(
            [tool, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace"
        )

        if result.returncode != 0:
            raise RuntimeError(f"Nepodarilo se spustit {tool}.")

    print("FFmpeg: OK")
    print("FFprobe: OK")


def load_plan():
    if not PLAN_FILE.exists():
        raise FileNotFoundError(f"Chybi strihovy plan: {PLAN_FILE}")

    with PLAN_FILE.open("r", encoding="utf-8") as file:
        plan = json.load(file)

    for key in ("clips", "fps", "width", "height"):
        if key not in plan:
            raise ValueError(f"V JSON chybi polozka: {key}")

    if not plan["clips"]:
        raise ValueError("Strihovy plan neobsahuje zadne klipy.")

    return plan


def probe_video(path):
    result = run_command([
        FFPROBE,
        "-v", "error",
        "-show_entries", "stream=codec_type",
        "-of", "json",
        str(path)
    ])

    data = json.loads(result.stdout)

    has_video = any(
        stream.get("codec_type") == "video"
        for stream in data.get("streams", [])
    )

    has_audio = any(
        stream.get("codec_type") == "audio"
        for stream in data.get("streams", [])
    )

    if not has_video:
        raise ValueError(f"Soubor nema video: {path.name}")

    return has_audio


def build_atempo(speed):
    if speed <= 0:
        raise ValueError("Rychlost musi byt vetsi nez nula.")

    if speed < 0.5 or speed > 2.0:
        raise ValueError("Podporovana rychlost je 0.5 az 2.0.")

    return f"atempo={speed:.5f}"


def escape_filter_path(path):
    value = Path(path).resolve().as_posix()
    value = value.replace(":", r"\:")
    value = value.replace("'", r"\'")
    return value


def create_title_card(width, height, fps):
    print("\nVytvarim uvodni obrazovku...")

    title_file = OUTPUT_DIR / "_title.txt"
    subtitle_file = OUTPUT_DIR / "_subtitle.txt"
    title_video = OUTPUT_DIR / "_title.mp4"

    title_file.write_text(TITLE, encoding="utf-8")
    subtitle_file.write_text(SUBTITLE, encoding="utf-8")

    font = Path("C:/Windows/Fonts/arial.ttf")

    if not font.exists():
        font = Path("C:/Windows/Fonts/segoeui.ttf")

    if not font.exists():
        raise FileNotFoundError(
            "Nenasel jsem vhodne pismo ve Windows."
        )

    font_path = escape_filter_path(font)
    title_path = escape_filter_path(title_file)
    subtitle_path = escape_filter_path(subtitle_file)

    video_filter = (
        f"drawtext=fontfile='{font_path}':"
        f"textfile='{title_path}':"
        "fontcolor=white:"
        "fontsize=68:"
        "x=(w-text_w)/2:"
        "y=h*0.43:"
        "shadowcolor=black@0.35:"
        "shadowx=2:shadowy=2,"
        f"drawtext=fontfile='{font_path}':"
        f"textfile='{subtitle_path}':"
        "fontcolor=white@0.85:"
        "fontsize=42:"
        "x=(w-text_w)/2:"
        "y=h*0.52:"
        "shadowcolor=black@0.35:"
        "shadowx=2:shadowy=2,"
        "fade=t=in:st=0:d=0.35,"
        f"fade=t=out:st={TITLE_DURATION - 0.35}:d=0.35,"
        "format=yuv420p"
    )

    command = [
        FFMPEG,
        "-hide_banner",
        "-y",
        "-f", "lavfi",
        "-i",
        f"color=c=black:s={width}x{height}:r={fps}:d={TITLE_DURATION}",
        "-f", "lavfi",
        "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        "-vf", video_filter,
        "-t", str(TITLE_DURATION),
        "-r", str(fps),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-video_track_timescale", "90000",
        str(title_video)
    ]

    run_command(command)

    print("Uvodni obrazovka: OK")
    return title_video


def render_video_body(plan, body_file):
    clips = plan["clips"]

    width = int(plan["width"])
    height = int(plan["height"])
    fps = int(plan["fps"])

    inputs = []
    filters = []
    concat_inputs = []

    expected_duration = 0.0

    print("\nNacitam strihovy plan...")
    print(f"Rezim: {plan.get('mode', 'MTB')}")
    print(f"Rozliseni: {width}x{height}")
    print(f"FPS: {fps}")
    print(f"Pocet klipu: {len(clips)}")

    for index, clip in enumerate(clips):
        filename = clip["file"]
        start = float(clip["start"])
        end = float(clip["end"])
        speed = float(clip.get("speed", 1.0))

        if not filename or Path(filename).name != filename:
            raise ValueError(f"Neplatny nazev souboru: {filename}")

        if start < 0 or end <= start:
            raise ValueError(f"Neplatny casovy usek: {filename}")

        if not 0.5 <= speed <= 2.0:
            raise ValueError(f"Neplatna rychlost: {filename}")

        path = INPUT_DIR / filename

        if not path.is_file():
            raise FileNotFoundError(f"Video nebylo nalezeno: {path}")

        has_audio = probe_video(path)

        if not has_audio:
            raise ValueError(f"Video nema zvukovou stopu: {filename}")

        inputs.extend(["-i", str(path)])

        duration = (end - start) / speed
        expected_duration += duration

        video_filter = (
            f"[{index}:v:0]"
            f"trim=start={start}:end={end},"
            f"setpts=(PTS-STARTPTS)/{speed},"
            f"scale={width}:{height}:"
            "force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            "setsar=1,"
            f"fps={fps},"
            "format=yuv420p"
            f"[v{index}]"
        )

        audio_filter = (
            f"[{index}:a:0]"
            f"atrim=start={start}:end={end},"
            "asetpts=PTS-STARTPTS,"
            f"{build_atempo(speed)},"
            "aresample=48000"
            f"[a{index}]"
        )

        filters.append(video_filter)
        filters.append(audio_filter)

        concat_inputs.append(f"[v{index}][a{index}]")

        print(
            f"Pripraven klip {index + 1}/{len(clips)}: "
            f"{filename} ({duration:.2f} s)"
        )

    concat_filter = (
        "".join(concat_inputs)
        + f"concat=n={len(clips)}:v=1:a=1"
        + "[vout][aout]"
    )

    filters.append(concat_filter)

    command = [
        FFMPEG,
        "-hide_banner",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filters),
        "-map", "[vout]",
        "-map", "[aout]",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-video_track_timescale", "90000",
        "-movflags", "+faststart",
        str(body_file)
    ]

    print("\nRenderuji hlavni video...")
    print(f"Delka hlavniho videa: {expected_duration:.2f} s")

    run_command(command)

    return expected_duration


def join_title_and_video(title_video, body_video, output_file):
    print("\nSpojuji uvodni obrazovku s videem...")

    concat_file = OUTPUT_DIR / "_concat_list.txt"

    def concat_path(path):
        value = Path(path).resolve().as_posix()
        return value.replace("'", "'\\''")

    concat_file.write_text(
        "file '" + concat_path(title_video) + "'\n"
        "file '" + concat_path(body_video) + "'\n",
        encoding="utf-8"
    )

    command = [
        FFMPEG,
        "-hide_banner",
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c", "copy",
        "-movflags", "+faststart",
        str(output_file)
    ]

    run_command(command)


def render(plan):
    width = int(plan["width"])
    height = int(plan["height"])
    fps = int(plan["fps"])

    if width <= 0 or height <= 0 or fps <= 0:
        raise ValueError("Neplatne rozliseni nebo FPS.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    mode = str(plan.get("mode", "MTB")).lower()

    output_file = OUTPUT_DIR / f"{mode}_reel.mp4"
    title_video = OUTPUT_DIR / "_title.mp4"
    body_video = OUTPUT_DIR / "_body.mp4"

    title_video = create_title_card(width, height, fps)

    body_duration = render_video_body(plan, body_video)

    join_title_and_video(title_video, body_video, output_file)

    if not output_file.exists():
        raise RuntimeError("Vystupni video nebylo vytvoreno.")

    size_mb = output_file.stat().st_size / (1024 * 1024)

    print("\n===================================")
    print("RENDEROVANI DOKONCENO!")
    print(f"Soubor: {output_file}")
    print(f"Delka hlavniho videa: {body_duration:.2f} s")
    print(f"Delka titulku navic: {TITLE_DURATION:.2f} s")
    print(f"Velikost: {size_mb:.2f} MB")
    print("===================================")

    # Pomocne soubory uklidime az po uspesnem dokonceni.
    for path in (
        title_video,
        body_video,
        OUTPUT_DIR / "_title.txt",
        OUTPUT_DIR / "_subtitle.txt",
        OUTPUT_DIR / "_concat_list.txt"
    ):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def main():
    try:
        check_tools()
        plan = load_plan()
        render(plan)

    except Exception as error:
        print("\nCHYBA:")
        print(error)
        sys.exit(1)


if __name__ == "__main__":
    main()
