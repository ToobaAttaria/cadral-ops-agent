import argparse
import logging
import time

from sqlalchemy.exc import SQLAlchemyError

from backend.config import settings
from backend.db.database import initialize_database
from backend.outbox import OutboxStorageError, run_outbox_once


LOGGER = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deliver queued Cadral work.")
    parser.add_argument("--loop", action="store_true", help="Run continuously.")
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=settings.outbox_worker_interval_seconds,
        help="Delay between batches when --loop is enabled.",
    )
    args = parser.parse_args(argv)
    if args.interval_seconds < 1:
        parser.error("--interval-seconds must be at least 1")
    try:
        initialize_database()
    except SQLAlchemyError as error:
        LOGGER.error("Database initialization failed (%s).", type(error).__name__)
        return 1

    while True:
        try:
            summary = run_outbox_once()
        except OutboxStorageError as error:
            LOGGER.error("%s", error)
            if not args.loop:
                return 1
            time.sleep(args.interval_seconds)
            continue
        print(
            "Outbox: "
            f"{summary['processed']} processed, {summary['sent']} sent, "
            f"{summary['pending']} pending, {summary['failed']} failed."
        )
        if not args.loop:
            return 0
        time.sleep(args.interval_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
