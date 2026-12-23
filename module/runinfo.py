"""Read the inputs of the run info and work out the run info.

Used by generate_runinfo.py and check_inputs.py. The files are described
in README.md, the rules in docs/guess.md, the files written by hand in
docs/config.md.

The parts, in the order they are used:
    1. read the run summary
    2. guess the data type, laser and magnet of each run from its title
    3. read the files written by hand: first their format (FORMATS), then
       what needs the run summary (runs exist, periods do not overlap)
    4. apply the periods and the corrections
    5. warn, print, write
"""

import csv
import os
import re
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

DATA_TYPES = ('Production', 'Cosmic', 'Pedestal', 'Calibration', 'Brems',
              'Test', 'Junk', 'Unknown')
FILLING_MODES = ('A', 'B', 'C', 'D', 'F', 'H')
POLARIZATIONS = ('vertical', 'horizontal')
ON_OFF = ('on', 'off')
# keys of override.toml that need a note
NOTE_NEEDED = frozenset(('data_type', 'laser', 'magnet'))
# the directory of the files written by hand (FORMATS)
CONFIG_DIR = 'config'
# A run with "junk" in its title that is this long may hold good data; a
# person has to decide. The trigger rate is 2.5 kHz at most and can be as
# low as 800 Hz, so both the events and the time are looked at.
LONG_JUNK_EVENTS = 500_000
LONG_JUNK_SECONDS = 300
SUMMARY_COLUMNS = ('Run Number', 'Start Time', 'Stop Time', 'Comment',
                   'Events', 'Data Size (bytes)', 'Trigger Param')
OUTPUT_COLUMNS = ('run', 'start', 'stop', 'duration_s', 'events',
                  'data_size', 'trigger_param', 'title', 'data_type',
                  'filling', 'polarization', 'laser', 'magnet',
                  'data_type_source', 'note')


class InputError(Exception):
    """An input file is wrong. The message tells where."""


@dataclass
class Run:
    number: int
    start: str
    stop: str
    events: Optional[int]       # None: taken without the recorder
    trigger_param: str
    title: str
    data_size: Optional[int] = None     # bytes; None as for events
    data_type: str = 'Unknown'
    data_type_source: str = 'auto'
    filling: str = ''
    polarization: str = ''
    laser: str = ''
    magnet: str = ''
    included: bool = False
    note: str = ''

    @property
    def duration(self) -> Optional[int]:
        """Length of the run in seconds (None if there is no stop time)."""
        if not self.stop:
            return None
        delta = (datetime.fromisoformat(self.stop)
                 - datetime.fromisoformat(self.start))
        return int(delta.total_seconds())


# =============================================================================
# 1. Run summary
# =============================================================================
def to_iso_time(text: str, run: int) -> str:
    """Change '2025-01/20-12:38:53' to '2025-01-20T12:38:53'."""
    text = text.strip()
    if not text:
        return ''
    try:
        return datetime.strptime(text, '%Y-%m/%d-%H:%M:%S').isoformat()
    except ValueError:
        raise InputError(f'runsummary.csv: run {run}: bad time "{text}"')


# _____________________________________________________________________________
def check_run_summary(path: Path) -> None:
    """Tell what is wrong if the run summary cannot be read.

    The run summary is not kept in Git. It is put in the directory given
    with -d (default: the directory of the scripts) as a file or as a
    symbolic link.
    """
    if path.is_file():
        return
    if path.is_symlink() and not path.exists():
        raise InputError(f'{path.name}: the file of this link is not found: '
                         f'{os.path.realpath(path)}')
    if path.exists():
        raise InputError(f'{path.name}: not a file')
    raise InputError(f'{path.name}: not found in {path.parent.resolve()}; '
                     'copy the run summary there or make a link to it '
                     '(see README.md)')


# _____________________________________________________________________________
def read_run_summary(path: Path) -> dict[int, Run]:
    check_run_summary(path)
    runs: dict[int, Run] = {}
    rows = []
    try:
        # utf-8-sig: the file may start with a byte order mark
        with open(path, newline='', encoding='utf-8-sig') as f:
            # strict: a quote that is not closed is an error
            reader = csv.DictReader(f, strict=True)
            missing = set(SUMMARY_COLUMNS) - set(reader.fieldnames or [])
            if missing:
                raise InputError(f'{path.name}: no column {sorted(missing)}')
            for row in reader:
                # a line that was cut off has too few fields
                if None in row.values() or None in row:
                    raise InputError(f'{path.name}: line {reader.line_num}: '
                                     'wrong number of fields')
                rows.append(row)
    except UnicodeDecodeError:
        raise InputError(f'{path.name}: not written in UTF-8')
    except csv.Error as e:
        raise InputError(f'{path.name}: line {reader.line_num}: {e}')
    for row in rows:
        try:
            number = int(row['Run Number'])
            events_text = row['Events'].strip()
            events = int(events_text) if events_text else None
            size_text = row['Data Size (bytes)'].strip()
            data_size = int(size_text) if size_text else None
        except ValueError as e:
            raise InputError(f'{path.name}: line {len(runs) + 2}: {e}')
        if (events is None) != (data_size is None):
            raise InputError(f'{path.name}: run {number}: only one of Events '
                             'and Data Size (bytes) is given')
        if number in runs:
            raise InputError(f'{path.name}: run {number} appears twice')
        start = to_iso_time(row['Start Time'], number)
        if not start:
            raise InputError(f'{path.name}: run {number}: no start time')
        runs[number] = Run(
            number=number,
            start=start,
            stop=to_iso_time(row['Stop Time'], number),
            events=events,
            trigger_param=row['Trigger Param'].strip(),
            title=' '.join(row['Comment'].split()),
            data_size=data_size,
            included=events is not None)
    if not runs:
        raise InputError(f'{path.name}: no run')
    return runs


# =============================================================================
# 2. Guess from the title
#
# Only rules that are sure are used. A run that no rule decides is
# Unknown, with the reason in its note; a person looks at it and sets the
# data type in override.toml.
#
# A title is read as
#     BODY [Trig: trigger description] ...
# The body tells what the run is for. What follows the start of the
# trigger description is not used to find the data type.
# =============================================================================
# "junk" as the last word: "-> JUNK", "->junk", "--> Junk", "]Junk"
RE_JUNK_END = re.compile(r'(?:^|[\s>\])-])junk\s*$', re.I)
# the start of the trigger description: "[Trig: ...]", "(trig = ...)",
# "Trig: ...", "trigger = ..."; not "Trigger check" or "max trig rate".
# Before ":", "=" and "." the misspellings found in the run summary are
# read too ("[Tring : ...]", "[Tirg: ...]", "Tig: ...").
RE_TRIGGER_PART = re.compile(
    r'[\[(]\s*trig|\bt(?:ri|ir|rin|i)g(?:ger)?\s*[:=.]', re.I)
# the name of a trigger and not what the run is for: "Production trigger",
# "production only trigger", "Production trig"
RE_TRIGGER_NAME = re.compile(r'production(?:[\s_]+only)?\s+trig', re.I)
# words that tell a condition of the run and not what the run is for
RE_CONDITION = re.compile(r'expander\s+scan', re.I)
# The words that tell the data type. The body must have the words of one
# data type only.
KEYWORDS = (
    ('Production', re.compile(r'production', re.I)),
    ('Pedestal', re.compile(r'pedestal', re.I)),
    ('Cosmic', re.compile(r'cosmic', re.I)),
    ('Brems', re.compile(r'brems', re.I)),
    ('Calibration', re.compile(r'calib', re.I)),
    # a word that starts with one of these; not "latest" or "contest"
    ('Test', re.compile(r'(?<![a-z])(?:check|study|test|scan)', re.I)),
)
# For these data types the word alone is not enough: the body must have
# these two words, one after the other.
PHRASES = {
    'Production': ('Lambda production',
                   re.compile(r'\blambda\s+production\b', re.I)),
    'Pedestal': ('Pedestal run', re.compile(r'\bpedestal\s+run\b', re.I)),
}

RE_TITLE_MODE = re.compile(r'\b([A-Za-z])[- ]mode\b', re.I)
_MAGNET = r'(?:mag|b[ -]?field)'
RE_ON_OFF = {
    'laser': {
        'off': re.compile(r'w/o\s*laser|without\s+laser|laser\s+off\b'
                          r'|\bno\s+laser', re.I),
        'on': re.compile(r'w/\s*laser|with\s+laser|laser\s+on\b', re.I),
    },
    'magnet': {
        'off': re.compile(rf'w/o\s*{_MAGNET}|without\s+{_MAGNET}'
                          r'|(?:magnet|magnetic\s+field|mag|b[ -]?field)'
                          r'\s+off\b', re.I),
        'on': re.compile(rf'w/\s*{_MAGNET}|\bw\s+mag|with\s+{_MAGNET}'
                         r'|(?:magnet|mag)\s+on\b', re.I),
    },
}


def title_body(title: str) -> str:
    """The part of the title that tells what the run is for."""
    body = RE_TRIGGER_PART.split(title)[0]
    return RE_CONDITION.sub(' ', body)


# _____________________________________________________________________________
def data_types_in(body: str) -> list[str]:
    """The data types whose words are in the body."""
    return [data_type for data_type, regex in KEYWORDS if regex.search(body)]


# _____________________________________________________________________________
def guess_on_off(what: str, title: str) -> str:
    """'on' or 'off' if the title tells it clearly, else ''."""
    on = bool(RE_ON_OFF[what]['on'].search(title))
    off = bool(RE_ON_OFF[what]['off'].search(title))
    if on == off:
        return ''
    return 'on' if on else 'off'


# _____________________________________________________________________________
def title_polarization(title: str) -> str:
    """The polarization written in the title ('' if none or both)."""
    found = [p for p in POLARIZATIONS if p in title.lower()]
    return found[0] if len(found) == 1 else ''


# _____________________________________________________________________________
def trigger_class(trigger_param: str) -> str:
    """'clock', 'production', 'cosmic' or 'other'.

    param/CLK_1kHz.txt and param/2025July/Clock.txt are clock triggers,
    param/LambdaProduction_wCLK.txt and param/LambdaProduction_CFT.txt
    are production triggers, param/BGOOR.txt and param/CFTphi1xphi2.txt
    are cosmic triggers.
    """
    name = trigger_param.split('/')[-1].lower()
    if name.startswith(('clk', 'clock')):
        return 'clock'
    if 'production' in name:
        return 'production'
    if name.startswith(('bgo', 'cft')):
        return 'cosmic'
    return 'other'


# _____________________________________________________________________________
def contradiction(data_type: str, run: Run) -> str:
    """Tell why the title cannot be believed ('' if nothing is against it).

    The title is typed by a person. The trigger parameter is recorded by
    the DAQ. When the two tell different things, a person has to decide.
    """
    trigger = trigger_class(run.trigger_param)
    if data_type == 'Pedestal' and trigger != 'clock':
        return 'title says pedestal, trigger is not clock'
    if data_type == 'Production' and trigger != 'production':
        return 'title says production, trigger is not production'
    if data_type == 'Cosmic' and trigger != 'cosmic':
        return 'title says cosmic, trigger is not BGO or CFT'
    if data_type == 'Production' and run.magnet == 'off':
        return 'title says production with magnet off'
    return ''


# _____________________________________________________________________________
def guess_from_title(run: Run) -> None:
    """Set the data type, laser and magnet of a run from its title."""
    run.laser = guess_on_off('laser', run.title)
    run.magnet = guess_on_off('magnet', run.title)
    run.data_type_source = 'auto'
    run.data_type, run.note = guess_data_type(run)


# _____________________________________________________________________________
def guess_data_type(run: Run) -> tuple[str, str]:
    """The data type of a run and the reason (laser and magnet are set).

    The reason tells why a run is Junk or Unknown; it is '' otherwise.
    """
    if run.events == 0:
        return 'Junk', '0 events'
    if not run.stop:
        # the DAQ did not stop the run in the usual way
        return 'Unknown', 'run has no stop time'
    if not run.trigger_param:
        # the title cannot be checked against the trigger
        return 'Unknown', 'run has no trigger parameter'
    if not run.title:
        return 'Unknown', 'run has no title'
    if RE_JUNK_END.search(run.title):
        if run.events is not None and run.events >= LONG_JUNK_EVENTS \
                or run.duration >= LONG_JUNK_SECONDS:
            return 'Unknown', 'title says junk, but the run is long'
        return 'Junk', 'title: junk'
    if 'junk' in run.title.lower():
        # "JUNK?", "junk removed": a person has to decide
        return 'Unknown', 'title has "junk", but not as the last word'
    if '->' in run.title:
        # "-> DAQ check", "-> under laser tuning": something was added to
        # the title, which may change what the run is
        return 'Unknown', 'title has "->"'
    body = title_body(run.title)
    if RE_TRIGGER_NAME.search(body):
        return 'Unknown', ('title names the production trigger, which does '
                           'not tell the data type')
    found = data_types_in(body)
    if not found:
        return 'Unknown', 'title has no word that tells the data type'
    if len(found) > 1:
        return 'Unknown', ('title has words of more than one data type: '
                           + ', '.join(found))
    if found[0] in PHRASES:
        phrase, regex = PHRASES[found[0]]
        if not regex.search(body):
            return 'Unknown', (f'title says {found[0].lower()}, but not '
                               f'"{phrase}"')
    problem = contradiction(found[0], run)
    if problem:
        return 'Unknown', problem
    return found[0], ''


# =============================================================================
# 3. Files written by hand: format
#
# FORMATS is the definition of the four files. read_entries()
# checks a file against it. docs/config.md describes the same in words.
# =============================================================================
# A `run` value is always a text: ASCII digits and spaces only; 9 digits
# are more than any run number.
RE_RUN_RANGE = re.compile(r' *([0-9]{1,9}) *(?:- *([0-9]{1,9}) *)?')


def run_range(value: Any) -> Optional[tuple[int, int]]:
    """The first and the last run of a `run` value; None if it is wrong.

    A `run` value is a text: one run ("7123") or a range ("7410-7415":
    all run numbers from 7410 to 7415). A number without quotes, a list
    of runs and a range without last run ("7410-") cannot be written: the
    last run is always named, so that a range does not grow when new runs
    are taken. "7123-7123" is read here; problem_run_value() refuses it.
    """
    if not isinstance(value, str):
        return None
    match = RE_RUN_RANGE.fullmatch(value)
    if not match:
        return None
    first = int(match.group(1))
    last = int(match.group(2)) if match.group(2) else first
    if first < 1 or last < 1:
        return None
    return first, last


def problem_run_value(value: Any, forms: str) -> str:
    """What is wrong with a `run` value ('' if it is right).

    `forms` names the forms that the file allows, for the message.
    """
    if isinstance(value, int) and not isinstance(value, bool) \
            and run_range(str(value)):
        return f'must be written in quotes: "{value}"'
    if isinstance(value, list):
        return f'must be {forms}; a list of runs cannot be written'
    found = run_range(value)
    if found is None:
        if isinstance(value, str) and \
                re.fullmatch(r' *[0-9]{1,9} *- *', value):
            return f'must be {forms}; the last run has to be written'
        return f'must be {forms}'
    first, last = found
    if '-' not in value:
        return ''
    if first > last:
        return f'first run {first} is after last run {last}'
    if first == last:
        return f'is one run; write it as "{first}"'
    return ''


def problem_run(value: Any) -> str:
    """One run: "A"."""
    forms = 'one run, such as "7123"'
    if isinstance(value, str) and '-' in value:
        return f'must be {forms}'
    return problem_run_value(value, forms)


def problem_run_or_range(value: Any) -> str:
    """One run ("A") or "A-B"."""
    return problem_run_value(value, 'a run ("A") or "A-B"')


def problem_true_false(value: Any) -> str:
    return '' if isinstance(value, bool) else 'must be true or false'


def problem_text(value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return ''
    return 'must be a text that is not empty'


def problem_detector(value: Any) -> str:
    if isinstance(value, str) and re.fullmatch(r'[A-Z][A-Z0-9_]*', value):
        return ''
    return 'must be a name in capital letters such as "TOF"'


def one_of(values: tuple[str, ...]) -> Callable[[Any], str]:
    def problem(value: Any) -> str:
        if isinstance(value, str) and value in values:
            return ''
        return 'must be one of ' + ', '.join(f'"{v}"' for v in values)
    return problem


@dataclass(frozen=True)
class Key:
    needed: bool
    problem: Callable[[Any], str]   # '' if the value is right


@dataclass(frozen=True)
class Format:
    table: str                      # name of the list of entries
    keys: dict[str, Key]


FORMATS = {
    'filling.toml': Format('filling', {
        'run': Key(True, problem_run_or_range),
        'mode': Key(True, one_of(FILLING_MODES)),
    }),
    'polarization.toml': Format('polarization', {
        'run': Key(True, problem_run_or_range),
        'polarization': Key(True, one_of(POLARIZATIONS)),
    }),
    'override.toml': Format('override', {
        'run': Key(True, problem_run_or_range),
        'data_type': Key(False, one_of(DATA_TYPES)),
        'filling': Key(False, one_of(FILLING_MODES)),
        'polarization': Key(False, one_of(POLARIZATIONS)),
        'laser': Key(False, one_of(ON_OFF)),
        'magnet': Key(False, one_of(ON_OFF)),
        'include': Key(False, problem_true_false),
        'note': Key(False, problem_text),
    }),
    'changes.toml': Format('change', {
        'run': Key(True, problem_run),
        'detector': Key(True, problem_detector),
        'what': Key(True, problem_text),
    }),
}


# _____________________________________________________________________________
def read_entries(directory: Path, name: str) -> list[dict[str, Any]]:
    """Read a file written by hand and check its format ([] if no file).

    Only what the file tells by itself is checked here: the table, the
    keys and their values.
    """
    path = directory / CONFIG_DIR / name
    form = FORMATS[name]
    if (directory / name).exists():
        # a file left in the old place would not be read, without a word
        raise InputError(f'{name}: found in {directory}; the file that is '
                         f'read is {CONFIG_DIR}/{name}')
    if not path.exists():
        return []
    try:
        with open(path, 'rb') as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise InputError(f'{name}: {e}')
    except UnicodeDecodeError:
        raise InputError(f'{name}: not written in UTF-8')
    unknown = set(data) - {form.table}
    if unknown:
        raise InputError(f'{name}: unknown table {sorted(unknown)} '
                         f'(only "{form.table}" is read)')
    entries = data.get(form.table, [])
    if not isinstance(entries, list) or \
            not all(isinstance(e, dict) for e in entries):
        raise InputError(f'{name}: "{form.table}" must be a list of '
                         '{ ... } entries')
    for i, entry in enumerate(entries, start=1):
        where = f'{name}: {form.table} entry {i}'
        unknown = set(entry) - set(form.keys)
        if unknown:
            raise InputError(f'{where}: unknown key {sorted(unknown)}')
        for key_name, key in form.keys.items():
            if key_name not in entry:
                if key.needed:
                    raise InputError(f'{where}: missing key "{key_name}"')
                continue
            problem = key.problem(entry[key_name])
            if problem:
                raise InputError(f'{where}: {key_name} {problem}')
    return entries


# =============================================================================
# 4. Files written by hand: periods and corrections
# =============================================================================
def runs_text(first: int, last: int) -> str:
    return f'run {first}' if first == last else f'runs {first}-{last}'


def check_run_exists(where: str, number: int, runs: dict[int, Run]) -> None:
    if number not in runs:
        raise InputError(f'{where}: run {number} is not in the run summary')


# _____________________________________________________________________________
def apply_periods(directory: Path, name: str, value_key: str,
                  attribute: str, runs: dict[int, Run]) -> None:
    """Give each run the value of the period that holds it.

    Used for filling.toml and polarization.toml. The periods must not
    overlap.
    """
    table = FORMATS[name].table
    periods: list[tuple[int, int, str, str]] = []
    entries = read_entries(directory, name)
    for i, entry in enumerate(entries, start=1):
        where = f'{name}: {table} entry {i}'
        start, stop = run_range(entry['run'])
        check_run_exists(where, start, runs)
        check_run_exists(where, stop, runs)
        periods.append((start, stop, entry[value_key], where))

    periods.sort()
    for before, after in zip(periods, periods[1:]):
        if after[0] <= before[1]:
            raise InputError(f'{after[3]}: {runs_text(*after[:2])} overlaps '
                             f'{runs_text(*before[:2])}')
    for start, stop, value, _ in periods:
        for number in range(start, stop + 1):
            if number in runs:
                setattr(runs[number], attribute, value)


# _____________________________________________________________________________
def apply_override(directory: Path, runs: dict[int, Run]) -> None:
    """Apply the corrections written by a human. They win over guesses."""
    name = 'override.toml'
    # run -> key -> (value, where), to find two entries that disagree
    seen: dict[int, dict[str, tuple[Any, str]]] = {}
    notes: dict[int, list[str]] = {}    # run -> notes written by hand
    for i, entry in enumerate(read_entries(directory, name), start=1):
        where = f'{name}: override entry {i}'
        start, stop = run_range(entry['run'])
        values = {k: v for k, v in entry.items() if k != 'run'}
        if not set(values) - {'note'}:
            raise InputError(f'{where}: nothing to override')
        if 'include' in values and start != stop:
            raise InputError(f'{where}: include can be set for one run '
                             'only, not for a range')
        needs_note = sorted(set(values) & NOTE_NEEDED)
        if needs_note and 'note' not in values:
            raise InputError(f'{where}: {needs_note[0]} is set, so "note" '
                             'has to tell why')
        # The first and the last run must be in the run info: a mistyped
        # number is found here. Only include = true names a run taken
        # without the recorder.
        for number in dict.fromkeys((start, stop)):
            check_run_exists(where, number, runs)
            if runs[number].events is None \
                    and values.get('include') is not True:
                hint = '' if 'include' in values else \
                    ' (include = true puts it in the run info)'
                raise InputError(f'{where}: run {number} was taken without '
                                 f'the recorder{hint}')

        numbers = [n for n in range(start, stop + 1) if n in runs]
        for number in numbers:
            run = runs[number]
            for key, value in values.items():
                if key == 'note':
                    # each line can tell its own reason
                    if value not in notes.setdefault(number, []):
                        notes[number].append(value)
                    continue
                old = seen.setdefault(number, {}).get(key)
                if old is not None and old[0] != value:
                    raise InputError(f'{where}: run {number}: {key} is '
                                     f'already set by {old[1]}')
                seen[number][key] = (value, where)
            if 'data_type' in values:
                run.data_type = values['data_type']
                run.data_type_source = 'override'
            for key in ('filling', 'polarization', 'laser', 'magnet'):
                if key in values:
                    setattr(run, key, values[key])
            if 'include' in values:
                run.included = values['include']

    # The note of a run: the reason of the guess, if the guess still stands,
    # then the notes written by hand, in the order of the lines.
    for number, keys in seen.items():
        reason = '' if 'data_type' in keys else runs[number].note
        by_hand = [n for n in notes.get(number, []) if n != reason]
        runs[number].note = '; '.join(n for n in [reason] + by_hand if n)


# _____________________________________________________________________________
def override_ranges(directory: Path, runs: dict[int, Run]
                    ) -> list[tuple[int, int, int, int]]:
    """The ranges of override.toml, to see how many runs each one holds.

    Returns (number of the entry, first run, last run, number of runs in
    the run info) for each entry with a range. Call it after load_all().
    """
    ranges = []
    for i, entry in enumerate(read_entries(directory, 'override.toml'),
                              start=1):
        start, stop = run_range(entry['run'])
        if start != stop:
            n = sum(1 for number in range(start, stop + 1)
                    if number in runs and runs[number].included)
            ranges.append((i, start, stop, n))
    return ranges


# _____________________________________________________________________________
def check_changes(directory: Path, runs: dict[int, Run]) -> int:
    """Check the record of hardware changes. Returns the number of them."""
    entries = read_entries(directory, 'changes.toml')
    for i, entry in enumerate(entries, start=1):
        check_run_exists(f'changes.toml: change entry {i}',
                         run_range(entry['run'])[0], runs)
    return len(entries)


# _____________________________________________________________________________
def load_all(directory: Path) -> tuple[dict[int, Run], int]:
    runs = read_run_summary(directory / 'runsummary.csv')
    for run in runs.values():
        guess_from_title(run)
    apply_periods(directory, 'filling.toml', 'mode', 'filling', runs)
    apply_periods(directory, 'polarization.toml', 'polarization',
                  'polarization', runs)
    apply_override(directory, runs)
    n_changes = check_changes(directory, runs)
    return runs, n_changes


# _____________________________________________________________________________
def select_runs(runs: dict[int, Run],
                span: Optional[list[int]]) -> dict[int, Run]:
    """Keep only the runs span[0] to span[1] (all runs if span is None)."""
    if span is None:
        return runs
    first, last = span
    if first > last:
        raise InputError(f'first run {first} is after last run {last}')
    selected = {n: r for n, r in runs.items() if first <= n <= last}
    if not selected:
        raise InputError(f'no run from {first} to {last} in the run summary')
    return selected


# =============================================================================
# 5. Warn, print, write
# =============================================================================
def compact(numbers: list[int]) -> str:
    """Write run numbers shortly: [1, 2, 3, 7] -> '1-3, 7'."""
    parts: list[str] = []
    start = prev = None
    for n in sorted(numbers) + [None]:
        if prev is not None and n == prev + 1:
            prev = n
            continue
        if start is not None:
            parts.append(str(start) if start == prev else f'{start}-{prev}')
        start = prev = n
    return ', '.join(parts)


# _____________________________________________________________________________
def find_warnings(runs: dict[int, Run]) -> list[tuple[str, list[int]]]:
    """Find what a human should look at. Nothing here stops the build.

    Returns (what is wrong, the run numbers) for each kind of warning.
    Runs with data type Unknown are not listed here; see unknown_runs().
    """
    found: dict[str, list[int]] = {}

    def add(text: str, run: Run) -> None:
        found.setdefault(text, []).append(run.number)

    for run in runs.values():
        if not run.included:
            continue
        if run.data_type != 'Production':
            continue
        if run.magnet == 'off':
            add('production runs with magnet off', run)
        if not run.filling:
            add('production runs outside the periods of filling.toml', run)
        else:
            mode = RE_TITLE_MODE.search(run.title)
            if mode and mode.group(1).upper() != run.filling:
                add('production runs whose title tells another mode than '
                    'filling.toml', run)
        if not run.polarization:
            add('production runs outside the periods of polarization.toml',
                run)
        else:
            written = title_polarization(run.title)
            if written and written != run.polarization:
                add('production runs whose title tells another polarization '
                    'than polarization.toml', run)
    return list(found.items())


# _____________________________________________________________________________
def format_warning(text: str, numbers: list[int], all_runs: bool) -> str:
    """One line for a warning: the number of runs and where they are.

    With all_runs the run numbers are written out; without it only the
    first and the last, to keep the line short.
    """
    if all_runs:
        where = compact(numbers)
    elif len(numbers) == 1:
        where = f'run {numbers[0]}'
    else:
        where = f'from run {min(numbers)} to run {max(numbers)}'
    return f'{len(numbers)} {text}: {where}'


# _____________________________________________________________________________
def write_run_info(path: Path, runs: dict[int, Run]) -> int:
    rows = [(r.number, r.start, r.stop,
             '' if r.duration is None else r.duration,
             '' if r.events is None else r.events,
             '' if r.data_size is None else r.data_size,
             r.trigger_param, r.title, r.data_type, r.filling,
             r.polarization, r.laser, r.magnet, r.data_type_source, r.note)
            for r in runs.values() if r.included]
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(OUTPUT_COLUMNS)
        writer.writerows(rows)
    return len(rows)


def unknown_runs(runs: dict[int, Run]) -> list[Run]:
    return [r for r in runs.values()
            if r.included and r.data_type == 'Unknown']


# _____________________________________________________________________________
def toml_text(text: str) -> str:
    """Write a text as a TOML string."""
    out = []
    for c in text:
        if c in '"\\':
            out.append('\\' + c)
        elif ord(c) < 0x20 or ord(c) == 0x7f:
            out.append(f'\\u{ord(c):04x}')
        else:
            out.append(c)
    return '"' + ''.join(out) + '"'


# _____________________________________________________________________________
def write_unknown_runs(path: Path, runs: dict[int, Run]) -> int:
    """Write the runs with data type Unknown for a person to read.

    The file is written even if there is no such run, so that an old list
    does not stay.
    """
    unknown = unknown_runs(runs)
    lines = [
        '# Runs whose data type is Unknown. Written by generate_runinfo.py;',
        '# do not edit. Look at each run and set its data type in',
        f'# {CONFIG_DIR}/override.toml, such as',
        '#   { run = "1234", data_type = "Production", note = "why" },',
        '#',
        f'# {len(unknown)} runs',
    ]
    for run in unknown:
        lines += [
            '',
            '[[unknown]]',
            f'run = "{run.number}"',
            f'reason = {toml_text(run.note)}',
            f'title = {toml_text(run.title)}',
            f'trigger_param = {toml_text(run.trigger_param)}',
        ]
        if run.events is not None:      # None: taken without the recorder
            lines.append(f'events = {run.events}')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return len(unknown)


# _____________________________________________________________________________
def print_summary(runs: dict[int, Run], n_changes: int) -> None:
    included = [r for r in runs.values() if r.included]
    print(f'runs, recorder on or off: {len(runs)}')
    print(f'runs in the run info    : {len(included)}')
    for data_type in DATA_TYPES:
        n = sum(1 for r in included if r.data_type == data_type)
        n_override = sum(1 for r in included if r.data_type == data_type
                         and r.data_type_source == 'override')
        print(f'  {data_type:<12}{n:>6}  ({n_override} by override)')
    print(f'hardware changes        : {n_changes}')
