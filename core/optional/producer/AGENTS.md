# Optional production tools

Use any command independently. All examples run from the instrument root with `P=optional/producer/producer.py`. Results are JSON on stdout. No scores are edited in place.

    python3 "$P" get groove touch
    python3 "$P" bank demo09-map.json --assets ../samples > bank.json
    python3 "$P" choose bank.json guitar 64
    python3 "$P" audit out/score.json 105 24
    python3 "$P" trial out/take.json 105 chop space 3 2 > trial.json
    python3 "$P" compare out/report.json other/report.json

Bank also accepts a JSON array of objects like `{"kind":"bass","file":"E.wav","root":28}`. Use isolated PCM WAV files. Root checks test octave hypotheses, not fine tuning. A noisy or short note may be inconclusive. A trial can mute attacks over a bar range or flatten pitch bends. Audit uses attacks and written pitch sets at constant tempo. For clean bar counts use the authored score, since a small push can put a performed onset in the previous bar. Audition trims are advisory. Compare equivalent passages. Keep a useful discovery with the song if desired.
