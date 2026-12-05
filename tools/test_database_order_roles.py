# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Candidate-free controls for strict VPATH directory observations."""
from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import unittest
from unittest.mock import patch

import database_order_roles as roles


class DatabaseOrderRoleTests(unittest.TestCase):
    def setUp(self):
        self.model = next(model for model in roles.models() if model.id == 'selective-vpath-matching-startup')

    def source_row(self, count):
        return f'# source (device 10, inode 30): {count} files, no impossibilities so far.'.encode()

    def stdout(self, count):
        clock = b'Sun Sep 13 12:26:40 2020'
        return b'\n'.join((
            b'# Make data base, printed on ' + clock, b'', b'# Directories', b'',
            b'# . (device 10, inode 20): 3 files, no impossibilities.', self.source_row(count),
            f'# {3 + count} files, no impossibilities in 2 directories.'.encode(), b'',
            b'# Implicit Rules', b'', b'# Files', *self.model.records, b'', b'# files hash-table stats:', b'',
            b'# Finished Make data base on ' + clock, b'',
        ))

    def validate(self, output):
        state = dict(self.model.implicit_vpath_states)['source']
        checked = ((b'source', 10, 30, roles.VPATH_DIRECTORY_STATES[state]),)
        return roles.validate_stdout(self.model, output, 1600000000, 1600000000, Path('/workspace'),
                                     (10, 20), checked)

    def test_supported_counts_and_totals_remain_in_positioned_bytes(self):
        for count in (1, 2, 3):
            with self.subTest(count=count):
                output = self.stdout(count)
                positioned = self.validate(output)
                expected = output.replace(b'(device 10, inode 30)', b'<checked directory identity>')
                expected = expected.replace(b'(device 10, inode 20)', b'<checked directory identity>')
                expected = expected.replace(b'Sun Sep 13 12:26:40 2020', b'<checked libc ctime>')
                self.assertEqual(positioned, expected)

    def test_requires_authorized_count_and_one_independently_statted_row(self):
        output = self.stdout(1)
        source_row = self.source_row(1)
        cases = {
            'zero': self.stdout(0),
            'four': self.stdout(4),
            'finished scan': output.replace(source_row, source_row.replace(b' so far.', b'.')),
            'wrong device': output.replace(b'device 10, inode 30', b'device 11, inode 30'),
            'wrong inode': output.replace(b'inode 30', b'inode 31'),
            'same count repeated': output.replace(source_row, source_row + b'\n' + source_row),
            'both counts repeated': output.replace(source_row, source_row + b'\n' + self.source_row(2)),
            'row moved outside section': output.replace(source_row + b'\n', b'') + source_row + b'\n',
        }
        for name, invalid in cases.items():
            with self.subTest(name=name), self.assertRaisesRegex(
                roles.harness.HarnessError, 'prerequisite directory differs from independent stat or expected state'
            ):
                self.validate(invalid)

    def test_triplets_compare_all_positioned_bytes(self):
        def observed(output):
            positioned = self.validate(output)
            return {'positioned_stdout_sha256': hashlib.sha256(positioned).hexdigest()}, positioned

        one, two, three = (observed(self.stdout(count)) for count in (1, 2, 3))
        summary = observed(self.stdout(1).replace(b'4 files, no impossibilities in 2 directories.',
                                                  b'5 files, no impossibilities in 2 directories.'))
        examples = (
            ((one, one, one), True),
            ((two, two, two), True),
            ((three, three, three), True),
            ((one, two, one), False),
            ((one, one, two), False),
            ((one, one, summary), False),
        )
        for strict in (False, True):
            for index, (triplet, passed) in enumerate(examples):
                with self.subTest(strict=strict, example=index), patch.object(roles, 'observe', side_effect=triplet):
                    with redirect_stdout(io.StringIO()):
                        [row] = roles.run([self.model], [Path('unused')] * 3, stop_on_unexpected_gnu=strict)
                    self.assertEqual(row['passed'], passed)
                    self.assertEqual(len(row['observations']), 3)
                    self.assertNotIn('unexpected_gnu', row)
