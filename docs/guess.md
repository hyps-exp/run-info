# How the run info is guessed

The rules of `generate_runinfo.py` for the data type, the laser and the
magnet of a run. The columns of `runinfo.csv` are described in
[README.md](../README.md), the files written by hand in
[config.md](config.md).

- [How the data type is guessed](#how-the-data-type-is-guessed)
- [Runs with data type Unknown](#runs-with-data-type-unknown)
- [How laser and magnet are guessed](#how-laser-and-magnet-are-guessed)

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

Look at each run, write its data type to `config/override.toml` (see
[config.md](config.md)), and run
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
