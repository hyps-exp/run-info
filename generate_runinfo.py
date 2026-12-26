#!/usr/bin/env python3
"""Make runinfo.csv, the run information table, from the run summary.

Inputs (in the directory given with -d, default: the directory of this
script):
    runsummary.csv            the run summary
                              (a file or a link to it; not kept in Git,
                              see README.md)
    config/filling.toml       periods of the accelerator filling mode
    config/polarization.toml  periods of the laser polarization
    config/override.toml      corrections of runs
    config/changes.toml       record of hardware changes
Outputs:
    runinfo.csv        one line for each run taken with the recorder
    unknown_runs.toml  the runs whose data type could not be told, with
                       the reason; set their data type in
                       config/override.toml

The inputs are checked first. If one is wrong, nothing is written. How to
write the four TOML files in config/ is described in docs/config.md.

Examples:
    ./generate_runinfo.py
    ./generate_runinfo.py -r 7000 7100    writes runinfo_7000-7100.csv and
                                          unknown_runs_7000-7100.toml
"""

import sys

if sys.version_info < (3, 11):      # before the imports that need it
    sys.exit('error: Python 3.11 or later is needed (this is '
             f'{sys.version_info.major}.{sys.version_info.minor})')

import argparse
from pathlib import Path
from typing import Optional

from module.runinfo import (InputError, find_warnings, format_warning,
                            load_all, print_summary, select_runs,
                            write_run_info, write_unknown_runs)


# _____________________________________________________________________________
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument('-d', '--directory', type=Path,
                        default=Path(__file__).resolve().parent,
                        help='directory of the input and output files')
    parser.add_argument('-r', '--runs', type=int, nargs=2, default=None,
                        metavar=('FIRST', 'LAST'),
                        help='write only runs FIRST to LAST (for a test),\n'
                             'to runinfo_FIRST-LAST.csv and\n'
                             'unknown_runs_FIRST-LAST.toml')
    return parser.parse_args(argv)


# _____________________________________________________________________________
def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        # The input files are always checked for all runs. Only what is
        # printed and written is limited to the given runs.
        runs, n_changes = load_all(args.directory)
        runs = select_runs(runs, args.runs)
    except (InputError, OSError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    print_summary(runs, n_changes)
    # short warnings; ./check_inputs.py -l lists the runs
    for text, numbers in find_warnings(runs):
        print(f'warning: {format_warning(text, numbers, all_runs=False)}',
              file=sys.stderr)
    tail = '' if args.runs is None else f'_{args.runs[0]}-{args.runs[1]}'
    path = args.directory / f'runinfo{tail}.csv'
    unknown_path = args.directory / f'unknown_runs{tail}.toml'
    try:
        n = write_run_info(path, runs)
        n_unknown = write_unknown_runs(unknown_path, runs)
    except OSError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    print(f'wrote {n} runs to {path}')
    if n_unknown:
        print(f'warning: {n_unknown} runs with data type Unknown; see '
              f'{unknown_path} and set their data type in '
              'config/override.toml',
              file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
