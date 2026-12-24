"""python -m dashboard serve | sync | backup | coach"""
import datetime as dt
import logging
import os
import sys

from . import settings as conf
from .store import Store
from .sync import Client, Syncer


def main(command):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = conf.load()
    if command == "serve":
        import uvicorn

        from .web import create
        uvicorn.run(create(settings), host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")), log_level="warning")
    elif command == "sync":
        store = Store(settings.database)
        Syncer(store, Client(settings.key, settings.athlete) if settings.key else None, settings.sync_hours).run()
        last = store.last()
        print(last["note"])
        sys.exit(not last["ok"])
    elif command == "backup":
        folder = settings.data / "backups"
        folder.mkdir(mode=0o700, exist_ok=True)
        target = folder / f"dashboard-{dt.datetime.now():%Y-%m-%d-%H%M%S}.sqlite3"
        Store(settings.database).backup(target)
        print(target)
    elif command == "coach":
        from . import coach
        print(coach.write(settings), end="")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "")
