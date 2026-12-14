"""Помощник тестов: настоящий сервер команды (team_server) на 127.0.0.1 со временной базой.
Нужен team_server/.venv (fastapi, uvicorn, argon2-cffi). Пароли тестовые, собраны из частей."""
import os
import socket
import subprocess
import sys
import tempfile
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.path.join(ROOT, "team_server")
SERVER_PY = os.path.join(SERVER_DIR, ".venv", "bin", "python")
ADMIN_LOGIN = "Lead"
ADMIN_PW = "-".join(("lead", "test", "pass", "42"))


def available():
    return os.path.exists(SERVER_PY)


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class LocalTeamServer:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="team_srv_")
        self.db = os.path.join(self.dir, "team.db")
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.proc = None

    def __enter__(self):
        env = dict(os.environ, TEAM_DB_PATH=self.db, PYTHONPATH=SERVER_DIR, TEAM_FX_FAKE="1.1")   # курс € без сети
        # админ создаётся напрямую в базе (как create-admin, но без ввода пароля с клавиатуры)
        subprocess.run([SERVER_PY, "-c",
                        "import sys; from server import auth; from server.db import connect, migrate; "
                        "c=connect(); migrate(c); auth.create_user(c, 'Lead', sys.argv[1], sys.argv[2], "
                        "role='admin', must_change=False)", ADMIN_LOGIN, ADMIN_PW],
                       env=env, cwd=SERVER_DIR, check=True)
        self.log = open(os.path.join(self.dir, "server.log"), "w")
        self.proc = subprocess.Popen([SERVER_PY, "-m", "uvicorn", "server.main:app_factory", "--factory",
                                      "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"],
                                     env=env, cwd=SERVER_DIR, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                if requests.get(self.url + "/health", timeout=1).ok:
                    return self
            except requests.RequestException:
                time.sleep(0.1)
        self.__exit__()
        raise RuntimeError("сервер команды не запустился")

    def __exit__(self, *exc):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.log.close()

    def server_log(self):
        with open(os.path.join(self.dir, "server.log"), encoding="utf-8", errors="replace") as f:
            return f.read()


if __name__ == "__main__":
    sys.exit(0)
