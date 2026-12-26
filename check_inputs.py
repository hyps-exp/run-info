#!/usr/bin/env python3
"""Check the inputs of the run info. Nothing is written.

The same check as in generate_runinfo.py is done on runsummary.csv and on
the files in config/: filling.toml, polarization.toml, override.toml and
changes.toml. Then the number of runs of each data type and the warnings
are printed. If an input is wrong, one line tells the file and the number
of the entry, and the exit code is 1.

A warning tells the number of runs and the first and the last of them.
With -l it lists all of them, and tells for each range of override.toml
how many runs of the run info it holds.

Examples:
    ./check_inputs.py
    ./check_inputs.py -l              list the runs of each warning
    ./check_inputs.py -r 7000 7100    count and warn only for these runs
"""

import sys

if sys.version_info < (3, 11):      # before the imports that need it
    sys.exit('error: Python 3.11 or later is needed (this is '
             f'{sys.version_info.major}.{sys.version_info.minor})')

import argparse
from pathlib import Path
from typing import Optional

from module.runinfo import (InputError, find_warnings, format_warning,
                            load_all, override_ranges, print_summary,
                            select_runs, unknown_runs)


# _____________________________________________________________________________
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument('-d', '--directory', type=Path,
                        default=Path(__file__).resolve().parent,
                        help='directory of the input and output files')
    parser.add_argument('-r', '--runs', type=int, nargs=2, default=None,
                        metavar=('FIRST', 'LAST'),
                        help='count and warn only for the runs FIRST to LAST')
    parser.add_argument('-l', '--list-runs', action='store_true',
                        help='list all runs of each warning, and the number\n'
                             'of runs in each range of override.toml')
    return parser.parse_args(argv)


# _____________________________________________________________________________
def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        # The input files are always checked for all runs. Only what is
        # printed and written is limited to the given runs.
        runs, n_changes = load_all(args.directory)
        ranges = override_ranges(args.directory, runs)
        runs = select_runs(runs, args.runs)
    except (InputError, OSError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    print_summary(runs, n_changes)
    if args.list_runs:
        # a range that holds more runs than meant is seen here
        for entry, first, last, n in ranges:
            print(f'override.toml: override entry {entry}: runs {first}-'
                  f'{last}, {n} in the run info')
    for text, numbers in find_warnings(runs):
        print('warning: '
              + format_warning(text, numbers, all_runs=args.list_runs),
              file=sys.stderr)
    n_unknown = len(unknown_runs(runs))
    if n_unknown:
        print(f'warning: {n_unknown} runs with data type Unknown; '
              'generate_runinfo.py writes the list of them',
              file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
