#!/usr/bin/env python3
"""Tests of module/runinfo.py.

Run them after changing the rules:
    python3 -m unittest -v test_runinfo

GUESS holds titles of real runs with the answer that is known to be right.
Add a line when a title is found that the rules get wrong, then change
the rules until all lines pass.
"""

import sys

if sys.version_info < (3, 11):      # before the imports that need it
    sys.exit('error: Python 3.11 or later is needed (this is '
             f'{sys.version_info.major}.{sys.version_info.minor})')

import contextlib
import csv
import io
import tempfile
import tomllib
import unittest
from pathlib import Path

import list_runs
from module.runinfo import (CONFIG_DIR, InputError, Run, find_warnings,
                            format_warning, guess_from_title, load_all,
                            override_ranges, read_entries, unknown_runs,
                            write_run_info, write_unknown_runs)

P = 'param/LambdaProduction_wCLK.txt'
CLK = 'param/CLK_1kHz.txt'
X = 'param/TOFOR.txt'       # a trigger that is none of the known ones

# (title, trigger parameter, events, data type, laser, magnet)
GUESS = [
    # usual titles
    ('Lambda production, F-mode, pol: vertical [Trig: LambdaProduction_wCLK]',
     P, 8002131, 'Production', '', ''),
    ('Pedestal run [Trig: CLK]', CLK, 371071, 'Pedestal', '', ''),
    ('Cosmic run [Trig: BGO]', 'param/2025Oct/BGOOR.txt', 3205874,
     'Cosmic', '', ''),
    ('brems run [Trig: T0xTOF]', 'param/T0xTOF.txt', 100, 'Brems', '', ''),
    ('Run for calibration [Trig: T0xeVetoxTOF/10]',
     'param/T0xeVetoxTOF.txt', 100, 'Calibration', '', ''),
    ('DAQ study for vme03 [Trig: CLK 1kHz]', CLK, 100, 'Test', '', ''),
    ('pedestal run', CLK, 111308, 'Pedestal', '', ''),
    # the expander scan is a condition of a production run
    ('Lambda production, C-mode, vertical in expander scan '
     '[Trig: LambdaProduction_wCLK]', P, 100, 'Production', '', ''),
    ('Lambda production, H-mode, pol: vertical Under Expander Scan '
     '[Trig: LambdaProduction_wCLK]', P, 100, 'Production', '', ''),
    ('(During Expander Scan) Lambda Production [Trig: Production]',
     'param/LambdaProduction.txt', 100, 'Production', '', ''),
    # remarks in front do not change the type
    ('(under laser tuning) (TOF Vth: 75mV) Lambda production, A-mode '
     '[Trig: Production]', 'param/LambdaProduction.txt', 100,
     'Production', '', ''),
    ('[under laser tuning]Lambda production, C-mode, Pol=Vertical '
     '[Trig: Production]', 'param/LambdaProduction.txt', 100,
     'Production', '', ''),
    # words of two data types: a person has to decide
    ('rate check w/production x (Beam x TOF)/1000', X, 1006084,
     'Unknown', '', ''),
    ('Production_CFT check', P, 100, 'Unknown', '', ''),
    ('Lambda production, H-mode, pol: vertical, RF TDC check '
     '[Trig: LambdaProduction_wCLK]', P, 100, 'Unknown', '', ''),
    ('BGO gain check, cosmic ray', X, 100, 'Unknown', '', ''),
    # what follows the start of the trigger description is not used
    ('TOF Vth study [Trig: Production only] Vth=75 mV',
     'param/Production_only.txt', 100, 'Test', '', ''),
    # "Trigger check" and "trig rate" are not a trigger description
    ('Trigger check', X, 100, 'Test', '', ''),
    ('Trigger rate study w/ laser', X, 100, 'Test', 'on', ''),
    ('laser tuning for max trig rate, Lambda production',
     'param/LambdaProduction.txt', 100, 'Production', '', ''),
    # only the trigger is written: nothing tells what the run is for
    ('[Trig: Production + T0x/eVetoxTOF]', 'param/LambdaProduction.txt',
     100, 'Unknown', '', ''),
    ('Magnet off run [Tring : Production only]',
     'param/HYPS_production_only_woL2_20250413.txt', 100,
     'Unknown', '', 'off'),
    ('Magnet on run [Tring : Production only]',
     'param/HYPS_production_only_woL2_20250413.txt', 100,
     'Unknown', '', 'on'),
    ('Production trigger w/ Level2', 'param/HYPS_main_20250410.txt', 100,
     'Unknown', '', ''),
    ('Magnet on production only trigger',
     'param/HYPS_production_only_woL2_20250413.txt', 100,
     'Unknown', '', 'on'),
    ('Magnet off production only trigger',
     'param/HYPS_production_only_woL2_20250413.txt', 5005678,
     'Unknown', '', 'off'),
    ('Brems run w/ production trigger', 'param/T0xTOF.txt', 100,
     'Unknown', '', ''),
    ('check w/ Production trig', X, 100, 'Unknown', '', ''),
    ('Lambda production, C-mode, Pol=Horizontal [Tirg: Production_CFT]',
     'param/Production_CFT.txt', 100, 'Production', '', ''),
    # junk
    ('Lambda production, H-mode, pol: vertical [Trig: LambdaProduction_wCLK]'
     ' --> Junk', P, 24593, 'Junk', '', ''),
    ('Pedestal run [Trig: CLK] ->junk', CLK, 100, 'Junk', '', ''),
    ('Cosmic run [Trig: BGO]Junk', 'param/BGOOR.txt', 100, 'Junk', '', ''),
    ('JUNK', X, 100, 'Junk', '', ''),
    ('Trigger check -> JUNK', X, 499999, 'Junk', '', ''),
    # a long run with "junk" may hold good data: a person has to decide
    ('Lambda production, H-mode, pol: vertical [Trig: LambdaProduction_wCLK]'
     ' --> Junk', P, 500000, 'Unknown', '', ''),
    # "->" that is not followed by "junk": a person has to decide
    ('Lambda Production, A-mode, Pol=Vertical [Trig: Lambda Production] '
     '-> DAQ check', P, 100, 'Unknown', '', ''),
    ('Lambda production [Trig: Production + T0x/eVetoxTOF/130]->laser tuning',
     'param/LambdaProduction.txt', 100, 'Unknown', '', ''),
    ('RAYRAW test rayraw-1->v1', X, 100, 'Unknown', '', ''),
    # "junk" that is not the last word: a person has to decide
    ('trigger check ->JUNK?', X, 100, 'Unknown', '', ''),
    ('junk removed, Lambda production', P, 100, 'Unknown', '', ''),
    ('Lambda production [Trig: Production]', 'param/LambdaProduction.txt',
     0, 'Junk', '', ''),
    # the title and the trigger parameter tell different things
    ('pedestal run [Trig: CLK 1kHz]', P, 100, 'Unknown', '', ''),
    ('cosmic run [Trig: CFT]', P, 100, 'Unknown', '', ''),
    ('(Under laser tuning) Lambda production, Pol=Vertical, C-mode',
     'param/TOFOR.txt', 100, 'Unknown', '', ''),
    # production and pedestal need "Lambda production" and "Pedestal run"
    ('CH2 production run (trig = production + BeamxTOF/2000 + 10Hz clock)',
     'param/HYPS_main.txt', 100, 'Unknown', '', ''),
    ('Lamdba production [Trig: Production + T0x/eVetoxTOF/130]',
     'param/LambdaProduction.txt', 100, 'Unknown', '', ''),
    ('Lambda productions', P, 100, 'Unknown', '', ''),
    ('Production run w/ Laser [Trig: CLK 1kHz]', 'param/2025July/Clock.txt',
     251360, 'Unknown', 'on', ''),
    ('pedestal (w/laser, w/o mag)', CLK, 100, 'Unknown', 'on', 'off'),
    ('Pedestal(?) run [Trig: CLK 1kHz]', CLK, 100, 'Unknown', '', ''),
    ('Pedestal  Run', CLK, 100, 'Pedestal', '', ''),
    # no word tells what the run is for
    ('In expander scan, A-mode, Pol=Vertical [Trig: Production]',
     'param/LambdaProduction.txt', 4500000, 'Unknown', '', ''),
    ('Empty run during expander scan [Trig: Lambda production], B-mode',
     'param/LambdaProduction.txt', 100, 'Unknown', '', ''),
    # words that only look like the keywords
    ('HV protection test', X, 100, 'Test', '', ''),
    ('latest firmware, cosmic run', 'param/CFT.txt', 100, 'Cosmic', '', ''),
    ('tight gate, Lambda production', P, 100, 'Production', '', ''),
    # the trigger parameter decides with the title
    ('Cosmic run', 'param/BGO_20250411.txt', 100, 'Cosmic', '', ''),
    ('Cosmic run', 'param/CFT_phi1xphi2.txt', 100, 'Cosmic', '', ''),
    ('Cosmic run', 'param/TOFOR.txt', 100, 'Unknown', '', ''),
    ('Cosmic run', 'param/LambdaProduction_CFT.txt', 100, 'Unknown', '', ''),
    # BGO or CFT is the start of the name, and "production" comes first
    ('Cosmic run', 'param/T0xCFT.txt', 100, 'Unknown', '', ''),
    ('Cosmic run', 'param/CFT_production.txt', 100, 'Unknown', '', ''),
    ('Lambda production', 'param/CFT_production.txt', 100,
     'Production', '', ''),
    ('Lambda production', 'param/LambdaProduction_CFT.txt', 100,
     'Production', '', ''),
    ('Lambda production', 'param/HYPS_production_woL2_20250413.txt', 100,
     'Production', '', ''),
    ('Lambda production', 'param/HYPS_main_20250410.txt', 100,
     'Unknown', '', ''),
    # no trigger parameter (old runs) or no title: a person decides
    ('Lambda production', '', 100, 'Unknown', '', ''),
    ('Pedestal run', '', 100, 'Unknown', '', ''),
    ('Cosmic run', '', 100, 'Unknown', '', ''),
    # laser and magnet are still read from the title
    ('Pedestal run w/ laser, w/o magnet', '', 100, 'Unknown', 'on', 'off'),
    ('Trigger check', '', 100, 'Unknown', '', ''),
    ('Trigger check -> JUNK', '', 100, 'Unknown', '', ''),
    ('Pedestal run', X, 100, 'Unknown', '', ''),
    # laser and magnet
    ('Pedestal run w/o Laser, w/o MBS [Trig: CLK 1kHz]', CLK, 217837,
     'Pedestal', 'off', ''),
    ('pedestal run (w/olaser, w/mag)', CLK, 100, 'Pedestal', 'off', 'on'),
    ('Pedestal run w magnet, w/o laser [Trig: CLK 1kHz]', CLK, 100,
     'Pedestal', 'off', 'on'),
    ('CATCH cosmic run w/o Magnet [Trig: CFTOR]', 'param/CFTOR.txt', 100,
     'Cosmic', '', 'off'),
    ('calibration run for DCs w/ laser, w/o magnet [Trig: BeamxTOF]',
     'param/BeamxTOF.txt', 100, 'Calibration', 'on', 'off'),
    ('brems run w/o B field [Trig:T0xTOF] calibration', 'param/T0xTOF.txt',
     100, 'Brems', '', 'off'),
]

SUMMARY_HEAD = ('Run Number,Start Time,Stop Time,Comment,Events,'
                'Data Size (bytes),Trigger Param')
START = '2026-01-01T00:00:00'
STOP = '2026-01-01T00:00:30'


class GuessTest(unittest.TestCase):
    def test_guess(self):
        for title, param, events, data_type, laser, magnet in GUESS:
            run = Run(1, START, STOP, events, param, title)
            guess_from_title(run)
            with self.subTest(title=title):
                self.assertEqual((run.data_type, run.laser, run.magnet),
                                 (data_type, laser, magnet))

    def test_long_junk(self):
        # (stop, events, data type); the run starts at 00:00:00
        cases = [
            ('2026-01-01T00:04:59', 499999, 'Junk'),
            ('2026-01-01T00:05:00', 100, 'Unknown'),
            ('2026-01-01T00:00:30', 500000, 'Unknown'),
            # taken without the recorder: no number of events
            ('2026-01-01T00:04:59', None, 'Junk'),
            ('2026-01-01T00:05:00', None, 'Unknown'),
            ('2026-01-01T02:00:00', 0, 'Junk'),     # 0 events comes first
        ]
        for stop, events, data_type in cases:
            run = Run(1, START, stop, events, P,
                      'Lambda production -> JUNK')
            guess_from_title(run)
            with self.subTest(stop=stop, events=events):
                self.assertEqual(run.data_type, data_type)
        self.assertEqual(run.note, '0 events')
        run = Run(1, START, '2026-01-01T00:05:00', 100, P,
                  'Lambda production -> JUNK')
        guess_from_title(run)
        self.assertEqual(run.note, 'title says junk, but the run is long')

    def test_no_stop(self):
        # (events, title, data type, note)
        cases = [
            (5000000, 'Lambda production', 'Unknown', 'run has no stop time'),
            (100, 'Lambda production -> JUNK', 'Unknown',
             'run has no stop time'),
            (0, 'Lambda production', 'Junk', '0 events'),
            # taken without the recorder: no number of events
            (None, 'Lambda production', 'Unknown', 'run has no stop time'),
        ]
        for events, title, data_type, note in cases:
            run = Run(1, START, '', events, P, title)
            guess_from_title(run)
            with self.subTest(events=events, title=title):
                self.assertEqual((run.data_type, run.note), (data_type, note))
        # no stop time comes before no trigger parameter
        run = Run(1, START, '', 100, '', 'Lambda production')
        guess_from_title(run)
        self.assertEqual(run.note, 'run has no stop time')

    def test_reason(self):
        cases = [
            ('Lambda production', P, 0, '0 events'),
            ('x -> JUNK', X, 5, 'title: junk'),
            ('x -> JUNK?', X, 5,
             'title has "junk", but not as the last word'),
            ('Lambda production -> DAQ check', P, 5, 'title has "->"'),
            ('T0xTOF', X, 5, 'title has no word that tells the data type'),
            ('Production_CFT check', P, 5,
             'title has words of more than one data type: Production, Test'),
            ('pedestal run', P, 5,
             'title says pedestal, trigger is not clock'),
            ('CH2 production run', P, 5,
             'title says production, but not "Lambda production"'),
            ('pedestal', CLK, 5,
             'title says pedestal, but not "Pedestal run"'),
            ('Lambda production', CLK, 5,
             'title says production, trigger is not production'),
            ('cosmic run', CLK, 5,
             'title says cosmic, trigger is not BGO or CFT'),
            ('cosmic run', X, 5,
             'title says cosmic, trigger is not BGO or CFT'),
            ('Lambda production', X, 5,
             'title says production, trigger is not production'),
            ('Lambda production', '', 5, 'run has no trigger parameter'),
            ('x -> JUNK', '', 5, 'run has no trigger parameter'),
            ('Lambda production', '', 0, '0 events'),
            ('', P, 5, 'run has no title'),
            ('', '', 5, 'run has no trigger parameter'),
            ('Lambda production w/o magnet', P, 5,
             'title says production with magnet off'),
            ('Production trigger w/ Level2', P, 5,
             'title names the production trigger, which does not tell the '
             'data type'),
            ('Lambda production', P, 5, ''),
        ]
        for title, param, events, note in cases:
            run = Run(1, START, STOP, events, param, title)
            guess_from_title(run)
            with self.subTest(title=title):
                self.assertEqual(run.note, note)


class FileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        rows = [SUMMARY_HEAD]
        for n in range(1, 21):
            rows.append(f'{n},2026-01/01-00:{n:02}:00,2026-01/01-00:{n:02}:30,'
                        f'Lambda production A-mode vertical,{1000 * n},'
                        f'{7 * n},param/LambdaProduction.txt')
        rows.append('21,2026-01/01-01:00:00,,no recorder,,,')
        self.summary = '\n'.join(rows) + '\n'
        self.write('runsummary.csv', self.summary)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        """Write an input file; a file written by hand goes to config/."""
        path = self.dir / name
        if name.endswith('.toml'):
            path = self.dir / CONFIG_DIR / name
            path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def test_right_files(self):
        self.write('filling.toml', 'filling = [\n'
                   ' { run = "1-10", mode = "A" },\n'
                   ' { run = "11-21", mode = "H" },\n]\n')
        self.write('polarization.toml', 'polarization = ['
                   '{ run = "1 - 20", polarization = "vertical" }]\n')
        self.write('override.toml', 'override = [\n'
                   ' { run = "3-4", data_type = "Junk", note = "trip" },\n'
                   ' { run = "5", laser = "off", magnet = "on", note = "x" },\n'
                   ' { run = "6", include = false },\n'
                   ' { run = "21", include = true, data_type = "Production",'
                   ' note = "y" },\n'
                   ' { run = "7", filling = "C" },\n]\n')
        self.write('changes.toml', 'change = ['
                   '{ run = "21", detector = "TOF", what = "HV" }]\n')
        runs, n_changes = load_all(self.dir)
        self.assertEqual(n_changes, 1)
        self.assertEqual(override_ranges(self.dir, runs), [(1, 3, 4, 2)])
        self.assertEqual(runs[1].filling, 'A')
        self.assertEqual(runs[11].filling, 'H')
        self.assertEqual(runs[21].filling, 'H')
        self.assertEqual(runs[7].filling, 'C')
        self.assertEqual(runs[2].polarization, 'vertical')
        self.assertEqual(runs[21].polarization, '')
        self.assertEqual((runs[3].data_type, runs[3].data_type_source,
                          runs[3].note), ('Junk', 'override', 'trip'))
        self.assertEqual((runs[2].data_type, runs[2].data_type_source),
                         ('Production', 'auto'))
        self.assertEqual((runs[5].laser, runs[5].magnet), ('off', 'on'))
        self.assertFalse(runs[6].included)
        self.assertTrue(runs[21].included)
        self.assertEqual((runs[21].data_type, runs[21].note),
                         ('Production', 'y'))
        self.assertEqual(runs[1].duration, 30)
        self.assertIsNone(runs[21].duration)
        self.assertEqual((runs[2].events, runs[2].data_size), (2000, 14))
        self.assertEqual((runs[21].events, runs[21].data_size), (None, None))
        path = self.dir / 'runinfo.csv'
        self.assertEqual(write_run_info(path, runs), 20)  # 6 out, 21 in
        with open(path, newline='') as f:
            reader = csv.DictReader(f)
            rows = {row['run']: row for row in reader}
        self.assertEqual(reader.fieldnames[4:6], ['events', 'data_size'])
        self.assertEqual((rows['2']['events'], rows['2']['data_size']),
                         ('2000', '14'))
        self.assertEqual((rows['21']['events'], rows['21']['data_size']),
                         ('', ''))

    def test_wrong_files(self):
        # (file, text, a part of the error)
        wrong = [
            ('filling.toml', 'filling = [{ run = "1-5", mode = "a" }]',
             'mode must be one of'),
            ('filling.toml', 'filling = [{ run = "1-5", mode = " A" }]',
             'mode must be one of'),
            ('filling.toml', 'filling = [{ run = "5-1", mode = "A" }]',
             'first run 5 is after last run 1'),
            ('filling.toml', 'filling = [{ run = "5-5", mode = "A" }]',
             'is one run; write it as "5"'),
            ('filling.toml', 'filling = [{ run = [1, 5], mode = "A" }]',
             'run must be a run \\("A"\\) or "A-B"; a list of runs'),
            ('filling.toml', 'filling = [{ run = "1-99", mode = "A" }]',
             'run 99 is not in the run summary'),
            ('filling.toml', 'filling = [{ run = "1-5", mod = "A" }]',
             'unknown key'),
            ('filling.toml', 'filling = [{ run = "1-5" }]',
             'missing key "mode"'),
            ('filling.toml', 'filling = [{ runs = [1, 5], mode = "A" }]',
             "unknown key \\['runs'\\]"),
            ('filling.toml', 'fillings = [{ run = "1-5", mode = "A" }]',
             'unknown table'),
            ('filling.toml', 'filling = [{ run = "1-5", mode = "A" },'
                             ' { run = "5-9", mode = "H" }]', 'overlap'),
            ('filling.toml', 'filling = [{ run = "1-5", mode = "A" },'
                             ' { run = "5", mode = "H" }]',
             'run 5 overlaps runs 1-5'),
            # a period without last run
            ('filling.toml', 'filling = [{ run = "1-5", mode = "A" },'
                             ' { run = "6-", mode = "H" }]',
             'run must be a run \\("A"\\) or "A-B"; '
             'the last run has to be written$'),
            ('polarization.toml',
             'polarization = [{ run = "1 - ", polarization = "vertical" }]',
             'the last run has to be written$'),
            ('filling.toml', 'filling = [{ run = "-5", mode = "A" }]',
             'run must be a run \\("A"\\) or "A-B"$'),
            ('filling.toml', 'filling = [{ run = "1-5" mode = "A" }]',
             'Unclosed inline table'),
            ('polarization.toml',
             'polarization = [{ run = "1-5", polarization = "V" }]',
             'polarization must be one of'),
            ('override.toml',
             'override = [{ run = "1", laser = "ON", note = "x" }]',
             'laser must be one of'),
            ('override.toml', 'override = [{ run = "1", filling = "" }]',
             'filling must be one of'),
            ('override.toml', 'override = [{ run = "1", note = "only" }]',
             'nothing to override'),
            ('override.toml', 'override = [{ run = "1", include = "no" }]',
             'include must be true or false'),
            # a list of runs cannot be written
            ('override.toml', 'override = [{ run = [1, 2], filling = "A" }]',
             'a list of runs cannot be written'),
            ('override.toml', 'override = [{ run = "0-3", filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"$'),
            # digits that are not ASCII
            ('override.toml',
             'override = [{ run = "\uff11-\uff13", filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"$'),
            ('override.toml',
             'override = [{ run = "1\u30003", filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"$'),
            ('override.toml', 'override = [{ run = "1,2", filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"'),
            ('override.toml', 'override = [{ run = "1-", filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"; '
             'the last run has to be written$'),
            # a run without quotes
            ('override.toml', 'override = [{ run = 1, filling = "A" }]',
             'run must be written in quotes: "1"$'),
            ('filling.toml', 'filling = [{ run = 5, mode = "A" }]',
             'run must be written in quotes: "5"$'),
            ('changes.toml',
             'change = [{ run = 1, detector = "TOF", what = "x" }]',
             'run must be written in quotes: "1"$'),
            ('override.toml', 'override = [{ run = 0, filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"$'),
            ('override.toml', 'override = [{ run = true, filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"$'),
            ('override.toml', 'override = [{ run = "3-1", filling = "A" }]',
             'first run 3 is after last run 1'),
            ('override.toml', 'override = [{ run = "", filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"$'),
            ('override.toml', 'override = [{ run = "0", filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"'),
            ('override.toml', 'override = [{ run = "2-2", filling = "A" }]',
             'is one run; write it as "2"'),
            ('override.toml', 'override = [{ run = "99", filling = "A" }]',
             'run 99 is not in the run summary'),
            ('override.toml', 'override = [{ run = [1], filling = "A" }]',
             'run must be a run \\("A"\\) or "A-B"'),
            ('override.toml',
             'override = [{ run = "1", data_type = "junk", note = "x" }]',
             'data_type must be one of'),
            # the note is needed for data_type, laser and magnet
            ('override.toml', 'override = [{ run = "1", data_type = "Junk" }]',
             'data_type is set, so "note" has to tell why'),
            ('override.toml', 'override = [{ run = "1", laser = "on" }]',
             'laser is set, so "note" has to tell why'),
            ('override.toml', 'override = [{ run = "1-3", magnet = "on" }]',
             'magnet is set, so "note" has to tell why'),
            ('override.toml',
             'override = [{ run = "1", magnet = "on", note = " " }]',
             'note must be a text that is not empty'),
            # include: for one run only
            ('override.toml', 'override = [{ run = "1-3", include = false }]',
             'include can be set for one run only'),
            ('override.toml', 'override = [{ run = "1-3", include = true }]',
             'include can be set for one run only'),
            # run 21 was taken without the recorder
            ('override.toml', 'override = [{ run = "21", filling = "A" }]',
             r'run 21 was taken without the recorder \(include = true'),
            ('override.toml', 'override = [{ run = "21", include = false }]',
             'run 21 was taken without the recorder$'),
            # also when another line has put the run in
            ('override.toml', 'override = [{ run = "21", include = true },'
                              ' { run = "21", filling = "A" }]',
             'entry 2: run 21 was taken without the recorder'),
            ('override.toml', 'override = [{ run = "19-21", filling = "A" }]',
             'run 21 was taken without the recorder'),
            ('override.toml', 'override = [{ run = "1-3", filling = "A" },'
                              ' { run = "2", filling = "H" }]',
             'run 2: filling is already set by'),
            ('changes.toml',
             'change = [{ run = "1", detector = "Tof", what = "x" }]',
             'detector must be a name'),
            ('changes.toml',
             'change = [{ run = "99", detector = "TOF", what = "x" }]',
             'run 99 is not in the run summary'),
            ('changes.toml',
             'change = [{ run = "1", detector = "TOF", what = " " }]',
             'what must be a text'),
            ('changes.toml',
             'change = [{ run = "1-2", detector = "TOF", what = "x" }]',
             'run must be one run, such as "7123"$'),
            ('changes.toml',
             'change = [{ run = "1-", detector = "TOF", what = "x" }]',
             'run must be one run, such as "7123"$'),
            ('changes.toml',
             'change = [{ run = "2-1", detector = "TOF", what = "x" }]',
             'run must be one run, such as "7123"$'),
        ]
        for name, text, part in wrong:
            self.write(name, text + '\n')
            with self.subTest(text=text):
                with self.assertRaisesRegex(InputError, f'^{name}: .*{part}'):
                    load_all(self.dir)
            (self.dir / CONFIG_DIR / name).unlink()

    def test_range_over_no_recorder(self):
        # runs 2 and 3 taken without the recorder: a range over them is
        # allowed, and they stay out of the run info
        text = self.summary
        for n in (2, 3):
            old = (f'{n},2026-01/01-00:0{n}:00,2026-01/01-00:0{n}:30,'
                   f'Lambda production A-mode vertical,{1000 * n},{7 * n},')
            self.assertEqual(text.count(old), 1)
            text = text.replace(old, old[:old.index(',Lambda')]
                                + ',Lambda production A-mode vertical,,,')
        self.write('runsummary.csv', text)
        self.write('filling.toml',
                   'filling = [{ run = "2-3", mode = "A" }]\n')
        self.write('override.toml', 'override = ['
                   '{ run = "1-4", data_type = "Junk", note = "trip" }]\n')
        runs = load_all(self.dir)[0]
        self.assertEqual([runs[n].included for n in (1, 2, 3, 4)],
                         [True, False, False, True])
        self.assertEqual((runs[1].data_type, runs[4].data_type),
                         ('Junk', 'Junk'))
        self.assertEqual(override_ranges(self.dir, runs), [(1, 1, 4, 2)])
        self.assertEqual(write_run_info(self.dir / 'runinfo.csv', runs), 18)

    def test_notes(self):
        # run 3: guessed Unknown, with a reason
        text = (self.dir / 'runsummary.csv').read_text().replace(
            '3,2026-01/01-00:03:00,2026-01/01-00:03:30,'
            'Lambda production A-mode vertical',
            '3,2026-01/01-00:03:00,2026-01/01-00:03:30,T0xTOF')
        self.write('runsummary.csv', text)
        reason = 'title has no word that tells the data type'
        cases = [
            # the reason stays, the note written by hand follows
            ('{ run = "3", laser = "on", note = "a" }', f'{reason}; a'),
            ('{ run = "3", filling = "A" }', reason),
            # data_type drops the reason, in any order of the lines
            ('{ run = "3", data_type = "Brems", note = "b" }', 'b'),
            ('{ run = "3", data_type = "Brems", note = "b" },'
             '{ run = "3", filling = "A" }', 'b'),
            ('{ run = "3", laser = "on", note = "b" },'
             '{ run = "3", data_type = "Brems", note = "b" }', 'b'),
            ('{ run = "2-4", data_type = "Junk", note = "trip" },'
             '{ run = "3", filling = "A" }', 'trip'),
            # each line has its own note; they are joined in their order
            ('{ run = "2-4", data_type = "Junk", note = "trip" },'
             '{ run = "3", laser = "on", note = "laser was on" }',
             'trip; laser was on'),
            ('{ run = "3", magnet = "on", note = "m" },'
             '{ run = "2-4", laser = "on", note = "l" },'
             '{ run = "3", filling = "A", note = "m" }', f'{reason}; m; l'),
            (f'{{ run = "3", laser = "on", note = "{reason}" }}', reason),
        ]
        for entries, note in cases:
            self.write('override.toml', f'override = [{entries}]\n')
            with self.subTest(entries=entries):
                self.assertEqual(load_all(self.dir)[0][3].note, note)

    def test_wrong_summary(self):
        good = self.summary
        wrong = [
            good + '22,2026-01/01-02:00:00\n',             # cut off
            good + '22,2026-01/01-02:00:00,,"x,5,9,\n',     # open quote
            good + '22,2026-01/01-02:00:00,,x,5,9,p,extra\n',
            # a quote in the wrong place, with the right number of fields
            good + '22,2026-01/01-02:00:00,,"x"y,5,9,p\n',
            good + '20,2026-01/01-02:00:00,,x,5,9,p\n',     # twice
            good + '22,,,x,5,9,p\n',                        # no start
            good + '22,2026-01/01-02:00:00,,x,many,9,p\n',
            good + '22,2026-01/01-02:00:00,,x,5,,p\n',      # no data size
            good + '22,2026-01/01-02:00:00,,x,,9,p\n',      # no events
            good.replace('Events', 'Event'),
        ]
        for text in wrong:
            self.write('runsummary.csv', text)
            with self.subTest(text=text[-40:]):
                with self.assertRaisesRegex(InputError, '^runsummary.csv: '):
                    load_all(self.dir)
        (self.dir / 'runsummary.csv').write_bytes(
            b'\xef\xbb\xbf' + good.encode())
        self.assertEqual(len(load_all(self.dir)[0]), 21)

    def test_warnings(self):
        text = (self.dir / 'runsummary.csv').read_text()
        self.write('filling.toml',
                   'filling = [{ run = "1-20", mode = "H" }]\n')
        self.write('polarization.toml', 'polarization = ['
                   '{ run = "1-10", polarization = "horizontal" }]\n')
        self.write('override.toml',
                   'override = [{ run = "6", magnet = "off", note = "x" }]\n')
        # run 7 is Unknown: it is not in the warnings, see unknown_runs()
        self.write('runsummary.csv', text.replace(
            '7,2026-01/01-00:07:00,2026-01/01-00:07:30,'
            'Lambda production A-mode vertical',
            '7,2026-01/01-00:07:00,2026-01/01-00:07:30,T0xTOF'))
        runs = load_all(self.dir)[0]
        self.assertEqual([r.number for r in unknown_runs(runs)], [7])
        warnings = dict(find_warnings(runs))
        # a part of the text of each warning -> its runs
        expected = {
            'production runs with magnet off': [6],
            'another mode': list(range(1, 7)) + list(range(8, 21)),
            'another polarization': [1, 2, 3, 4, 5, 6, 8, 9, 10],
            'outside the periods of polarization.toml': list(range(11, 21)),
        }
        self.assertEqual(len(warnings), len(expected), warnings)
        for part, numbers in expected.items():
            found = [n for text, n in warnings.items() if part in text]
            with self.subTest(part=part):
                self.assertEqual(found, [numbers])

    def test_format_warning(self):
        self.assertEqual(format_warning('x', [3, 1, 2, 7], all_runs=True),
                         '4 x: 1-3, 7')
        self.assertEqual(format_warning('x', [3, 1, 2, 7], all_runs=False),
                         '4 x: from run 1 to run 7')
        self.assertEqual(format_warning('x', [7], all_runs=False),
                         '1 x: run 7')
        self.assertEqual(format_warning('x', [7], all_runs=True), '1 x: 7')

    def test_unknown_runs(self):
        title = 'T0xTOF "a\\b" \x01\x7f ビーム'
        text = (self.dir / 'runsummary.csv').read_text().replace(
            '3,2026-01/01-00:03:00,2026-01/01-00:03:30,'
            'Lambda production A-mode vertical',
            '3,2026-01/01-00:03:00,2026-01/01-00:03:30,"'
            + title.replace('"', '""') + '"')
        (self.dir / 'runsummary.csv').write_text(text, encoding='utf-8')
        # run 21 is Unknown too, but was taken without the recorder
        path = self.dir / 'unknown_runs.toml'
        self.assertEqual(write_unknown_runs(path, load_all(self.dir)[0]), 1)
        with open(path, 'rb') as f:
            self.assertEqual(tomllib.load(f), {'unknown': [{
                'run': '3',
                'reason': 'title has no word that tells the data type',
                'title': title,
                'trigger_param': 'param/LambdaProduction.txt',
                'events': 3000}]})
        # an override ends it; the file is written again, without runs
        self.write('override.toml',
                   'override = ['
                   '{ run = "3", data_type = "Brems", note = "x" }]\n')
        self.assertEqual(write_unknown_runs(path, load_all(self.dir)[0]), 0)
        with open(path, 'rb') as f:
            self.assertEqual(tomllib.load(f), {})
        # a run taken without the recorder has no number of events
        self.write('override.toml',
                   'override = ['
                   '{ run = "3", data_type = "Brems", note = "x" },'
                   ' { run = "21", include = true }]\n')
        self.assertEqual(write_unknown_runs(path, load_all(self.dir)[0]), 1)
        with open(path, 'rb') as f:
            self.assertNotIn('events', tomllib.load(f)['unknown'][0])

    def test_file_in_old_place(self):
        for name in ('filling.toml', 'polarization.toml', 'override.toml',
                     'changes.toml'):
            (self.dir / name).write_text('')
            with self.subTest(name=name):
                with self.assertRaisesRegex(InputError, f'^{name}: found in'):
                    load_all(self.dir)
            (self.dir / name).unlink()

    def test_no_file(self):
        self.assertEqual(read_entries(self.dir, 'override.toml'), [])
        runs, n_changes = load_all(self.dir)
        self.assertEqual((len(runs), n_changes), (21, 0))

    def test_run_summary_place(self):
        path = self.dir / 'runsummary.csv'
        real = self.dir / 'real.csv'
        path.rename(real)
        with self.assertRaisesRegex(InputError,
                                    '^runsummary.csv: not found in '):
            load_all(self.dir)
        path.symlink_to(real)               # a link to the file
        self.assertEqual(len(load_all(self.dir)[0]), 21)
        real.unlink()                       # the link is left alone
        with self.assertRaisesRegex(
                InputError, '^runsummary.csv: the file of this link is not '
                            r'found: /.*/real\.csv$'):
            load_all(self.dir)
        path.unlink()
        path.symlink_to('real.csv')         # the same with a relative link
        with self.assertRaisesRegex(
                InputError, '^runsummary.csv: the file of this link is not '
                            r'found: /.*/real\.csv$'):
            load_all(self.dir)
        real.write_text(self.summary, encoding='utf-8')
        self.assertEqual(len(load_all(self.dir)[0]), 21)
        path.unlink()
        path.mkdir()
        with self.assertRaisesRegex(InputError,
                                    '^runsummary.csv: not a file$'):
            load_all(self.dir)


class ListRunsTest(unittest.TestCase):
    def test_options(self):
        # words as options; capital and small letters are not told apart
        args = list_runs.parse_args(
            ['--type', 'production', '--filling', 'a', '--pol', 'VERTICAL',
             '--laser', 'ON', '--magnet', 'Off', '--run', '1', '5'])
        self.assertEqual(
            (args.data_type, args.filling, args.polarization, args.laser,
             args.magnet, args.runs),
            ('Production', 'A', 'vertical', 'on', 'off', [1, 5]))
        args = list_runs.parse_args(['-t', 'Junk', '-f', 'H', '-p',
                                     'horizontal', '-r', '2', '3'])
        self.assertEqual(
            (args.data_type, args.filling, args.polarization, args.runs),
            ('Junk', 'H', 'horizontal', [2, 3]))
        with self.assertRaises(SystemExit), \
                contextlib.redirect_stderr(io.StringIO()):
            list_runs.parse_args(['--type', 'prod'])

    def test_print(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'runinfo.csv'
            runs = {n: Run(n, START, STOP, 100, P, 'x', included=True)
                    for n in (1, 2)}
            runs[1].data_type, runs[2].data_type = 'Junk', 'Test'
            write_run_info(path, runs)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(list_runs.main(
                    ['-i', str(path), '--type', 'junk', '--numbers']), 0)
            self.assertEqual(out.getvalue(), '1\n')


if __name__ == '__main__':
    unittest.main()
