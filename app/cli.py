"""Trusted local administration. Run with python -m app.cli."""

import argparse
from sqlalchemy import select
from .database import Session
from .models import User
from .services import record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["promote", "activate", "deactivate"])
    parser.add_argument("email")
    args = parser.parse_args()
    with Session.begin() as db:
        user = db.scalar(select(User).where(User.email == args.email.lower()).with_for_update())
        if not user:
            raise SystemExit("Register this account first")
        if args.operation == "promote":
            user.role = "admin"
        else:
            user.is_active = args.operation == "activate"
        record(db, user.id, "cli." + args.operation, user.id)
    print("Account updated")


if __name__ == "__main__":
    main()
