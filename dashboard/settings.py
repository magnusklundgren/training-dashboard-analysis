"""Settings from the environment, and goals and limits from config.json."""
import json
import os
import pathlib
import secrets
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _credentials():
    key, athlete = os.getenv("INTERVALS_API_KEY"), os.getenv("INTERVALS_ATHLETE_ID")
    if not (key and athlete):  # on the laptop the key already exists in the Claude Desktop config
        try:
            path = pathlib.Path.home() / ".config/Claude/claude_desktop_config.json"
            env = json.loads(path.read_text())["mcpServers"]["Intervals"]["env"]
            key, athlete = env["API_KEY"], env["ATHLETE_ID"]
        except (OSError, KeyError, ValueError):
            return None, None
    return key, athlete if athlete.startswith("i") else "i" + athlete


@dataclass
class Settings:
    data: pathlib.Path
    password: str
    key: str | None
    athlete: str | None
    config: dict
    sync_hours: float = 3
    secure_cookie: bool = False
    live: bool = True  # tests turn this off to use the last synced day as today

    @property
    def database(self):
        return self.data / "dashboard.sqlite3"

    @property
    def coach_log(self):
        path = os.getenv("COACH_LOG")
        return pathlib.Path(path) if path else pathlib.Path(self.config["coaching_dir"]).expanduser() / "log.md"

    def cookie_secret(self):
        """Made once and kept with the data, so a restart does not log anyone out."""
        path = self.data / "cookie-secret"
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_hex(32))
        # The password is part of the key, so changing it ends every session.
        return path.read_text() + self.password


def load():
    data = pathlib.Path(os.getenv("DATA_DIR") or ROOT / "data")
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    key, athlete = _credentials()
    config = json.loads(pathlib.Path(os.getenv("CONFIG_FILE") or ROOT / "config.json").read_text())
    return Settings(data, os.getenv("DASHBOARD_PASSWORD", ""), key, athlete, config,
                    float(os.getenv("SYNC_HOURS") or 3), os.getenv("SECURE_COOKIE") == "1")
