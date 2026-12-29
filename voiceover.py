#!/usr/bin/env python3
"""Turn a script into a voiceover and matching captions with ElevenLabs. Python 3.9+, no dependencies."""
import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# AIVoiceDB catalog voices. We promote these and may earn rewards when you use them. Tim Hook, Marcus and Colby earn us more.
VOICES = {
    "tim-hook": ("apOzcbHULxCnvWfHPd41", "fast, punchy Shorts and ads", 215),
    "marcus": ("egdQA558M1sKeWXK6DIf", "upbeat explainers and product videos", 206),
    "colby": ("XXxEgZQUteXm4aqJs5PQ", "warm Southern storytelling and history", 177),
    "miles": ("vSjOBQp24DUB2COr2xI9", "relaxed, chatty videos", 212),
    "don": ("8IbUB2LiiCZ85IJAHNnZ", "steady, serious narration", 161),
}
# These have a custom rate, so ElevenLabs charges extra credits. The multiplier can vary by plan.
DOUBLE_CREDITS = {VOICES[name][0] for name in ("tim-hook", "marcus", "colby")}
MODELS = ("eleven_v4", "eleven_v3", "eleven_flash_v2_5", "eleven_multilingual_v2")
LIMIT = 5000  # characters in one request, which every model above allows
PAUSE = 0.5  # seconds of silence that end a caption
ONE_BY_ONE = "\u3040-\u30ff\u3400-\u9fff"  # Japanese and Chinese are written without spaces
OPENING = r"(\[{\u201c\u2018\u3008\u300a\u300c\u300e\u3010\uff08"
CLOSING = r"\"')\]\u201d\u2019\u3009\u300b\u300d\u300f\u3011\uff09"


class Problem(Exception):
    """An error with a message for the user."""


def explain(status, body):
    try:
        detail = json.loads(body).get("detail")
        code = (detail.get("code") or detail.get("status") or "") if isinstance(detail, dict) else ""
    except (ValueError, AttributeError):
        code = ""
    if status == 401:
        return "ElevenLabs rejected the key, or the account is out of credits." + (f" ({code})" if code else "")
    if status == 402 and code in ("", "paid_plan_required"):
        return "This voice needs a paid ElevenLabs plan over the API. (402)"
    if status == 404 and code in ("", "voice_not_found"):
        return "ElevenLabs can't find this voice ID. (404)"
    return f"ElevenLabs returned HTTP {status}." + (f" ({code})" if code else "")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect, because that would send the API key to another address."""

    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def speak(text, voice, model, key):
    """Return (mp3 bytes, timing of each character, characters charged). Retries only when told to slow down."""
    base = os.environ.get("ELEVENLABS_BASE_URL", "https://api.elevenlabs.io").rstrip("/")
    request = urllib.request.Request(
        f"{base}/v1/text-to-speech/{urllib.parse.quote(voice, safe='')}/with-timestamps?output_format=mp3_44100_128",
        data=json.dumps({"text": text, "model_id": model}).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json"},
    )
    for wait in (5, 20, None):
        try:
            with OPENER.open(request, timeout=600) as response:
                answer = json.loads(response.read())
                return base64.b64decode(answer["audio_base64"]), answer.get("alignment") or answer.get("normalized_alignment"), response.headers.get("character-cost")
        except urllib.error.HTTPError as error:
            message = explain(error.code, error.read())
            if error.code != 429 or wait is None:
                raise Problem(message)
            print(f"  ElevenLabs asked us to slow down. Trying again in {wait} seconds.")
            time.sleep(float(os.environ.get("VOICEOVER_WAIT", wait)))
        except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
            raise Problem(f"Connection to ElevenLabs failed: {getattr(error, 'reason', error)}")
        except (ValueError, KeyError, TypeError):
            raise Problem("ElevenLabs sent an answer this tool can't read.")


def find_words(alignment):
    """Return the words as [{"text", "start", "end", "space"}]. Leaves out tags such as [laughs]."""
    try:
        times = list(zip(alignment["characters"], alignment["character_start_times_seconds"], alignment["character_end_times_seconds"]))
    except (KeyError, TypeError):
        return []
    text = "".join(letter for letter, _, _ in times)
    clock = [(start, end) for letter, start, end in times for _ in letter]
    spoken = re.sub(r"\[[^\[\]]*\]", lambda tag: " " * len(tag[0]), text)
    words = []
    for match in re.finditer(rf"[{OPENING}]*[{ONE_BY_ONE}][^\w\s{OPENING}]*|[^\s{ONE_BY_ONE}]+", spoken):
        first, last = match.span()
        words.append({"text": match[0], "start": clock[first][0], "end": clock[last - 1][1],
                      "space": first > 0 and spoken[first - 1].isspace()})
    return words


def captions(words, most, width=32):
    """Group words into (start, end, text). A caption ends after a sentence, at a pause, or when it is full."""
    groups = []
    for word in words:
        if groups:
            group = groups[-1]
            length = len("".join(" " * other["space"] + other["text"] for other in [*group, word]).strip())
            ended = re.search(rf"[.!?\u2026\u3002\uff01\uff1f][{CLOSING}]*$", group[-1]["text"])
            if not (ended or len(group) >= most or length > width or word["start"] - group[-1]["end"] >= PAUSE):
                group.append(word)
                continue
        groups.append([word])
    result = []
    for number, group in enumerate(groups):
        text = "".join(" " * word["space"] + word["text"] for word in group).strip()
        start, end = group[0]["start"], group[-1]["end"]
        following = groups[number + 1][0]["start"] if number + 1 < len(groups) else None
        if following is not None and following - end < PAUSE:
            end = following  # no gap and no overlap between captions
        else:
            end = max(end, start + 0.05)
        result.append((start, end, text))
    return result


def srt(items):
    def clock(seconds):
        total = max(0, round(seconds * 1000))
        return f"{total // 3600000:02}:{total // 60000 % 60:02}:{total // 1000 % 60:02},{total % 1000:03}"

    return "\n".join(f"{number}\n{clock(start)} --> {clock(end)}\n{text}\n" for number, (start, end, text) in enumerate(items, 1))


def save(path, data):
    """Write to a temporary file first, so a stopped run never leaves half a file."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def read_script(name):
    path = Path(name)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise Problem(f"Can't read {name}: {getattr(error, 'strerror', None) or 'it is not UTF-8 text'}")
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not re.search(r"\w", text):
        raise Problem(f"{name} has no words in it.")
    if len(text) > LIMIT:
        raise Problem(f"{name} has {len(text):,} characters. Split it into scripts of up to {LIMIT:,}.")
    return path.stem, text


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="Turn a script into a voiceover and matching captions with ElevenLabs.")
    parser.add_argument("scripts", nargs="+", metavar="script", help="a text file, up to 5,000 characters")
    parser.add_argument("--make", action="store_true", help="create the audio; without this, only show the plan")
    parser.add_argument("--voice", default="tim-hook", help=f"{', '.join(VOICES)}, or any ElevenLabs voice ID (default: tim-hook)")
    parser.add_argument("--model", default="eleven_v4", choices=MODELS, help="default: eleven_v4")
    parser.add_argument("--words", type=int, default=4, help="most words in one caption (default: 4)")
    parser.add_argument("--take", type=int, default=1, help="use 2, 3 and so on to record the same script again")
    parser.add_argument("--out", default="voiceover", help="output folder (default: voiceover)")
    parser.add_argument("--yes", action="store_true", help="don't ask before spending credits")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except Problem as problem:
        print(f"Error: {problem}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nStopped. Finished scripts are saved. Run the same command again to continue.", file=sys.stderr)
        return 130


def run(args):
    if args.words < 1 or args.take < 1:
        raise Problem("--words and --take must be 1 or more.")
    voice, note, pace = VOICES.get(args.voice.lower(), (args.voice, "your own choice", 160))
    out = Path(args.out)
    plan = {}
    for name in args.scripts:
        stem, text = read_script(name)
        code = hashlib.sha256(json.dumps([voice, args.model, args.take, text]).encode()).hexdigest()[:8]
        plan.setdefault(code, (f"{stem}-{code}", text))
    new = {code: item for code, item in plan.items() if not (out / f"{item[0]}.mp3").exists()}
    for code, (name, text) in plan.items():
        words = len(re.findall(rf"[{ONE_BY_ONE}]|[^\s{ONE_BY_ONE}]+", text))
        print(f"{name}: {len(text):,} characters, about {max(1, round(words / pace * 60))} seconds{'' if code in new else ', already recorded'}")
    total = sum(len(text) for _, text in new.values())
    print(f"\nVoice: {args.voice} ({note}). Model: {args.model}.\nTo record: {total:,} characters.")
    if new and voice in DOUBLE_CREDITS:
        print("This voice uses 2x credits, though that can vary by plan. For the standard rate, use --voice miles.")
    if not args.make:
        print("Nothing was sent. Add --make to create the files.")
        return 0
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if new:
        if not key:
            raise Problem("Set ELEVENLABS_API_KEY first.")
        if not all(33 <= ord(letter) <= 126 for letter in key):
            raise Problem("ELEVENLABS_API_KEY has a space, line break or other character that can't be in a key.")
        if not args.yes and not agreed(total, voice in DOUBLE_CREDITS):
            print("Nothing was sent.")
            return 1
        out.mkdir(parents=True, exist_ok=True)
    charged = 0
    for code, (name, text) in plan.items():
        if code in new:
            print(f"Recording {name}")
            audio, alignment, cost = speak(text, voice, args.model, key)
            save(out / f"{name}.mp3", audio)
            save(out / f"{name}.json", json.dumps(find_words(alignment), ensure_ascii=False, indent=1).encode())
            charged += int(cost) if (cost or "").isdigit() else 0
        try:
            words = json.loads((out / f"{name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"{name}.json is missing or damaged, so its captions were left alone. --take {args.take + 1} records it again and costs credits.")
            continue
        if words:
            save(out / f"{name}.srt", srt(captions(words, args.words)).encode())
        else:
            print(f"ElevenLabs sent no timing for {name}, so it has no captions.")
    print(f"Saved in {out}")
    if charged:
        print(f"ElevenLabs reported a cost of {charged:,} characters.")
    return 0


def agreed(total, double):
    try:
        answer = input(f"\nThis uses your ElevenLabs credits for {total:,} characters{' at 2x' if double else ''}. Type yes to continue: ")
    except EOFError:
        return False
    return answer.strip().lower() == "yes"


if __name__ == "__main__":
    sys.exit(main())
