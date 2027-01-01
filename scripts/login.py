"""Run locally in a private terminal with python -m scripts.login."""
import getpass
import logging
from pathlib import Path
import sys
import warnings
import webbrowser

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Config
from app.db import Database
from app.tesla_client import session


def main():
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("error", getpass.GetPassWarning)
    config = Config.from_env()
    with session(config, Database(config.database_url), interactive=True) as tesla:
        if not webbrowser.open(tesla.authorization_url()):
            raise SystemExit("Could not open the browser.")
        tesla.fetch_token(authorization_response=getpass.getpass("Callback URL (hidden): ").strip())
        if not tesla.authorized:
            raise SystemExit("Sign-in failed.")
    print("Sign-in complete.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Sign-in failed. Check configuration and retry locally.") from None
