
import json
import subprocess
import sys
from pathlib import Path


# ==========================================
# MTB & SKI AI AUTO EDITOR
# HDR / SDR + CROP + TRANSPARENT TEXT OVERLAY
# ==========================================

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
PLAN_FILE = ROOT / "edit_plan.json"

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

# Text primo pres video
TITLE = "PRVNÍ POŘÁDNÝ SNÍH"
SUBTITLE = "KLÍNOVEC"

TITLE_DURATION = 2.5

# Pozice textu v obraze
TITLE_Y = "h*0.22"
SUBTITLE_Y = "h*0.22+100"

# HDR prevod
HDR_TONEMAP = "mobius"
HDR_NPL = 100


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
        "-show_entries",
        "stream=codec_type,color_transfer,color_primaries,color_space,color_range",
        "-of", "json",
        str(path)
    ])

    data = json.loads(result.stdout)

    video_stream = None
    has_audio = False

    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            video_stream = stream

        if stream.get("codec_type") == "audio":
            has_audio = True

    if video_stream is None:
        raise ValueError(f"Soubor nema video: {path.name}")

    return {
        "has_audio": has_audio,
        "transfer": video_stream.get("color_transfer", ""),
        "primaries": video_stream.get("color_primaries", ""),
        "matrix": video_stream.get("color_space", ""),
        "range": video_stream.get("color_range", "")
    }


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


def get_color_filter(info):
    transfer = info["transfer"]
    primaries = info["primaries"]
    matrix = info["matrix"]
    color_range = info["range"]

    # HDR HLG nebo PQ
    if transfer in ("arib-std-b67", "smpte2084"):
        if primaries != "bt2020":
            raise ValueError(
                "HDR video nema ocekavane BT.2020 primaries."
            )

        if matrix not in ("bt2020nc", "bt2020_ncl"):
            raise ValueError(
                f"Nepodporovana HDR matice: {matrix}"
            )

        if color_range not in ("tv", "limited"):
            raise ValueError(
                f"Nepodporovany HDR rozsah: {color_range}"
            )

        print(
            f"  HDR detekovano: {transfer}, "
            "BT.2020 -> SDR BT.709"
        )

        return (
            "zscale="
            f"primariesin=2020:"
            f"transferin={transfer}:"
            "matrixin=2020_ncl:"
            "rangein=limited:"
            "transfer=linear:"
            f"npl={HDR_NPL},"
            "format=gbrpf32le,"
            f"tonemap=tonemap={HDR_TONEMAP}:"
            "param=0.3:desat=2.0,"
            "zscale="
            "primaries=709:"
            "transfer=709:"
            "matrix=709:"
            "range=limited,"
            "format=yuv420p"
        )

    # SDR BT.709
    print("  SDR detekovano: BT.709 bez HDR tone mappingu")

    return (
        "zscale="
        "primaries=709:"
        "transfer=709:"
        "matrix=709:"
        "range=limited,"
        "format=yuv420p"
    )


def prepare_text():
    print("\nPripravuji textovy overlay...")

    title_file = OUTPUT_DIR / "_overlay_title.txt"
    subtitle_file = OUTPUT_DIR / "_overlay_subtitle.txt"

    title_file.write_text(TITLE, encoding="utf-8")
    subtitle_file.write_text(SUBTITLE, encoding="utf-8")

    font = Path("C:/Windows/Fonts/segoeuib.ttf")

    if not font.exists():
        font = Path("C:/Windows/Fonts/arialbd.ttf")

    if not font.exists():
        raise FileNotFoundError(
            "Nenasel jsem tucne pismo Segoe UI ani Arial."
        )

    print(f"Pouzite pismo: {font.name}")

    return title_file, subtitle_file, font


def create_text_filter(title_file, subtitle_file, font):
    title_path = escape_filter_path(title_file)
    subtitle_path = escape_filter_path(subtitle_file)
    font_path = escape_filter_path(font)

    # Text se zobrazi pouze behem prvnich 2.5 sekund.
    title_filter = (
        "drawtext="
        f"fontfile='{font_path}':"
        f"textfile='{title_path}':"
        "expansion=none:"
        "fontcolor=white:"
        "fontsize=76:"
        "x=(w-text_w)/2:"
        f"y={TITLE_Y}:"
        "borderw=2:"
        "bordercolor=black@0.35:"
        "shadowcolor=black@0.55:"
        "shadowx=0:"
        "shadowy=3:"
        f"enable='between(t,0,{TITLE_DURATION})'"
    )

    subtitle_filter = (
        "drawtext="
        f"fontfile='{font_path}':"
        f"textfile='{subtitle_path}':"
        "expansion=none:"
        "fontcolor=white@0.90:"
        "fontsize=38:"
        "x=(w-text_w)/2:"
        f"y={SUBTITLE_Y}:"
        "borderw=1:"
        "bordercolor=black@0.30:"
        "shadowcolor=black@0.45:"
        "shadowx=0:"
        "shadowy=2:"
        f"enable='between(t,0,{TITLE_DURATION})'"
    )

    return title_filter + "," + subtitle_filter


def render_video_body(plan, body_file, title_file, subtitle_file, font):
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

    if width / height != 9 / 16:
        print("UPOZORNENI: Vystupni rozliseni neni presne 9:16.")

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

        info = probe_video(path)

        if not info["has_audio"]:
            raise ValueError(f"Video nema zvukovou stopu: {filename}")

        color_filter = get_color_filter(info)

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
            f"{color_filter}"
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

    # Spojeni jednotlivych klipu
    concat_filter = (
        "".join(concat_inputs)
        + f"concat=n={len(clips)}:v=1:a=1"
        + "[vbase][aout]"
    )

    filters.append(concat_filter)

    # TEXT SE PRIDAVA AZ NA HOTOVE VIDEO.
    # Zadna cerna obrazovka se nevytvari.
    text_filter = create_text_filter(
        title_file,
        subtitle_file,
        font
    )

    filters.append(
        "[vbase]"
        + text_filter
        + "[vout]"
    )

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
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-colorspace", "bt709",
        "-color_range", "tv",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-video_track_timescale", "90000",
        "-movflags", "+faststart",
        str(body_file)
    ]

    print("\nRenderuji video s textem primo pres obraz...")
    print(f"Delka videa: {expected_duration:.2f} s")

    run_command(command)

    return expected_duration


def render(plan):
    width = int(plan["width"])
    height = int(plan["height"])
    fps = int(plan["fps"])

    if width <= 0 or height <= 0 or fps <= 0:
        raise ValueError("Neplatne rozliseni nebo FPS.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    mode = str(plan.get("mode", "MTB")).lower()

    output_file = OUTPUT_DIR / f"{mode}_reel.mp4"
    body_file = OUTPUT_DIR / "_body.mp4"

    title_file, subtitle_file, font = prepare_text()

    body_duration = render_video_body(
        plan,
        body_file,
        title_file,
        subtitle_file,
        font
    )

    if not body_file.exists():
        raise RuntimeError("Hlavni video nebylo vytvoreno.")

    # Vystup nahradime az po uspesnem renderovani.
    body_file.replace(output_file)

    if not output_file.exists():
        raise RuntimeError("Vystupni video nebylo vytvoreno.")

    size_mb = output_file.stat().st_size / (1024 * 1024)

    print("\n===================================")
    print("RENDEROVANI DOKONCENO!")
    print(f"Soubor: {output_file}")
    print(f"Delka videa: {body_duration:.2f} s")
    print(f"Velikost: {size_mb:.2f} MB")
    print("Text: transparentni overlay primo ve videu")
    print("Bez samostatne cerne uvodni obrazovky")
    print("Barevny vystup: SDR BT.709")
    print("===================================")

    for path in (title_file, subtitle_file):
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
