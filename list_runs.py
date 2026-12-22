#!/usr/bin/env python3
"""Print runs of runinfo.csv chosen by data type, run condition or run number.

runinfo.csv is read as it is: make it again with generate_runinfo.py after
changing an input file.

Examples:
    ./list_runs.py -t Pedestal
    ./list_runs.py -t Production -f A
    ./list_runs.py -f H -r 7000 7999
    ./list_runs.py -t Pedestal --laser off --magnet on
    ./list_runs.py -t Junk --numbers      only the run numbers
"""

import argparse
import csv
import os
import sys
from pathlib import Path
from typing import Optional

from module.runinfo import (DATA_TYPES, FILLING_MODES, ON_OFF,
                            OUTPUT_COLUMNS, POLARIZATIONS)


# _____________________________________________________________________________
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument('-i', '--input', type=Path,
                        default=Path(__file__).resolve().parent / 'runinfo.csv',
                        help='run info to read (default: runinfo.csv next '
                             'to this script)')
    parser.add_argument('-t', '--data-type', choices=DATA_TYPES, default=None,
                        help='only the runs of this data type')
    parser.add_argument('-f', '--filling', choices=FILLING_MODES,
                        default=None,
                        help='only the runs of this filling mode')
    parser.add_argument('-p', '--polarization', choices=POLARIZATIONS,
                        default=None,
                        help='only the runs of this laser polarization')
    parser.add_argument('--laser', choices=ON_OFF, default=None,
                        help='only the runs whose laser is told on or off')
    parser.add_argument('--magnet', choices=ON_OFF, default=None,
                        help='only the runs whose magnet is told on or off')
    parser.add_argument('-r', '--runs', type=int, nargs=2, default=None,
                        metavar=('FIRST', 'LAST'),
                        help='only the runs FIRST to LAST')
    parser.add_argument('--numbers', action='store_true',
                        help='print only the run numbers')
    return parser.parse_args(argv)


# _____________________________________________________________________________
def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        with open(args.input, newline='') as f:
            reader = csv.DictReader(f)
            columns = reader.fieldnames or []
            rows = list(reader)
    except OSError as e:
        print(f'error: {e} (make it with generate_runinfo.py)',
              file=sys.stderr)
        return 1
    if args.runs and args.runs[0] > args.runs[1]:
        print(f'error: first run {args.runs[0]} is after last run '
              f'{args.runs[1]}', file=sys.stderr)
        return 1
    if set(OUTPUT_COLUMNS) - set(columns):
        print(f'error: {args.input}: not a run info of this version '
              '(make it again with generate_runinfo.py)', file=sys.stderr)
        return 1
    try:
        print_rows(rows, args)
        sys.stdout.flush()
    except BrokenPipeError:
        # the reader, such as "head", stopped reading
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


# _____________________________________________________________________________
def print_rows(rows: list[dict[str, str]], args: argparse.Namespace) -> None:
    for row in rows:
        number = int(row['run'])
        chosen = {'data_type': args.data_type, 'filling': args.filling,
                  'polarization': args.polarization, 'laser': args.laser,
                  'magnet': args.magnet}
        if any(value and row[column] != value
               for column, value in chosen.items()):
            continue
        if args.runs and not args.runs[0] <= number <= args.runs[1]:
            continue
        if args.numbers:
            print(number)
        else:
            # "-": taken without the recorder (put in with include = true)
            # columns: run, events, data type, filling, polarization,
            # laser, magnet, title ("." = not told)
            print(f'{number:>6} {row["events"] or "-":>10} '
                  f'{row["data_type"]:<12}{row["filling"] or ".":<2}'
                  f'{(row["polarization"] or ".")[0]:<2}'
                  f'{"laser-" + row["laser"] if row["laser"] else ".":<10}'
                  f'{"mag-" + row["magnet"] if row["magnet"] else ".":<8}'
                  f'{row["title"]}')


if __name__ == '__main__':
    sys.exit(main())
