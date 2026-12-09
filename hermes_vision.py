#!/usr/bin/env python3
"""Hermes-Vision-Forge entry point: local uncensored vision (Qwen3.5-9B /
Qwen3-VL-8B Aggressive GGUF on a bundled llama.cpp server) for Hermes Agent and any
MCP- or shell-capable AI tool. Stdlib only, Python 3.10+, Windows-first.

    python hermes_vision.py install      # everything, end to end
    python hermes_vision.py describe IMG # frank description from any shell
    python hermes_vision.py mcp          # stdio MCP server for AI clients
    python hermes_vision.py doctor       # what is wrong and how to fix it

Run with --help for every command. The code lives in hvforge/.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hvforge.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
