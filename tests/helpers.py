from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io


def run_save_to_zotero_cli(module, monkeypatch, args: list[str]):
    monkeypatch.setattr(module.sys, "argv", ["save_to_zotero.py", *args])
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        exit_code = module.main()
    return exit_code, stdout.getvalue(), stderr.getvalue()

