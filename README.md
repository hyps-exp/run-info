# run-info

This is a repository for generating the run information: a table that
tells, for each DAQ run, what the run was taken for (production, cosmic,
pedestal, ...) and under which conditions (filling mode, polarization,
laser, magnet).

The information is taken from the run summary. Only what is sure is
decided by the scripts; the rest is marked as `Unknown` and decided by a
person. The table is used to select the runs for the analysis and to
write the TOML files of `analysis-tools`.

## Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Inputs and outputs](#inputs-and-outputs)
- [Scripts](#scripts)
- [Which runs are in the run info](#which-runs-are-in-the-run-info)
- [Columns of runinfo.csv](#columns-of-runinfocsv)
- [Warnings](#warnings)

Other documents:

- [docs/guess.md](docs/guess.md): how the data type, laser and magnet of
  a run are guessed, and why a run is `Unknown`
- [docs/config.md](docs/config.md): how the four files in `config` are
  written

## Requirements

Python 3.11 or later. No package has to be installed.

Tested environments:

| OS | Python |
|---|---|
| macOS 27.2 | 3.15.3 |

## Installation

```
git clone https://github.com/hyps-exp/run-info.git
cd run-info
ln -s /path/to/runsummary.csv runsummary.csv
./check_inputs.py
```

The link has to be made by hand. `runsummary.csv`, the run summary, is
not kept in Git, because where it is depends on the computer. Put it in
the directory of the scripts (or the one given with `-d`) as a link to
the file, or as a copy of it.

`generate_runinfo.py` and `check_inputs.py` stop with one line if it is
not there, the file of the link is not found, or it is not a file.

## Inputs and outputs

`generate_runinfo.py` makes `runinfo.csv`, a table with one line for each
DAQ run taken with the recorder, from the run summary and four files
written by hand, which are in the directory `config`.

| file | written by | content |
|---|---|---|
| `runsummary.csv` | Run Summary | all runs; not kept in Git (see Installation); do not edit |
| `config/filling.toml` | hand | periods of the accelerator filling mode |
| `config/polarization.toml` | hand | periods of the laser polarization |
| `config/override.toml` | hand | corrections of runs |
| `config/changes.toml` | hand | record of hardware changes |
| `runinfo.csv` | `generate_runinfo.py` | the run info; do not edit |
| `unknown_runs.toml` | `generate_runinfo.py` | the runs whose data type is `Unknown`, with the reason; do not edit |

After the run summary is updated (a copy has to be copied again), run
`./generate_runinfo.py` and commit `runinfo.csv` and `unknown_runs.toml`.

How the four files in `config` are written is described in
[docs/config.md](docs/config.md).

## Scripts

| script | what it does |
|---|---|
| `generate_runinfo.py` | checks the inputs and writes `runinfo.csv` and `unknown_runs.toml` |
| `check_inputs.py` | checks the inputs and writes nothing |
| `list_runs.py` | prints runs chosen from `runinfo.csv` |
| `test_runinfo.py` | tests of the rules: `python3 -m unittest -v test_runinfo` |

What they share is in `module/runinfo.py`.

```
./check_inputs.py            # after editing a TOML file
./check_inputs.py -l         # the same, with all runs of each warning
                             # and the number of runs of each range of
                             # override.toml
./generate_runinfo.py        # then make runinfo.csv
./list_runs.py --type Pedestal --laser off
./list_runs.py --type Production --filling A --pol vertical --run 7000 7999
./list_runs.py --type junk --numbers
```

`check_inputs.py` and `generate_runinfo.py` print the number of runs of
each data type. An error (a wrong input file) is printed with the file and
the number of the entry, nothing is written, and the exit code is 1. A
warning tells runs to look at and does not stop anything. It is one short
line with the number of runs, the first and the last of them;
`./check_inputs.py -l` lists all of them.

`list_runs.py` does not tell capital and small letters of a value apart:
`--type junk` is `--type Junk`. It reads `runinfo.csv` as it is. Make it
again with `generate_runinfo.py` after changing an input file.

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
| `data_type` | `Production`, `Cosmic`, `Pedestal`, `Calibration`, `Brems`, `Test`, `Junk` or `Unknown`; see [docs/guess.md](docs/guess.md) |
| `filling` | filling mode; empty outside the periods of `filling.toml` |
| `polarization` | `vertical` or `horizontal`; empty outside the periods of `polarization.toml` |
| `laser`, `magnet` | `on` or `off` if the title tells it; empty if it does not |
| `data_type_source` | `auto` (guessed) or `override` |
| `note` | the reason of a guess (`0 events`, `title: junk`, why a run is `Unknown`), then the `note` of `override.toml` |

An empty `laser` or `magnet` means "not written in the title". It does not
mean on, and it does not mean off.

## Warnings

- the number of runs with data type `Unknown` (the runs are in
  `unknown_runs.toml`)
- production runs with magnet off
- production runs outside the periods of `filling.toml` or
  `polarization.toml`
- production runs whose title tells another mode ("A-mode") or another
  polarization than the two files
