# Files written by hand

- [filling.toml and polarization.toml](#fillingtoml-and-polarizationtoml)
- [override.toml](#overridetoml)
- [changes.toml](#changestoml)

The four files are in the directory `config` (`CONFIG_DIR` in
`module/runinfo.py`). A file that does not exist is read as a file without
entries. A file with one of the four names next to `runsummary.csv`, not
in `config`, is an error: it would not be read.

Their format is defined in one place, `FORMATS` in `module/runinfo.py`,
and checked by `read_entries`. A key that is not listed below is an error.

## filling.toml and polarization.toml

One line is one period.

```toml
filling = [
  { run = "7677-7934", mode = "H" },
  { run = "7937-8061", mode = "A" },
  { run = "8062-8119", mode = "F" },
]
```

```toml
polarization = [
  { run = "4027-4132", polarization = "horizontal" },
  { run = "4133-4500", polarization = "vertical" },
]
```

- `run` is always a text in quotes.
- `run = "A-B"`: the value is used for all runs from A to B, both
  included. A and B must be in the run summary; they can be runs taken
  without the recorder.
- The last run is always written: `"A-"`, a period without last run, is
  an error. After new runs are taken, write the new last run by hand;
  `./check_inputs.py` warns about production runs outside the periods.
- `run = "A"` is a period of one run.
- `mode` is one of `A`, `B`, `C`, `D`, `F`, `H`. A new mode has to be
  added to `FILLING_MODES` in `module/runinfo.py`.
- `polarization` is `vertical` or `horizontal`.
- Two periods must not overlap. A gap between periods is allowed: the runs
  in it have an empty value.

## override.toml

One line corrects one run or one range of runs. A correction wins over the
guesses and over the periods.

```toml
override = [
  { run = "7123",      data_type = "Junk", note = "magnet trip" },
  { run = "7775",      data_type = "Production", note = "title says junk, data are good" },
  { run = "7400-7405", data_type = "Calibration", note = "title was not changed" },
  { run = "7500",      laser = "off", magnet = "on", note = "not written in the title" },
  { run = "7502",      filling = "A" },
  { run = "1457",      include = true, data_type = "Production", note = "the recorder log has no end of the run" },
]
```

| key | needed | meaning |
|---|---|---|
| `run` | always | the run, or the range of runs (see below) |
| `data_type` | no | data type of the runs |
| `filling` | no | filling mode of the runs |
| `polarization` | no | polarization of the runs |
| `laser`, `magnet` | no | `"on"` or `"off"` |
| `include` | no | `false`: leave the run out; `true`: put in a run taken without the recorder |
| `note` | with `data_type`, `laser` or `magnet` | why; written to the `note` column |

How `run` is written:

- `run` is always a text in quotes. `run = 7123`, a number without
  quotes, is an error.
- `run = "7123"`: one run.
- `run = "7400-7405"`: all runs with a number from 7400 to
  7405, both included. Whether the runs between them were taken with the
  recorder does not matter: a run taken without the recorder is in the
  range, but it is not in the run info, so nothing happens to it. Spaces
  can be put around the `-`.
- A list of runs (`["7123", "7130"]`) cannot be written. Write one line for
  each run.
- A range has two different runs, the smaller first: `"7123-7123"` and
  `"7405-7400"` are errors. So is `"7400-"`, a range without last run.
- The run, or the first and the last run of a range, must be a run taken
  with the recorder. This finds a number typed wrong. Only a line with
  `include = true` names a run taken without the recorder.

`./check_inputs.py -l` tells for each range how many runs of the run info
it holds. Look at it after writing a range: a run of another kind between
the first and the last run is corrected too.

- A line must set at least one key other than `run` and `note`.
- A line that sets `data_type`, `laser` or `magnet` must have a `note`
  that tells why.
- `include` can be set for one run only, not for a range.
- Two lines can name the same run if they do not set the same key to
  different values. Their notes can differ.
- The `note` column of a run is the reason of the guess followed by the
  notes written here, in the order of the lines, with "; " between them.
  If `data_type` is set for the run, the reason of the guess is dropped.

## changes.toml

One line is one hardware change. The scripts only check this file; the
changes are not written to `runinfo.csv`.

```toml
change = [
  { run = "7395", detector = "SDC", what = "HV 1800 -> 1750 V" },
]
```

- `run`: the first run taken after the change, one run in quotes. It can
  be a run taken without the recorder.
- `detector`: a name in capital letters. Use the file names of
  `analysis-tools/calib-run-map` (`TOF`, `SDC`, ...) for the detectors.
- `what`: what was changed.
