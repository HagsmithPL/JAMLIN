# JAMLIN 0.1.4 🎸

**Give your AI a band.**

Created by **HagsmithPL & Sama (ChatGPT)**

**Jam + Gremlin = JAMLIN.** A tiny, chaotic musical creature that lives in your AI’s workspace and helps it make music with you.

Bring a ridiculous idea, trade riffs, try two versions of a chorus and decide together which one to keep. Playing together is the point.

- **Jamlin Core** plays the instruments and effects.
- **Jamlin Brain** develops motifs, arranges parts and tries variations.
- **Jamlin Studio** manages sounds, renders and sessions.
- **Jamlin Ears** analyzes audio and helps your AI reflect on the performance.

All four come in one ZIP. You get the final say on what sounds good.

## Start here

Give your AI this repository link. If its workspace cannot download from GitHub, attach the source ZIP directly. Try this prompt.

> Read AGENTS.md and play JAMLIN with me. Write a short hook, let another instrument answer, then bring it back changed. Send me both takes as WAVs. Use the included sounds.

Your AI needs a workspace that can extract files, compile C and run programs to make audio. With Python alone it can still write editable scores. JAMLIN has no bundled AI model or account requirement.

**No extra sound packs needed to start.** For a particular sound, such as a fingerpicked guitar, your AI may want a recording. Some workspaces can fetch it directly. Others restrict downloads or tools. Only help with a file when your AI explains what it adds and how to supply it. You can always skip it or offer a recording of your own. There is one edition for everyone.

## Hear the difference

Try [Bloom](examples/bloom.json) to hear a lead change timbre halfway through a phrase sequence. The bass stays steady while the band answers. A shortened melody returns over fewer instruments. Change a single note or rewrite the whole thing.

```sh
python3 jamlin.py jam examples/bloom.json runs/demo
python3 jamlin.py reflect runs/demo
```

Listen to both WAVs in runs/demo. The short reply points to editable scores and the [playing guide](GUIDE.md#playing-and-exploring). No sample download is needed.

The included [starter](examples/start.json) is a four-bar breakbeat at 128 BPM. It protects the kick and asks the second half to open up. Take A plays the original arrangement. Take B changes one musical idea. The report explains the edit so you can keep it, change it or try another.

## Try it locally

From the repository root on Linux, use Python 3.10+, a POSIX shell and a C99 compiler with libm. The first render builds the instrument locally. The starter needs no network, accounts, pip packages or sample downloads.

```sh
python3 jamlin.py doctor
python3 jamlin.py play examples/start.json runs/first --render
```

Open `runs/first/A.wav` and `runs/first/B.wav`. Edit the JSON scores alongside them, or change the brief and use a new output directory. Leave off `--render` for Python-only planning.

## What you can play

- Compose from a seed, write individual notes or edit MIDI. Vary phrasing, timing and dynamics.
- Shape 14 synth engines with effects, automation, sidechains and mastering tools.
- Fit guitar parts to strings, map vocal syllables to MIDI and check recorded audio for pitch or level problems. Realistic sampled instruments, amp models and singing voices need separate assets.
- Compare level-matched takes. Save a preference only when you want it remembered.

[Command guide](GUIDE.md) · [Native engine](core/README.md) · [Agent entry point](AGENTS.md) · [Examples](examples/)

## Testing and privacy

Run `python3 audit.py` to check files against the included release inventory. Run `sh check.sh` for fresh tests on Linux with GCC, G++ and sanitizer support. Optional bank and plugin checks need their own local assets.

Use trusted inputs. Project files can reference local paths and optional plugins execute native code. Review unfamiliar projects in an isolated workspace. Keep private material under `private/` and renders under `runs/`. Both are ignored by Git. Review staged changes before publishing.

[MIT](LICENSE) for original JAMLIN work. [Third-party terms](LICENSING.md) · [Credits](CREDITS.md)
