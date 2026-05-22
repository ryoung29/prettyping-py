#!/usr/bin/env python3

__version__ = "0.1.0"

import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
from collections import deque
from dataclasses import dataclass, field


PING_RE = re.compile(
    r"^\d+ bytes from .*[:,] icmp_[rs]eq=(\d+) (?:ttl|hlim)=\d+ time=([0-9.]+)\s*ms"
)

HTTPING_RE = re.compile(
    r"^.*onnected to.*, seq=(\d+) time=([0-9.]+)\s*ms"
)

TIMEOUT_RE = re.compile(
    r"^Request timeout for icmp_seq (\d+)"
)


def positive_int_or_auto(value: str):
    if value == "auto":
        return None
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer value: {value}") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError("value must be non-negative")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=os.path.basename(sys.argv[0]),
        description=(
            "A compact colored wrapper around the system ping command. "
            "Known prettyping parameters are handled by this script; all other "
            "arguments are passed directly to ping."
        ),
        allow_abbrev=False,
        add_help=False,
    )

    help_group = parser.add_argument_group("help")
    help_group.add_argument("-h", "-help", "--help", action="help")

    prettyping = parser.add_argument_group("prettyping parameters")
    prettyping.add_argument("-color", "--color", dest="color", action="store_true", default=True)
    prettyping.add_argument("-nocolor", "--nocolor", dest="color", action="store_false")

    prettyping.add_argument(
        "-multicolor",
        "--multicolor",
        dest="multicolor",
        action="store_true",
        default=True,
    )
    prettyping.add_argument(
        "-nomulticolor",
        "--nomulticolor",
        dest="multicolor",
        action="store_false",
    )

    prettyping.add_argument("-unicode", "--unicode", dest="unicode", action="store_true", default=True)
    prettyping.add_argument("-nounicode", "--nounicode", dest="unicode", action="store_false")

    prettyping.add_argument("-legend", "--legend", dest="legend", action="store_true", default=True)
    prettyping.add_argument("-nolegend", "--nolegend", dest="legend", action="store_false")

    prettyping.add_argument(
        "-terminal",
        "--terminal",
        dest="terminal",
        action="store_true",
        default=sys.stdout.isatty(),
    )
    prettyping.add_argument("-noterminal", "--noterminal", dest="terminal", action="store_false")

    prettyping.add_argument("-last", "--last", type=int, default=60)
    prettyping.add_argument("-columns", "--columns", type=int, default=0)
    prettyping.add_argument("-lines", "--lines", type=int, default=0)
    prettyping.add_argument("-rttmin", "--rttmin", type=positive_int_or_auto, default=None)
    prettyping.add_argument("-rttmax", "--rttmax", type=positive_int_or_auto, default=None)

    prettyping.add_argument(
        "-awkbin",
        "--awkbin",
        default="awk",
        help="Accepted for compatibility; ignored by this Python version.",
    )
    prettyping.add_argument(
        "-v",
        "-version",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    prettyping.add_argument("-pingbin", "--pingbin", default="ping")
    prettyping.add_argument("-6", dest="ipv6", action="store_true")

    return parser


@dataclass
class EscapeCodes:
    default: str = ""
    bold: str = ""
    red: str = ""
    green: str = ""
    yellow: str = ""
    blue: str = ""
    magenta: str = ""
    cyan: str = ""
    white: str = ""
    yellow_on_green: str = ""
    red_on_yellow: str = ""

    nextline: str = "\n"
    cursor_up: str = "\033[A"
    erase_line_end: str = "\033[0K"
    erase_line: str = "\033[2K"
    save_pos: str = "\0337"
    restore_pos: str = "\0338"

    @classmethod
    def build(cls, use_color: bool) -> "EscapeCodes":
        if not use_color:
            return cls()

        return cls(
            default="\033[0m",
            bold="\033[1m",
            red="\033[0;31m",
            green="\033[0;32m",
            yellow="\033[0;33m",
            blue="\033[0;34m",
            magenta="\033[0;35m",
            cyan="\033[0;36m",
            white="\033[0;37m",
            yellow_on_green="\033[42;33m",
            red_on_yellow="\033[43;31m",
        )


@dataclass
class PrettyPing:
    args: argparse.Namespace
    esc: EscapeCodes = field(init=False)
    columns: int = 80
    lines: int = 24

    last_seq: int = 0
    received: int = 0
    lost: int = 0
    total_rtt: float = 0.0
    min_rtt: float = 0.0
    max_rtt: float = 0.0
    last_rtt: float = 0.0

    is_printing_dots: bool = False
    curr_col: int = 0

    other_line: str = ""
    other_line_times: int = 0

    lastn_lost: deque = field(init=False)
    lastn_rtt: deque = field(init=False)

    block: list[str] = field(default_factory=list)
    block_rtt_min: int = 0
    block_rtt_max: int = 0
    block_rtt_range: int = 0

    def __post_init__(self):
        self.esc = EscapeCodes.build(self.args.color)
        self.lastn_lost = deque(maxlen=max(1, self.args.last))
        self.lastn_rtt = deque(maxlen=max(1, self.args.last))
        self.update_terminal_size()
        self.configure_blocks()

    def write(self, text: str):
        sys.stdout.write(text)
        sys.stdout.flush()

    def update_terminal_size(self):
        size = shutil.get_terminal_size(fallback=(80, 24))
        self.columns = size.columns
        self.lines = size.lines

        if self.args.columns > 0:
            self.columns = self.args.columns
        if self.args.lines > 0:
            self.lines = self.args.lines

    def configure_blocks(self):
        e = self.esc

        if self.args.unicode:
            self.block = [
                e.green + "▁",
                e.green + "▂",
                e.green + "▃",
                e.green + "▄",
                e.green + "▅",
                e.green + "▆",
                e.green + "▇",
                e.green + "█",
                e.yellow_on_green + "▁",
                e.yellow_on_green + "▂",
                e.yellow_on_green + "▃",
                e.yellow_on_green + "▄",
                e.yellow_on_green + "▅",
                e.yellow_on_green + "▆",
                e.yellow_on_green + "▇",
                e.yellow_on_green + "█",
                e.red_on_yellow + "▁",
                e.red_on_yellow + "▂",
                e.red_on_yellow + "▃",
                e.red_on_yellow + "▄",
                e.red_on_yellow + "▅",
                e.red_on_yellow + "▆",
                e.red_on_yellow + "▇",
                e.red_on_yellow + "█",
            ]

            if self.args.multicolor and self.args.color:
                self.block = self.block[:24]
                self.block_rtt_min = 10
                self.block_rtt_max = 230
            else:
                self.block = self.block[:8]
                self.block_rtt_min = 25
                self.block_rtt_max = 175
        else:
            self.block = [
                e.green + "_",
                e.green + ".",
                e.green + "o",
                e.green + "O",
                e.yellow + "_",
                e.yellow + ".",
                e.yellow + "o",
                e.yellow + "O",
                e.red + "_",
                e.red + ".",
                e.red + "o",
                e.red + "O",
            ]

            if self.args.multicolor and self.args.color:
                self.block = self.block[:12]
                self.block_rtt_min = 20
                self.block_rtt_max = 220
            else:
                self.block = self.block[:4]
                self.block_rtt_min = 75
                self.block_rtt_max = 225

        if self.args.rttmin and self.args.rttmax:
            self.block_rtt_min = self.args.rttmin
            self.block_rtt_max = self.args.rttmax
        elif self.args.rttmin:
            self.block_rtt_min = self.args.rttmin
            self.block_rtt_max = self.block_rtt_min * (len(self.block) - 1)
        elif self.args.rttmax:
            self.block_rtt_max = self.args.rttmax
            self.block_rtt_min = int(self.block_rtt_max / max(1, len(self.block) - 1))

        self.block_rtt_range = max(1, self.block_rtt_max - self.block_rtt_min)

    def print_response_legend(self):
        if not self.args.legend or len(self.block) <= 1:
            return

        width = 0
        label = "0 "
        width += len(label) + 1
        self.write(label + self.block[0] + self.esc.default)

        for i in range(1, len(self.block)):
            value = self.block_rtt_min + self.ceil((i - 1) * self.block_rtt_range / (len(self.block) - 2))
            label = f"{value} "
            width += len(label) + 1

            if self.args.terminal and width + 1 >= self.columns:
                self.write("\n")
                width = len(label) + 1
            else:
                self.write(" ")
                width += 1

            self.write(label + self.block[i] + self.esc.default)

        self.write(" ∞\n")

    @staticmethod
    def ceil(value: float) -> int:
        integer = int(value)
        return integer if value == integer else integer + 1

    def print_newlines_if_needed(self):
        if self.args.terminal:
            if self.curr_col >= self.columns - 1:
                self.curr_col = 0

            if self.curr_col == 0:
                if self.is_printing_dots:
                    self.write("\n")
                self.write(self.esc.default + "\n\n" + self.esc.cursor_up + self.esc.cursor_up + self.esc.erase_line)
        else:
            if self.curr_col >= self.args.last:
                self.curr_col = 0
                self.write(self.esc.default + "\n")
                self.print_statistics_bar()

        self.is_printing_dots = True

    def print_received_response(self, rtt: float):
        if rtt < self.block_rtt_min:
            block_index = 0
        elif rtt >= self.block_rtt_max:
            block_index = len(self.block) - 1
        else:
            block_index = 1 + int((rtt - self.block_rtt_min) * (len(self.block) - 2) / self.block_rtt_range)

        self.write(self.block[block_index])
        self.curr_col += 1

    def print_missing_response(self):
        self.write(self.esc.red + "!")
        self.curr_col += 1

    def process_rtt(self, rtt: float):
        self.last_rtt = rtt
        self.total_rtt += rtt

        if self.received == 0:
            self.min_rtt = rtt
            self.max_rtt = rtt
        else:
            self.min_rtt = min(self.min_rtt, rtt)
            self.max_rtt = max(self.max_rtt, rtt)

        self.lastn_rtt.append(rtt)

    def lost_a_packet(self):
        self.print_newlines_if_needed()
        self.print_missing_response()
        self.last_seq += 1
        self.lost += 1
        self.lastn_lost.append(1)

    def print_overall(self):
        total = self.lost + self.received
        percentage_lost = self.lost * 100 / total if total else 0
        avg_rtt = self.total_rtt / self.received if self.received else 0

        if self.args.terminal:
            self.write(
                f"{self.lost:2d}/{total:3d} ({percentage_lost:2.0f}%) lost; "
                f"{self.min_rtt:4.0f}/{self.esc.bold}{avg_rtt:4.0f}"
                f"{self.esc.default}/{self.max_rtt:4.0f}ms; "
                f"last: {self.esc.bold}{self.last_rtt:4.0f}{self.esc.default}ms"
            )
        else:
            self.write(
                f"{self.lost:2d}/{total:3d} ({percentage_lost:2.0f}%) lost; "
                f"{self.min_rtt:4.0f}/{self.esc.bold}{avg_rtt:4.0f}"
                f"{self.esc.default}/{self.max_rtt:4.0f}ms"
            )

    def print_last_n(self):
        lost_size = len(self.lastn_lost)
        lost_sum = sum(self.lastn_lost)
        percentage_lost = lost_sum * 100 / lost_size if lost_size else 0

        self.write(f"{lost_sum:2d}/{lost_size:3d} ({percentage_lost:2.0f}%) lost; ")

        if self.lastn_rtt:
            values = list(self.lastn_rtt)
            minimum = min(values)
            maximum = max(values)
            average = sum(values) / len(values)
            mdev = sum(abs(value - average) for value in values) / len(values)
        else:
            minimum = maximum = average = mdev = 0

        self.write(
            f"{minimum:4.0f}/{self.esc.bold}{average:4.0f}"
            f"{self.esc.default}/{maximum:4.0f}/{mdev:4.0f}ms "
            f"(last {len(self.lastn_rtt)})"
        )

    def print_statistics_bar(self):
        if self.args.terminal:
            self.write(self.esc.save_pos + self.esc.default)
            self.write(self.esc.nextline + self.esc.erase_line)
            self.print_overall()
            self.write(self.esc.nextline + self.esc.erase_line)
            self.print_last_n()
            self.write(self.esc.restore_pos)
        else:
            self.print_overall()
            self.write("\n")
            self.print_last_n()
            self.write("\n")

    def print_statistics_bar_if_terminal(self):
        if self.args.terminal:
            self.print_statistics_bar()

    def other_line_is_printed(self):
        if self.is_printing_dots:
            if self.args.terminal:
                self.write(self.esc.default + self.esc.nextline + self.esc.nextline + "\n")
            else:
                self.write(self.esc.default + "\n")
                self.print_statistics_bar()

        self.is_printing_dots = False
        self.curr_col = 0

    def other_line_is_repeated(self):
        if self.other_line_times < 2:
            return

        if self.args.terminal:
            self.write(self.esc.default + self.esc.erase_line + "\r")

        self.write(f"Last message repeated {self.other_line_times} times.")

        if not self.args.terminal:
            self.write("\n")

    def other_line_finished_repeating(self):
        if self.other_line_times >= 2:
            if self.args.terminal:
                self.write("\n")
            else:
                self.other_line_is_repeated()

        self.other_line = ""
        self.other_line_times = 0

    def handle_response(self, seq: int, rtt: float):
        if self.other_line_times >= 2:
            self.other_line_finished_repeating()

        self.process_rtt(rtt)

        while self.last_seq < seq - 1:
            self.lost_a_packet()

        self.print_newlines_if_needed()
        self.print_received_response(rtt)

        self.last_seq = seq
        self.received += 1
        self.lastn_lost.append(0)

        self.print_statistics_bar_if_terminal()

    def handle_timeout(self, seq: int):
        if self.other_line_times >= 2:
            self.other_line_finished_repeating()

        self.lost_a_packet()
        self.last_seq = seq

        self.print_newlines_if_needed()
        self.print_statistics_bar_if_terminal()

    def handle_other_line(self, line: str):
        self.other_line_is_printed()

        normalized = re.sub(r"icmp_seq[= ][0-9]+", "", line)

        if normalized == self.other_line:
            self.other_line_times += 1
            if self.args.terminal:
                self.other_line_is_repeated()
        else:
            self.other_line_finished_repeating()
            self.other_line = normalized
            self.other_line_times = 1
            self.write(line + "\n")

    def handle_sigwinch(self, *_):
        self.update_terminal_size()

        if not self.is_printing_dots:
            return

        if self.curr_col < self.columns - 1:
            self.write(
                self.esc.nextline
                + self.esc.nextline
                + self.esc.cursor_up
                + self.esc.cursor_up
                + f"\033[{self.curr_col + 1}G"
                + self.esc.default
                + self.esc.erase_line_end
            )

        self.print_newlines_if_needed()
        self.print_statistics_bar_if_terminal()

    def process_line(self, line: str):
        line = line.rstrip("\n")

        match = PING_RE.match(line)
        if match:
            self.handle_response(seq=int(match.group(1)), rtt=float(match.group(2)))
            return

        match = HTTPING_RE.match(line)
        if match:
            self.handle_response(seq=int(match.group(1)), rtt=float(match.group(2)))
            return

        match = TIMEOUT_RE.match(line)
        if match:
            self.handle_timeout(seq=int(match.group(1)))
            return

        if line == "":
            return

        if line == "error shutting down ssl":
            return

        if line == "SIGWINCH":
            self.handle_sigwinch()
            return

        self.handle_other_line(line)


def validate_and_prepare_args(args: argparse.Namespace, ping_params: list[str], parser: argparse.ArgumentParser):
    if args.ipv6:
        args.pingbin = "ping6"

    cleaned = []

    iterator = iter(ping_params)
    for item in iterator:
        if item == "-f":
            parser.error("You cannot use the -f (flood) option.")
        if item == "-R":
            parser.error("You cannot use the -R (record route) option.")
        if item == "-q":
            parser.error("You cannot use the -q (quiet) option.")

        if item in {"-v", "-a"}:
            continue

        cleaned.append(item)

    if not cleaned:
        parser.error("Missing ping parameters. Use --help for instructions.")

    if args.last <= 0:
        parser.error("--last must be greater than zero.")

    if args.rttmin and args.rttmax and args.rttmin >= args.rttmax:
        parser.error("Invalid --rttmin and --rttmax values.")

    return cleaned


def run_ping(args: argparse.Namespace, ping_params: list[str]) -> int:
    pretty = PrettyPing(args)

    if args.terminal and pretty.columns <= 50:
        print("Warning: terminal width is too small.", file=sys.stderr)

    pretty.print_response_legend()

    if args.terminal and hasattr(signal, "SIGWINCH"):
        signal.signal(signal.SIGWINCH, pretty.handle_sigwinch)

    env = os.environ.copy()
    env["LC_ALL"] = "C"

    command = [args.pingbin, *ping_params]

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
    except FileNotFoundError:
        print(f"{os.path.basename(sys.argv[0])}: command not found: {args.pingbin}", file=sys.stderr)
        return 127

    try:
        assert process.stdout is not None
        for line in process.stdout:
            pretty.process_line(line)
    except KeyboardInterrupt:
        if process.poll() is None:
            try:
                process.send_signal(signal.SIGINT)
            except ProcessLookupError:
                pass
        return 130
    finally:
        if process.stdout is not None:
            process.stdout.close()

    return process.wait()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args, ping_params = parser.parse_known_args(argv)
    ping_params = validate_and_prepare_args(args, ping_params, parser)
    return run_ping(args, ping_params)


if __name__ == "__main__":
    raise SystemExit(main())
