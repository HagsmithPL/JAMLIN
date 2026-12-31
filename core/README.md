# JAMLIN Core 0.10

Offline JSON-native instrument. 14 native synthesis engines, 30 creative modes, 59 legacy effects + 18 named studio processors, sample/voice engines, stereo graph. Source only; no GUI, models, audio banks, plugin host, account or Python package dependency. C99, Python 3.10+, POSIX shell, libm. Optional C++17 Signalsmith Stretch.

    python3 instrument.py build
    python3 instrument.py describe
    python3 instrument.py effects
    python3 instrument.py studio
    python3 instrument.py render studio-probe.json new-out --preview

Existing score/0.8 and prior scores retain compatible syntax. Legacy DSP IDs/normalized values remain unchanged. Mastering now uses native libebur128 and the new limiter; raw master results can therefore differ. `contract.json` is the compact command/unit reference, `capabilities.json` records mechanisms and caveats. `research10.json` records selected source references and integration choices. No workflow is mandatory.

## Optional play/edit

    python3 compose.py genres
    python3 compose.py score intent.json > take.json
    python3 compose.py reflect take.json 128
    python3 midi_io.py write take.json new.mid 128
    python3 midi_io.py score local.mid analog > imported.json
    python3 transcribe.py authorized.wav
    python3 instrument.py take authored.json > frozen.json
    python3 instrument.py soundcheck authored.json

Minimal generation intent: `{"seed":8,"genre":"eurodance","bpm":142,"sections":[{"bars":2,"energy":0.5},{"bars":4,"energy":1}]}`. Use original pattern/part/motif/chord/section definitions or write a score yourself; `compose.py` documents the keys. Reroll any part with part_seeds. No genre enforcement and no automatic repair. Notes/tempo MIDI interchange, not full MIDI controller replay. Optional Basic Pitch via `transcribe.py AUTHORIZED.wav basic-pitch` when separately installed. Native monophonic transcription is approximate.

Studio graph node example: `{"id":"duck","op":"studio","source":"bass","side":"kick","processor":"compress","params":{"threshold_db":-24,"ratio":6,"attack_ms":2,"release_ms":110},"automation":{"threshold_db":[[0,-24],[44100,-18]]}}`. Parameter registry returned by `instrument.py studio`: [default,min,max,automatable]; types/units in names. Exact static wet=0 bypass; native output duration unchanged other than stretch_hq; extend input with silence when a tail is wanted. Multiband phase response is not linear phase; partial wet uses phase-matched crossover sum. All dynamics/FX remain optional.

    python3 meter.py master.raw 2
    python3 meter.py compare a.raw b.raw
    python3 meter.py ab a.raw b.raw new-ab

A/B output is matched and peak-constrained at a common gain. True peak/loudness measured by libebur128; broad bands are approximate. These aren't musical quality judgments or laboratory certification.

Optional `stretch_hq` graph node: source, tempo .125..8, pitch -36..36 semitones, formant (preserve, default false), formant_semitones -24..24. First invocation compiles local portable Signalsmith code. `build-stretch.sh` is optional. For speech/formant preservation use formant=true; it may attenuate sparse synthetic tones.

Optional NAM mono graph node: source, model (authorized local .nam), optional model_rate/input_db/output_db/mix. Provide trusted local NAM Core render executable via AI_INSTRUMENT_NAM_RENDER; FFmpeg handles conversion. Models/cabs independently licensed, no implicit fetch. Real model inference and Basic Pitch require external resources not built/tested here.

Old native, graph, sample bank, humanize, voice, producer and source catalog tools remain. `external_sounds.py list` exposes pinned optional samples and IRs; `sample_sources.py search` finds isolated sources. No bundled samples. Validate rights and local paths first.

## Verify

    python3 instrument.py selftest
    python3 instrument.py baseline-test
    python3 coverage.py

Optional producer helpers can be removed. The included pass flags are historical. Run sh check.sh from the repository root for fresh results. All third-party code notices remain in donors/ and source-manifest.json.
