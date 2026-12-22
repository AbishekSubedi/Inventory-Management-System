"""Run with python -m scripts.create_admin from the project root."""
import argparse
import warnings
from getpass import GetPassWarning, getpass

import uvicorn

from app.config import Config
from app.dependencies import build_repository
from app.repositories.base import StorageError
from app.services.auth import bootstrap


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000, help="Local memory server port")
    args = parser.parse_args()
    config = Config.load()
    if config.database_backend == "memory":
        from app.main import create_app
        app = create_app(config)
        repo = app.state.repository
    else:
        repo = build_repository(config)
        print("Database:", repo.book.title)
    name = input("Full name: ")
    username = input("Username: ")
    email = input("Email (optional): ")
    print("Use 15–256 characters with at least six distinct characters.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        bootstrap(repo, name, username, email, getpass("Password: "), getpass("Confirm password: "))
    print("Administrator created.")
    if config.database_backend == "memory":
        print("Memory accounts and inventory disappear when this server stops.")
        uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    try:
        main()
    except (GetPassWarning, EOFError):
        raise SystemExit("An interactive terminal with hidden input is required.") from None
    except (StorageError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
