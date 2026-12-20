"""Generate the short AI clip loops for the Reichman deck through the Gemini API.

Each clip slide in index.html has a panel that plays assets/clips/slide-NN.mp4
once the file exists; until then it shows an illustrated placeholder.

Usage, from the project folder:
  python -X utf8 video/generate_clips.py --dry-run           what would run, and the cost
  python -X utf8 video/generate_clips.py --slides 03         one test clip
  python -X utf8 video/generate_clips.py                     every clip that is still missing
  python -X utf8 video/generate_clips.py --slides 07 --force regenerate one clip

API key: the GEMINI_API_KEY environment variable, or else the first line of
%USERPROFILE%\\.secrets\\gemini_api_key. The key is never printed or saved here.
Prompts, model and settings: video/clip-prompts.json.
Needs: pip install google-genai imageio-ffmpeg
"""
import argparse
import base64
import json
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "video" / "clip-prompts.json"
RAW_DIR = ROOT / "video" / "raw"
OUT_DIR = ROOT / "assets" / "clips"
KEY_FILE = pathlib.Path.home() / ".secrets" / "gemini_api_key"

RUNNING = {"in_progress", "queued", "idle", "requires_continuation"}
MAX_WAIT = 15 * 60  # seconds to wait for one clip before giving up (resumable)


def load_key():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key and KEY_FILE.exists():
        lines = KEY_FILE.read_text(encoding="utf-8").strip().splitlines()
        key = lines[0].strip() if lines else ""
    if not key:
        sys.exit("No API key found. Set GEMINI_API_KEY, or save the key as the only line of "
                 f"{KEY_FILE}")
    return key


def seconds(duration):
    return int(str(duration).rstrip("s"))


def save_video(client, video, raw_path):
    """Write the generated video to raw_path, whether it came inline or as a file URI."""
    if getattr(video, "data", None):
        raw_path.write_bytes(base64.b64decode(video.data))
        return
    uri = getattr(video, "uri", None)
    if not uri:
        raise RuntimeError("the response has no video data and no URI")
    if "/files/" in uri:
        name = "files/" + uri.split("/files/")[1].split("?")[0].split(":")[0]
        for _ in range(60):
            info = client.files.get(name=name)
            state = getattr(getattr(info, "state", None), "name", "ACTIVE")
            if state == "ACTIVE":
                break
            if state == "FAILED":
                raise RuntimeError("the video file failed to process")
            time.sleep(5)
    data = client.files.download(file=uri)
    raw_path.write_bytes(data)


def generate(client, cfg, slide, prompt, raw_path):
    """Start (or resume) one clip and wait for it. The interaction id is kept in
    video/raw/slide-NN.id until the clip is saved, so a rerun after a crash or a
    timeout picks up the same paid request instead of starting a new one."""
    id_file = raw_path.with_suffix(".id")
    if id_file.exists():
        interaction_id = id_file.read_text(encoding="utf-8").strip()
        print(f"  slide {slide}: resuming interaction {interaction_id}", flush=True)
        interaction = client.interactions.get(interaction_id, timeout=60)
    else:
        print(f"  slide {slide}: sending the request", flush=True)
        interaction = client.interactions.create(
            model=cfg["model"],
            input=cfg["style"] + " Scene: " + prompt,
            response_format={
                "type": "video",
                "duration": cfg["duration"],
                "resolution": cfg["resolution"],
                "aspect_ratio": cfg["aspect_ratio"],
                "delivery": "uri",
            },
            timeout=900,  # the documented call returns once the clip is ready
        )
        id_file.write_text(interaction.id, encoding="utf-8")
    print(f"  slide {slide}: interaction {interaction.id}, status {interaction.status}", flush=True)
    started = time.time()
    while interaction.status in RUNNING:
        if time.time() - started > MAX_WAIT:
            raise RuntimeError(f"still '{interaction.status}' after {MAX_WAIT // 60} min; "
                               f"run the same command again to keep waiting for it")
        time.sleep(10)
        interaction = client.interactions.get(interaction.id, timeout=60)
        print(f"  slide {slide}: {interaction.status} ({time.time() - started:.0f}s)", flush=True)
    if interaction.status != "completed":
        id_file.unlink(missing_ok=True)
        raise RuntimeError(f"generation ended with status '{interaction.status}' "
                           f"(interaction {interaction.id}): {getattr(interaction, 'errors', None)}")
    video = getattr(interaction, "output_video", None)
    if video is None:
        raise RuntimeError(f"no video in the response (interaction {interaction.id})")
    save_video(client, video, raw_path)
    id_file.unlink(missing_ok=True)


def compress(raw_path, out_path):
    """Muted 1280px H.264 loop, small enough for GitHub Pages."""
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(raw_path), "-an",
                    "-vf", "scale=1280:-2", "-c:v", "libx264", "-crf", "26", "-preset", "slow",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)], check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slides", nargs="*", help="slide numbers, e.g. 03 07 (default: all)")
    ap.add_argument("--force", action="store_true", help="regenerate even if the clip exists")
    ap.add_argument("--dry-run", action="store_true", help="list the work and the cost, call nothing")
    ap.add_argument("--model", help="override the model from clip-prompts.json")
    args = ap.parse_args()

    cfg = json.loads(PROMPTS.read_text(encoding="utf-8"))
    if args.model:
        cfg["model"] = args.model
    wanted = [s.zfill(2) for s in args.slides] if args.slides else sorted(cfg["clips"])
    unknown = [s for s in wanted if s not in cfg["clips"]]
    if unknown:
        sys.exit(f"No prompt for slide(s): {', '.join(unknown)}")
    todo = [s for s in wanted if args.force or not (OUT_DIR / f"slide-{s}.mp4").exists()]

    cost = len(todo) * seconds(cfg["duration"]) * cfg["usd_per_second"]
    print(f"Model {cfg['model']}, {cfg['duration']} at {cfg['resolution']}: "
          f"{len(todo)} clip(s) to make ({', '.join(todo) or 'none'}), about ${cost:.2f}")
    if args.dry_run or not todo:
        return

    from google import genai
    client = genai.Client(api_key=load_key())
    # Fail fast: by default the SDK silently retries 429s and honours Retry-After,
    # which on a quota error looks like a hang with no output.
    try:
        from google.genai._gaos.utils.retries import RetryConfig
        client.interactions.sdk_configuration.retry_config = RetryConfig("none", None, False)
    except Exception:
        pass
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    failed = []
    for slide in todo:
        raw_path = RAW_DIR / f"slide-{slide}.mp4"
        out_path = OUT_DIR / f"slide-{slide}.mp4"
        print(f"slide {slide}: generating", flush=True)
        try:
            generate(client, cfg, slide, cfg["clips"][slide], raw_path)
            compress(raw_path, out_path)
            print(f"slide {slide}: saved {out_path.relative_to(ROOT)} "
                  f"({out_path.stat().st_size / 1e6:.1f} MB)", flush=True)
        except Exception as exc:  # keep going with the other slides
            failed.append(slide)
            print(f"slide {slide}: FAILED: {exc}", flush=True)
            if "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                print("Google refused the request (429: no quota). Video generation has no free "
                      "tier: enable billing for this key's project in Google AI Studio, then run "
                      "again. Stopping here.", flush=True)
                break
    if failed:
        sys.exit(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
