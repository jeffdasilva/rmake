# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Exchange valid bytecode between the stock and rebuilt Lua executables."""

from pathlib import Path
import shutil
import subprocess
import sys

WITNESS = Path('bytecode-witness')
SOURCE = WITNESS / 'sort.lua'
STOCK_CHUNK = WITNESS / 'stock.luac'
REBUILT_CHUNK = WITNESS / 'rebuilt.luac'
STOCK_LUA = WITNESS / 'stock-lua'
SOURCE_BYTES = b"local t = {3, 1, 2}\ntable.sort(t)\nio.write(_VERSION, '|', table.concat(t, ','), '\\n')\n"


def run(*args):
    result = subprocess.run(args, capture_output=True)
    if result.returncode or result.stderr:
        raise SystemExit(f'{args[0]} failed with status {result.returncode}: {result.stderr!r}')
    return result.stdout


def compile_chunk(output):
    if run('./src/luac', '-s', '-o', output, SOURCE):
        raise SystemExit('unexpected output from luac')
    chunk = output.read_bytes()
    if not chunk.startswith(b'\x1bLua\x54\x00'):
        raise SystemExit('expected a valid Lua 5.4 bytecode header')
    return chunk


def fresh():
    WITNESS.mkdir()
    shutil.copy2('src/lua', STOCK_LUA)
    SOURCE.write_bytes(SOURCE_BYTES)
    compile_chunk(STOCK_CHUNK)
    return run('./src/lua', STOCK_CHUNK)


def rebuilt():
    if compile_chunk(REBUILT_CHUNK) != STOCK_CHUNK.read_bytes():
        raise SystemExit('the rebuilt luac changed the stripped bytecode')
    return run('./src/lua', STOCK_CHUNK) + run(STOCK_LUA, REBUILT_CHUNK)


if __name__ == '__main__':
    _, mode = sys.argv
    operations = {'fresh': fresh, 'rebuilt': rebuilt}
    sys.stdout.buffer.write(operations[mode]())
