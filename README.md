# run-info

This is a repository for generating the run information: a table that
tells, for each DAQ run, what the run was taken for (production, cosmic,
pedestal, ...) and under which conditions (filling mode, polarization,
laser, magnet).

The information is taken from the DAQ run summary. Only what is sure is
decided by the scripts; the rest is marked `Unknown` and decided by a
person. The table is used to select the runs for the analysis and to
write the TOML files of `analysis-tools`.

## Contents

- [Inputs and outputs](#inputs-and-outputs)
- [Scripts](#scripts)
- [Which runs are in the run info](#which-runs-are-in-the-run-info)
- [Columns of runinfo.csv](#columns-of-runinfocsv)
- [How the data type is guessed](#how-the-data-type-is-guessed)
- [Runs with data type Unknown](#runs-with-data-type-unknown)
- [How laser and magnet are guessed](#how-laser-and-magnet-are-guessed)
- [Files written by hand](#files-written-by-hand)
- [Warnings](#warnings)

## Inputs and outputs

`generate_runinfo.py` makes `runinfo.csv`, a table with one line for each
DAQ run taken with the recorder, from the DAQ run summary and four files
written by hand, which are in the directory `config`.

| file | written by | content |
|---|---|---|
| `runsummary.csv` | DAQ database | run summary of all runs; not kept in Git (see below); do not edit |
| `config/filling.toml` | hand | periods of the accelerator filling mode |
| `config/polarization.toml` | hand | periods of the laser polarization |
| `config/override.toml` | hand | corrections of runs |
| `config/changes.toml` | hand | record of hardware changes |
| `runinfo.csv` | `generate_runinfo.py` | the run info; do not edit |
| `unknown_runs.toml` | `generate_runinfo.py` | the runs whose data type is `Unknown`, with the reason; do not edit |

`runsummary.csv` is not kept in Git, because where it is depends on the
computer. Put it in the directory of the scripts (or the one given with
`-d`) as a link to the file, or as a copy of it:

```
ln -s /path/to/runsummary.csv runsummary.csv
```

`generate_runinfo.py` and `check_inputs.py` stop with one line if it is
not there, the file of the link is not found, or it is not a file. After
the run summary is updated (a copy has to be copied again), run
`./generate_runinfo.py` and commit `runinfo.csv` and `unknown_runs.toml`.

## Scripts

| script | what it does |
|---|---|
| `generate_runinfo.py` | checks the inputs and writes `runinfo.csv` and `unknown_runs.toml` |
| `check_inputs.py` | checks the inputs and writes nothing |
| `list_runs.py` | prints runs chosen from `runinfo.csv` |
| `test_runinfo.py` | tests of the rules: `python3 -m unittest -v test_runinfo` |

What they share is in `module/runinfo.py`. Python 3.11 or later is needed.
No package has to be installed.

```
./check_inputs.py            # after editing a TOML file
./check_inputs.py -l         # the same, with all runs of each warning
                             # and the number of runs of each range of
                             # override.toml
./generate_runinfo.py        # then make runinfo.csv
./list_runs.py -t Pedestal --laser off
./list_runs.py -t Production -f A -p vertical -r 7000 7999
./list_runs.py -t Junk --numbers
```

`check_inputs.py` and `generate_runinfo.py` print the number of runs of
each data type. An error (a wrong input file) is printed with the file and
the number of the entry, nothing is written, and the exit code is 1. A
warning tells runs to look at and does not stop anything. It is one short
line with the number of runs, the first and the last of them;
`./check_inputs.py -l` lists all of them.

`list_runs.py` reads `runinfo.csv` as it is. Make it again with
`generate_runinfo.py` after changing an input file.

To try with a part of the runs, give the first and the last run with `-r`.
The input files are still checked for all runs; only what is printed and
written is limited. `generate_runinfo.py` then writes
`runinfo_<first>-<last>.csv` and `unknown_runs_<first>-<last>.toml`, so
`runinfo.csv` and `unknown_runs.toml` are not replaced.

## Which runs are in the run info

A run is in `runinfo.csv` if its `Events` in the run summary is not empty,
which means the recorder was on. The run summary takes `Events` from the
log of the recorder. `include` in `override.toml` changes this for a run.

Junk runs stay in the table with `data_type = Junk`.

## Columns of runinfo.csv

| column | content |
|---|---|
| `run` | run number |
| `start`, `stop` | time, such as `2026-12-09T05:39:38` (`stop` can be empty) |
| `duration_s` | length of the run in seconds (empty if no `stop`) |
| `events` | number of events (empty for a run taken without the recorder) |
| `data_size` | `Data Size (bytes)` of the run summary (empty when `events` is empty) |
| `trigger_param` | trigger parameter file, as in the run summary |
| `title` | `Comment` of the run summary |
| `data_type` | `Production`, `Cosmic`, `Pedestal`, `Calibration`, `Brems`, `Test`, `Junk` or `Unknown` |
| `filling` | filling mode; empty outside the periods of `filling.toml` |
| `polarization` | `vertical` or `horizontal`; empty outside the periods of `polarization.toml` |
| `laser`, `magnet` | `on` or `off` if the title tells it; empty if it does not |
| `data_type_source` | `auto` (guessed) or `override` |
| `note` | the reason of a guess (`0 events`, `title: junk`, why a run is `Unknown`), then the `note` of `override.toml` |

An empty `laser` or `magnet` means "not written in the title". It does not
mean on, and it does not mean off.

## How the data type is guessed

The rules are in `guess_data_type` in `module/runinfo.py`. Only rules that
are sure are used. A run that no rule decides is `Unknown`: the rules do
not try to be right for every title. The tests in `test_runinfo.py` hold
titles of real runs with the right answer.

Small and capital letters are the same everywhere. A word with a spelling
mistake ("Pedetal", "Lamdba") is not found.

### Junk

These are looked at in this order, before the rest of the title is read.

1. A run with 0 events is `Junk` (note `0 events`).
2. A run without stop time, without trigger parameter or without title
   is `Unknown` (see Unknown).
3. A run with "junk" as the last word of its title ("-> JUNK",
   "--> Junk", "]Junk") is `Junk` if it is short (note `title: junk`).

A run with "junk" as the last word of its title is `Unknown` if it has
500000 events or more, or is 5 minutes or longer: it may hold good data.
The two numbers are `LONG_JUNK_EVENTS` and `LONG_JUNK_SECONDS` in
`module/runinfo.py`.

### The other data types

A run not decided above gets its data type from the body of its title. The
body must have what the table asks for, and no word of another data type.

| data type | the body has | and |
|---|---|---|
| `Production` | "Lambda production", the two words one after the other | the trigger parameter is a production file; the title does not say the magnet is off |
| `Pedestal` | "Pedestal run", the two words one after the other | the trigger parameter is a clock file |
| `Cosmic` | "cosmic" | the trigger parameter is a BGO file or a CFT file |
| `Brems` | "brems" | |
| `Calibration` | a word with "calib" | |
| `Test` | a word that starts with "check", "study", "test" or "scan" | |

### Unknown

A run that is not decided above is `Unknown`. The `note` column and
`unknown_runs.toml` tell which of these was found:

- no stop time: the DAQ did not stop the run in the usual way, whatever
  the title says
- no trigger parameter (mostly old runs, up to run 254): the title cannot
  be checked against the trigger, whatever it says
- no title (a title of spaces only is no title)
- "junk" as the last word of the title of a long run (see Junk)
- "junk" in the title, but not as the last word ("-> JUNK?")
- "->" in the title ("-> DAQ check", "->laser tuning"); what is added
  after "->" may change what the run is
- the name of the production trigger in the body ("Production trigger",
  "production only trigger", "Production trig")
- no word of the table in the body
- words of two or more data types in the body ("Production_CFT check")
- "production" or "pedestal" in the body, but not "Lambda production" or
  "Pedestal run" ("CH2 production run", "Pedestal(?) run")
- the word and the trigger parameter, or the magnet, tell different things
  (the column "and" of the table)

### Words used above

- The body is the title up to the start of the trigger description,
  without the words "expander scan". "expander scan" tells a condition of
  a production run and not what the run is for.
- The trigger description starts at "[Trig", "(trig", "Trig:", "Trig.",
  "trig =" or the same with "Trigger"; before ":", "=" and "." the
  misspellings "Tring", "Tirg" and "Tig" are read too. "Trigger check" and
  "max trig rate" are not a trigger description.
- A clock file has a name that starts with "CLK" or "Clock"
  (`param/CLK_1kHz.txt`).
- A production file has "production" in its name
  (`param/LambdaProduction_wCLK.txt`, `param/LambdaProduction_CFT.txt`).
- A BGO file or a CFT file has a name that starts with "BGO" or "CFT"
  (`param/BGOOR.txt`, `param/CFTphi1xphi2.txt`).
- If data are taken with a trigger file of another name, add the name to
  `trigger_class` in `module/runinfo.py`.

## Runs with data type Unknown

`generate_runinfo.py` prints one warning with the number of such runs and
writes them to `unknown_runs.toml`:

```toml
[[unknown]]
run = "2185"
reason = "title says production, trigger is not production"
title = "(Under laser tuning) Lambda production, Pol=Vertical, C-mode"
trigger_param = "param/TOFOR.txt"
events = 1653
```

`events` is left out for a run taken without the recorder. A note written
for the run in `override.toml` follows the reason, after "; ".

Look at each run, write its data type to `config/override.toml`, and run
`generate_runinfo.py` again. The file is written again each time; a run
with an override is no longer in it. Do not edit the file.

The reasons are:

| reason | see above |
|---|---|
| `run has no stop time` | Unknown |
| `run has no trigger parameter` | Unknown |
| `run has no title` | Unknown |
| `title says junk, but the run is long` | Junk |
| `title has "junk", but not as the last word` | Unknown |
| `title has "->"` | Unknown |
| `title names the production trigger, which does not tell the data type` | Unknown |
| `title has no word that tells the data type` | Unknown |
| `title has words of more than one data type: ...` | Unknown |
| `title says production, but not "Lambda production"` | the table |
| `title says pedestal, but not "Pedestal run"` | the table |
| `title says ..., trigger is ...` | the column "and" of the table |
| `title says production with magnet off` | the column "and" of the table |

## How laser and magnet are guessed

| column | `off` when the title has | `on` when the title has |
|---|---|---|
| `laser` | "w/o laser", "without laser", "laser off", "no laser" | "w/ laser", "with laser", "laser on" |
| `magnet` | "w/o magnet", "w/o B field", "without magnetic field", "magnet off", "mag off" | "w/ magnet", "w/ B field", "w magnet", "magnet on" |

If the title has both or none, the column is empty. Some titles tell it in
words that are not in this table ("w/ Magnet and Laser"); their column
stays empty. "MBS" is not the magnet.

## Files written by hand

The four files are in the directory `config` (`CONFIG_DIR` in
`module/runinfo.py`). A file that does not exist is read as a file without
entries. A file with one of the four names next to `runsummary.csv`, not
in `config`, is an error: it would not be read.

Their format is defined in one place, `FORMATS` in `module/runinfo.py`,
and checked by `read_entries`. A key that is not listed below is an error.

### filling.toml and polarization.toml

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

### override.toml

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

### changes.toml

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

## Warnings

- the number of runs with data type `Unknown` (the runs are in
  `unknown_runs.toml`)
- production runs with magnet off
- production runs outside the periods of `filling.toml` or
  `polarization.toml`
- production runs whose title tells another mode ("A-mode") or another
  polarization than the two files
