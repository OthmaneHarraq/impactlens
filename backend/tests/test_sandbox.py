from pathlib import Path

import pytest

from backend import sandbox
from backend.tests.conftest import SAMPLE

DATA = SAMPLE / "youth_tutoring.csv"


@pytest.fixture()
def out(tmp_path):
    return tmp_path / "out"


def test_runs_pandas_code_with_df_preloaded(out):
    r = sandbox.run_code("print(len(df))\nprint(df['sessions_attended'].max())", DATA, out)
    assert r.ok, r.error
    assert r.stdout.splitlines()[0] == "300"


def test_saves_figures_as_png(out):
    r = sandbox.run_code("df['grade'].value_counts().plot.bar(title='Grades')", DATA, out, save_figures=True)
    assert r.ok, r.error
    assert len(r.files) == 1 and r.files[0].endswith(".png") and Path(r.files[0]).exists()


@pytest.mark.parametrize("code, fragment", [
    ("import os", "import of 'os'"),
    ("import subprocess", "import of 'subprocess'"),
    ("from socket import socket", "import from 'socket'"),
    ("import requests", "import of 'requests'"),
    ("eval('1+1')", "'eval'"),
    ("exec('x=1')", "'exec'"),
    ("__import__('os')", "'__import__'"),
    ("().__class__.__bases__[0].__subclasses__()", "'__class__'"),
    ("pd.io.common.os.system('dir')", "'os'"),
    ("open('C:/Windows/win.ini').read()", "points outside"),
    ("open('../secret.txt')", "points outside"),
])
def test_static_check_blocks_dangerous_code(code, fragment, out):
    r = sandbox.run_code(code, DATA, out)
    assert not r.ok
    assert any(fragment in b for b in r.blocked), r.blocked


def test_runtime_guard_blocks_open_outside_workdir(out):
    # The path is built at run time, so the static check can't see it.
    code = "p = 'C' + ':' + chr(92) + 'Windows' + chr(92) + 'win.ini'\nprint(open(p).read()[:10])"
    r = sandbox.run_code(code, DATA, out)
    assert not r.ok
    assert "PermissionError" in r.error


def test_writing_inside_workdir_is_allowed(out):
    r = sandbox.run_code("open('summary.txt','w').write('ok')\nprint(open('summary.txt').read())", DATA, out)
    assert r.ok and r.stdout == "ok"


def test_timeout(out):
    r = sandbox.run_code("while True:\n    pass", DATA, out, timeout=3)
    assert not r.ok and "Timed out" in r.error


def test_long_output_is_truncated(out):
    r = sandbox.run_code("print('x' * 50000)", DATA, out)
    assert r.ok and "output truncated" in r.stdout and len(r.stdout) < 7000


def test_errors_are_reported_not_raised(out):
    r = sandbox.run_code("x = 1\nprint(df['no_such_column'])", DATA, out)
    assert not r.ok and "KeyError" in r.error
    assert "line 2 of the analysis code" in r.error   # line number in the LLM's own code
    assert "impactlens_run_" not in r.error           # temp path hidden


def test_child_environment_has_no_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "should-not-leak")
    env = sandbox._safe_env(str(tmp_path))
    assert "GOOGLE_API_KEY" not in env
    assert env["MPLBACKEND"] == "Agg"
