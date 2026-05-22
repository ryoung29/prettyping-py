# README: Prettyping Python

## Overview

**Prettyping Python** is a Python 3 rewrite of the original [`prettyping`](https://github.com/denilsonsa/prettyping) utility by Denilson Figueiredo de Sá. The original project wraps the standard `ping` tool and renders responses as compact, colorful terminal output for easier latency monitoring. ![6]

This Python version keeps the same general purpose: run `ping`, parse its output, and display a concise visual stream of latency results plus summary statistics.

## Requirements

- Python 3.13+
- Standard library only
- A system `ping` command available on `PATH`
- Optional: `ping6` if using IPv6 shortcut mode

## Quick Start

Run:

`python3 prettyping.py 9.9.9.9`

Example with a fixed ping count:

`python3 prettyping.py -c 10 9.9.9.9`

## Usage

`python3 prettyping.py [prettyping options] <standard ping options> <host>`

Most unrecognized arguments are passed directly to the system `ping` command.

## Command-Line Arguments

| Argument | Value | Default | Description |
|---|---:|---:|---|
| `-h`, `-help`, `--help` | None | None | Show help text and exit. |
| `-v`, `-version`, `--version` | None | None | Show the program version and exit. |
| `-color`, `--color` | None | Enabled | Enable ANSI color output. |
| `-nocolor`, `--nocolor` | None | Disabled | Disable ANSI color output. |
| `-multicolor`, `--multicolor` | None | Enabled | Enable multi-color latency blocks. Has no effect if color is disabled. |
| `-nomulticolor`, `--nomulticolor` | None | Disabled | Disable multi-color latency blocks. |
| `-unicode`, `--unicode` | None | Enabled | Enable Unicode graph characters. |
| `-nounicode`, `--nounicode` | None | Disabled | Use ASCII graph characters instead of Unicode. |
| `-legend`, `--legend` | None | Enabled | Show the latency legend before ping output. |
| `-nolegend`, `--nolegend` | None | Disabled | Hide the latency legend. |
| `-terminal`, `--terminal` | None | Auto | Force terminal-oriented live output. |
| `-noterminal`, `--noterminal` | None | Auto | Force non-terminal output mode. |
| `-last`, `--last` | Integer | `60` | Number of recent pings to include in rolling statistics. |
| `-columns`, `--columns` | Integer | Auto | Override detected terminal width. |
| `-lines`, `--lines` | Integer | Auto | Override detected terminal height. |
| `-rttmin`, `--rttmin` | Integer or `auto` | `auto` | Minimum RTT represented in the latency graph. |
| `-rttmax`, `--rttmax` | Integer or `auto` | `auto` | Maximum RTT represented in the latency graph. |
| `-pingbin`, `--pingbin` | Executable | `ping` | Use a custom ping executable. |
| `-6` | None | Disabled | Shortcut for using `ping6` as the ping executable. |
| `-awkbin`, `--awkbin` | Executable | `awk` | Accepted only for compatibility with the original utility; not used by the Python rewrite. |
| `-a` | None | Ignored | Accepted for compatibility. Audible ping is not implemented. |
| `-f` | None | Not allowed | Flood mode is rejected because it is not suitable for prettified output. |
| `-q` | None | Not allowed | Quiet mode is rejected because this utility depends on parsing ping responses. |
| `-R` | None | Not allowed | Record-route mode is rejected because it changes ping output format. |

## Examples

### Basic ping

`python3 prettyping.py 9.9.9.9`

### Disable color

`python3 prettyping.py --nocolor 9.9.9.9`

### Use ASCII output

`python3 prettyping.py --nounicode 9.9.9.9`

### Show only the last 20 results in rolling statistics

`python3 prettyping.py --last 20 9.9.9.9`

### Use IPv6 ping

`python3 prettyping.py -6 example.com`

### Use a custom ping binary

`python3 prettyping.py --pingbin /sbin/ping 9.9.9.9`

## Notes

- This tool depends on the format of your system’s `ping` output.
- Some operating systems may print different ping response formats.
- If the terminal is too narrow, output may wrap or render less cleanly.
- The `-v` flag is used for version output in this Python rewrite. If you need to pass verbose mode to the underlying `ping`, use a different version flag design or explicit passthrough handling.
