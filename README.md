# Voiceover and captions with ElevenLabs

Turn a script into a voiceover for Shorts, Reels, ads or explainers, with captions that match the voice. It is one Python file with no dependencies.

For each script you get:

- an MP3 of the voiceover
- an SRT file with short captions, ready to import into CapCut on a computer, Premiere Pro, DaVinci Resolve or YouTube
- a JSON file with the start and end time of every word, for Remotion or your own code

You see the character count first. Nothing is sent to ElevenLabs until you add `--make` and type `yes`.

## Use it

You need Python 3.9 or newer. Save your script as a plain text file, such as `hook.txt`. Then download the tool and see the plan:

```bash
curl -O https://raw.githubusercontent.com/aivoicedb/voiceover-captions-elevenlabs/main/voiceover.py
python voiceover.py hook.txt
```

In PowerShell, use `curl.exe` instead of `curl`.

```text
hook-e63cb5c0: 401 characters, about 21 seconds

Voice: tim-hook (fast, punchy Shorts and ads). Model: eleven_v4.
To record: 401 characters.
This voice uses 2x credits, though that can vary by plan. For the standard rate, use --voice miles.
Nothing was sent. Add --make to create the files.
```

Then record it:

```bash
export ELEVENLABS_API_KEY=your_key
python voiceover.py hook.txt --make
```

In PowerShell, set the key with `$env:ELEVENLABS_API_KEY = "your_key"`. The files are saved to a `voiceover` folder. Use `--out` to pick another.

A script can have up to 5,000 characters. You can pass several at once.

## Captions

Captions have up to four words. Use `--words 1` for one word at a time, or `--words 7` for longer lines. A caption also ends after a sentence or at a pause.

Changing `--words` on a script you already recorded is free, because the word times are saved. To record the same script again, add `--take 2`. That costs credits.

Tags such as `[laughs]` are left out of the captions. `eleven_v4` and `eleven_v3` act on these tags. Other models may read them aloud.

## Voices

| Name | Good for | Listen |
| --- | --- | --- |
| `tim-hook` (default, 2x credits) | Fast, punchy Shorts and ads | [Tim Hook](https://aivoicedb.com/voices/tim-hook) |
| `marcus` (2x credits) | Upbeat explainers and product videos | [Marcus](https://aivoicedb.com/voices/marcus) |
| `colby` (2x credits) | Warm Southern storytelling and history | [Colby](https://aivoicedb.com/voices/colby) |
| `miles` | Relaxed, chatty videos | [Miles](https://aivoicedb.com/voices/miles) |
| `don` | Steady, serious narration | [Don](https://aivoicedb.com/voices/don) |

The 2x rate can vary by plan. Miles and Don use the standard rate.

These are ElevenLabs Voice Library voices, so they need a paid ElevenLabs plan over the API. A Free key gets a 402 error. To use any other voice, pass its ID to `--voice`.

Avoid ElevenLabs Default voices such as George and Sarah. They expire on December 31, 2026.

## Good to know

- The seconds in the plan are an estimate. For script lengths and voices, see the [YouTube Shorts voice guide](https://aivoicedb.com/guides/youtube-shorts).
- Files are named after your script plus a short code, so a new version never replaces an old one.
- Captions show your script as you wrote it. If you write "$5", the caption says "$5".
- If a run stops, run it again. Finished scripts are not paid for twice.
- YouTube and TikTok ask you to label some AI-made content. Check their rules before you post.
- `--help` lists every option.

## Who makes this

[AIVoiceDB](https://aivoicedb.com) is independent and not affiliated with ElevenLabs. We promote the five voices above and may earn rewards when you use them. Tim Hook, Marcus and Colby earn us more.

Claude Code helped write this tool. The tests use a fake ElevenLabs server, so they cost nothing: `python -m unittest discover -s tests`. We have not run it against the real API yet, so start with one short script and tell us if something is off.

For articles and newsletters, see [article-to-podcast-elevenlabs](https://github.com/aivoicedb/article-to-podcast-elevenlabs). For whole books, see [epub-to-audiobook-elevenlabs](https://github.com/aivoicedb/epub-to-audiobook-elevenlabs).
