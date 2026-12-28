"""Run one command for the server, in a process of its own.

The server can stop a process that takes too long, such as one that a regular
expression keeps busy, and it survives one that crashes in libzim.
"""

import argparse
import json
import sys
from functools import partial

from wikizim.cli import ARCHIVE_COMMANDS, NextStep, next_command, run_command, run_here
from wikizim.models import UsageError


def answer(request: str) -> int:
    """Run the command in a JSON request, and return its exit status."""
    fields = json.loads(request)
    next_step: NextStep = (
        _next_call if fields["for_mcp"] else partial(next_command, windows=fields["windows"])
    )
    return run_command(fields["arguments"], lambda options: _run(options, next_step))


def _run(options: argparse.Namespace, next_step: NextStep) -> int:
    # A client must not start servers, or learn which files the server has.
    if options.command not in ARCHIVE_COMMANDS:
        raise UsageError(f"A server does not run 'wiki {options.command}'.")
    if options.zim:
        raise UsageError("A server reads only its own archive, so it does not take --zim.")
    return run_here(options, next_step)


def _next_call(options: argparse.Namespace, next_offset: int | None) -> str:
    return (
        f"call {options.command} again with offset={next_offset} and the other arguments unchanged"
    )


if __name__ == "__main__":
    raise SystemExit(answer(sys.stdin.buffer.read().decode("utf-8")))
