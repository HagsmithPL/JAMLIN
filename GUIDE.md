# JAMLIN command guide

Run commands from the repository root. [Quick start](README.md)

All JSON brief arguments also accept `-` for stdin. Paths resolve from the current working directory. Output directories are new-only. The program reports unavailable options and can return a single take or a plan. Check `scores`, `blocked`, `reason` and `audio` before claiming a render. Use trusted local projects. Inspect paths and permissions before executing supplied code or rendering local assets.

## Playing and exploring

Run only the lines you need. The CLI prints JSON. Compact commands leave detailed files in the output directory.

```sh
python3 jamlin.py explore
python3 jamlin.py explore recipe
python3 jamlin.py explore perform
python3 jamlin.py explore sounds
python3 jamlin.py jam examples/bloom.json runs/demo
python3 jamlin.py inspect runs/demo/A.json --track lead_base --limit 8
python3 jamlin.py audition runs/demo/A.json lead runs/solo
python3 jamlin.py reflect runs/demo
python3 jamlin.py render runs/demo/B.json runs/replay
```

- `doctor --schema` aliases `explore recipe`. The example shows accepted fields together. Normally choose chords or degrees. Explicit chords take precedence. Custom parts replace defaults. `doctor --probe` reuses successful compiler checks for up to 30 minutes with matching paths and compiler metadata. Use --refresh to repeat. Network checks are always explicit.
- `jam` runs play with rendering, reuses the build and summarizes the edit and signal issues. With no compiler or build it can save unrendered plans for briefs without measured balance. Full reports stay on disk. For multiple briefs use checkpoint below. `render` plays one score exactly as authored without generating alternatives.
- `inspect` shows native and sample parts, patches, effects and six note events per track. Use --offset and --limit to page. Times are frames. `audition` makes a dry solo of a native stem, independent performance or native submix. `reflect` shows intent, first peak, lineup changes by bar and a listening question. It cannot judge emotion.
- See [Bloom](examples/bloom.json). The optional top-level exact_motif uses every degree of the given motif in active lead bars before development, humanization and B edits. Degree zero starts at MIDI 60 plus the root pitch class. Use an unlocked lead with positive density and energy at least 0.5. Ordinary recipes keep the original chord-following first note and probabilistic rhythm.
- Section develop accepts invert, reverse or fragment. Transition accepts pickup into a later lead, fill on an active snare, or breath to soften late attacks. These respond to the notes present. A pickup needs a gap. Top-level respond lists roles. Bass and arp try short chord-tone answers in rests, hats accent the lead and chords can move a crowded top voice down. Protected parts are skipped.
- Section voices maps track IDs to engine, patch, adsr, velocity multipliers [first,last] or a parameter ramp [index,from,to] in native units. Ramps use 17 control points. Timbral changes get separate stems for release tails, up to 16 native tracks total. In Bloom, lead_base and lead_s1 feed lead. Measure levels again after changing sounds. Arrangement reviews precede timbre splits.

## Connecting samples

```sh
python3 jamlin.py palette "warm pad"
python3 jamlin.py palette piano
python3 jamlin.py mount runs/demo/A.json lead_base runs/keys --links
```

Palette ranks native test patches by role and spectral brightness. These are starting points. Sample search puts likely sustains before releases using filename hints. Check the source before playing. Mount defaults to VCSL Kawai Player piano sustains. It plans just the pitches and velocity layers in the part, up to two semitones from a recorded root. It leaves other parts and mix routing intact. The recordings label MIDI 72 as C4. The mapping uses four approximate velocity bands and no automatic release noises.

With a cold cache, the last command reports missing files, cost and links. After permission use --fetch --render instead of --links with a fresh output folder. The 25,000,000 byte budget covers the missing subset. Raise --budget only deliberately. Supply files offline under cache/kawai using original basenames, or set --cache. A complete cache writes A.json even without --fetch. The index verifies sizes and audio signatures only. Use trusted assets. Paths resolve from the repository root.

For local sounds use `mount SCORE TRACK OUT --bank BANK.json --render`. The same object works in a play brief under `"mount":{"lead": BANK_OBJECT}`. Choose one of the following bank formats.

- `{"path":"private/C4.wav","root":60}` for a known isolated WAV within three semitones.
- `{"sfz":"private/keys.sfz"}` for supported local SFZ regions.
- `{"regions":[{"path":"private/note.wav","root":60,"key":[58,62]}]}` for explicit performance zones including velocity, release and round robin options.

Mount replaces the selected synth while preserving written notes. Keep the original score for the synth version. Use render for a fully sampled score. A bank with missing attacks can fail at render time. Choose a fuller bank or edit the performance. No automatic substitution. Check level in the mix before choosing a take.

## Write, audition, revise

`play BRIEF OUT [--render] [--memory FILE]` accepts any one of the following.

- `{"recipe":{"genre":"garage","seed":16,"bpm":132,"sections":[{"bars":4,"energy":1}]}}` uses [compose.py](core/compose.py). Override `motif` with rows of beat, duration, scale degree and velocity. Supply custom rhythms, parts and chords. These templates are starting points.
- `{"beats":{"bpm":126,"beats":8,"tracks":[{"id":"lead","engine":"analog","beat_notes":[[0,1,64,90],[2,1,62,82],[4,1,64,94],[6,1,62,82]]}]},"focus":"melody"}` plays written pitches. Beat zero starts the piece. MIDI 60 is C4.
- `{"score":"runs/first/B.json","bpm":128,"meter":4,"style":"breakbeat","roles":{"lead":"lead"},"protect":["kick"]}` develops an existing native score. Inline scores work too. Roles map standard roles to custom track IDs. The arrangement editor targets routed native note tracks. Use the instrument directly for arbitrary sample graphs.

A is the baseline. B changes one musical idea. The report names the edit and the observation that prompted it. `focus` accepts auto, melody, dialogue, contrast, groove, low_end or transition. `move` explicitly requests turn, answer, lift, pocket, duck or space. `pivot` is a one-based bar for lift and space. `explore` varies close choices deterministically. `protect` keeps named tracks out of the edit. Humanization, bus effects and optional balancing can still affect the sound. With a dry or simple static mix, `balance:true` measures active stem levels, applies one common mix plan to both takes and adds peak limiting. `targets` adjusts active dBFS per role. `space:true` adds tempo delay, EQ and room to melodic parts. These two options require rendering. A dry input receives a basic mix for playback.

```sh
python3 jamlin.py remember runs/first/report.json B preferences.jsonl "The second instrument left room for the hook."
python3 jamlin.py play examples/start.json runs/next --memory preferences.jsonl
python3 jamlin.py compare runs/first/A.wav runs/first/B.wav runs/matched
```

Store actual listening decisions only. For auto selection, A avoids repeating that move in the same style, B favors it and reset removes the bias. Explicit moves override memory. Reasons are retained for the next AI. Memory stays local and travels only if you choose to share the file. The program does not train a model. `compare` accepts two authorized, non-silent 44.1 kHz PCM16 WAVs of at least 400 ms. Uses libebur128 loudness and true peak through the engine. Listen to equivalent sections.

## Real guitar

```sh
python3 jamlin.py guitar examples/chords.json runs/positions
python3 jamlin.py subset examples/clean.json cache/shiny
# Only if this optional CC0 sample transfer is wanted
python3 jamlin.py subset examples/clean.json cache/shiny --fetch
python3 jamlin.py guitar examples/clean.json runs/pickup --render
```

`subset` estimates missing payload against the brief's `budget` in bytes (default 25,000,000), then optionally fetches only selected pickup attacks and releases. Individual files are size, header and Git blob checked at a pinned revision. A failed fetch leaves verified files reusable. The cache is external. D. Smolken / Karoryfer [Shinyguitar](https://github.com/sfzinstruments/karoryfer.shinyguitar/tree/57243cca85277dbcc120ce17c6178032f93c80f3), CC0. The reduced mapping uses two dynamic layers, two takes, two releases per root and at most one semitone of shift. The string of origin is unknown.

For other local banks add `sfz` or `regions` to a chord brief. The native SFZ subset rejects unsupported opcodes. For advanced SFZ use an external compatible renderer such as sfizz. A single bank can produce A and a thinner B that preserves bass and pitch classes but can change the top note. The fingering solver assumes ascending tuning and non-crossing voicings. Positions are low-to-high frets. Null means muted. Repeated attacks alternate direction. `recorded_string` in a region is diagnostic metadata. Filename tags like `_s5_` are also recognized. Planned fingerings cannot change how a sample was recorded.

For source selection, replace the single bank field with `"banks":[{"name":"di","sfz":"local.sfz"},{"name":"archtop","shiny_cache":"cache/shiny"}]`. The default ranks ready banks by gaps in the written part. Use `"compare_banks":true` with two banks to hold every note and the amp chain fixed. `remember` on that report stores a bank preference for the chain. Pass `--memory FILE` to later guitar runs with those names. Reuse stable bank names only. A missing or unplayable original cannot displace a playable one by preference.

### Optional amp

No amp fields gives DI. `cab` alone selects native clean into a local PCM cabinet IR. `model` selects a local .nam file. For amp-only add a cabinet IR if needed. With a full rig use `amp_cab:true` and omit cab. Defaults are pre_db −12 and cab_db −16. Check input calibration and compare pick dynamics dry. No TONE3000 access is built in. Use an authorized local export and observe its individual terms.

Use a trusted NAM Core render executable set via AI_INSTRUMENT_NAM_RENDER, or the included optional Python worker with FFmpeg and this exact external [NeuralAudio LV2 v0.2.5 Linux x64 generic release](https://github.com/mikeoliphant/neural-amp-modeler-lv2/releases/tag/v0.2.5). Archive neural_amp_modeler_lv2_linux_x64.tgz SHA256 `942f1f0738193698a2e85c2242bf567726830bcf7834ed5513789c941a89ee0e`. Extract separately, set AI_BRAIN_NAM_LV2 to the absolute neural_amp_modeler.lv2 directory. Original Core variable takes precedence. If a ZIP extractor drops executable permissions, the adapter runs a temporary copy of the worker. The worker verifies the shared object, runs in a separate process and expects mono PCM16 at model rate. Only trusted LSTM and WaveNet models up to 16 MiB. Verify the worker in report.audio.nam. A2 support is unverified.

## Voice, signal checks and wider studio

```sh
python3 jamlin.py vocal examples/line.json --midi line.mid
python3 jamlin.py listen dry.wav --holds '[[1.15,1.79]]'
python3 jamlin.py ideas vocal mix
```

Monophonic syllables are [quarter beat, duration, MIDI pitch, UTF-8 lyric]. Supply a singer's comfortable `range`. Suggested key shifts preserve intervals and remain advisory. The type 0 MIDI carries notes, tempo and lyrics. Use it in a compatible singing workflow and verify phoneme timing there. This companion does not synthesize a neural singer. `dry_wav` and optional measured `holds` in a vocal brief check an existing rendition. Align vowels to the actual audio, excluding consonants, gaps and FX.

`listen` accepts PCM16 mono/stereo WAV at 8–192 kHz. Holds are start/end seconds, at least 80 ms. It flags potential level dips, noise in quiet gaps, periodicity loss, clipping and mono cancellation. These heuristics can catch intended tremolo, breath or percussion too. Add `--pitch` with praat-parselmouth for median pitch and voiced fraction, or `--rhythm` with Essentia for tempo and key estimates. Check half-time and relative-key ambiguity. Both libraries are optional and installed separately.

See [native contract](core/contract.json) for MIDI, automation, synths, sample sources, timbre, mixing and mastering. For alternate local source trees set AI_BRAIN_ENGINE to a trusted 0.10 directory. `BRAIN_NATIVE_TEST=1` enables a live audio round trip. Optional tests use AI_BRAIN_NAM_LV2 plus AI_BRAIN_NAM_TEST_MODEL and AI_BRAIN_SHINY_CACHE with E2/A2. Default tests work offline.

## Compatibility

The original score schemas, environment variables and brain.py entry point still work. Update saved engine paths to core/.

## Workspace and optional sounds

All commands below run from the repository root and return JSON. Use a fresh output path except when resuming. No subscription lookup or background service.

```sh
python3 jamlin.py doctor --probe
python3 jamlin.py benchmark runs/speed
python3 jamlin.py evaluate runs/speed
python3 jamlin.py resources "grand piano"
```

Doctor reports detected tools and limits. Null means unknown. The probe compiles tiny C99 and C++17 programs. Add `--network` only when allowed to send four HTTPS HEAD requests to GitHub, its raw file host, Hugging Face and PyPI. HTTP status alone cannot confirm a download. Benchmark builds if needed and measures a starter pair. Peak RSS describes the largest process. Allow extra headroom for simultaneous processes. Use actual elapsed time to size previews. Evaluate checks existing audio without rerendering. Listen for the intended effect with your collaborator.

### Example handoff for a guitar cabinet

Run only the applicable route. Inspect the license and file size first. The request command prepares a message locally and never contacts anyone.

```sh
python3 jamlin.py request jester-v30-sm57 "Tame the harsh amp highs" "Raw GitHub download failed" "Try the native cabinet filter"
python3 jamlin.py acquire jester-v30-sm57 cache/v30.wav --authorized
python3 jamlin.py import jester-v30-sm57 private/jester-v30-sm57.wav cache/v30.wav
```

Set the guitar brief's `cab` to the resulting local file. For example, tell the listener “This guitar would benefit from a real cabinet response. My workspace couldn't fetch it. If you want that sound, attach this 3,116-byte [cabinet file](https://raw.githubusercontent.com/dashersw/coyopedal/0bea4c72382dec14ff454a4e6a9b9aa79657b471/assets/cabinets/jester-v30-sm57.wav). Otherwise I'll shape the highs here.”

Use a quoted ID from `resources` with any of those three commands. Named assets verify SHA-256. Indexed samples check size and WAV/FLAC signature only. Their recorded SHA-256 describes what arrived. Check the source before use. The default limit is 25,000,000 bytes per operation. Set `--budget BYTES` explicitly for other limits. Check returned status before routing audio. No automatic fallback.

For a pickup bank, `subset examples/clean.json cache/shiny --links` lists missing files. Prefer the existing --fetch route if allowed. Otherwise gather only those files in one folder and use `subset examples/clean.json cache/shiny --from-dir private/pickups` with the same CLI. Git blob checks apply to both routes. For many files consider a suitable local SFZ or a different performance rather than burdening the listener. Voice planning, amp routing and third-party tools are described above.

### Short calls and portable sessions

```sh
python3 jamlin.py checkpoint examples/session.json runs/song
python3 jamlin.py checkpoint runs/song/session.json runs/song --limit 4 --seconds 120
python3 jamlin.py export runs/song private-session.zip --audio
```

Each part has an inline brief and an optional task of play or guitar. A call renders one new part by default. The time budget is checked between parts. An interrupted part restarts. Completed parts are verified and skipped. A changed brief requires a new session. Keep referenced assets unchanged. Parts are independent auditions, with no automatic joining or shared effect state. Render continuously when a transition needs it.

Extract the audio archive into an empty folder and rerun checkpoint with its session.json and that folder. Without --audio the ZIP holds editable plans, reports and scores. Use its session.json with a new output directory to rerender. Both exports omit plugins, samples and binaries. Restore referenced files separately. Inspect paths and session notes before sharing. Only open trusted archives.
