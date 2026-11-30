"""Test helper: a local git repo that stands in for the Azure Repos design-docs repo."""

import os
from pathlib import Path
import subprocess

ALLOW_LOCAL = {"FLOW_KIT_ALLOW_LOCAL_DESIGN_REPO": "1", "FLOW_KIT_GIT_TIMEOUT": "30"}
IDENTITY = (("user.name", "Designer"), ("user.email", "designer@example.com"), ("commit.gpgsign", "false"))


class DesignRepo:
    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        for key, value in IDENTITY:
            self.git("config", key, value)

    @property
    def url(self):
        return str(self.path)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, files, message="docs", remove=()):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        for name in remove:
            self.git("rm", "-q", name)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def move(self, old, new, message="move"):
        (self.path / new).parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", old, new)
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")


def env():
    return {**os.environ, **ALLOW_LOCAL}
