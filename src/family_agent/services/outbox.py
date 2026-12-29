"""Inspect exhausted deliveries locally, without displaying their payloads."""

import argparse

from .storage import pool


def retry(db, event_id):
    return (
        db.execute(
            """UPDATE outbox SET attempts=0,available_at=now()
        WHERE id=%s AND attempts>=10 AND available_at<=now()""",
            (event_id,),
        ).rowcount
        == 1
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retry", metavar="EVENT_ID")
    args = parser.parse_args()
    with pool().connection() as db:
        if args.retry:
            if not retry(db, args.retry):
                parser.error("Нет завершённой ошибкой доставки с таким ID")
            return
        rows = db.execute("""SELECT id,target,action,attempts FROM outbox
            WHERE attempts>=10 AND available_at<=now() ORDER BY available_at""")
        for r in rows:
            print(r["id"], r["target"], r["action"], r["attempts"])


if __name__ == "__main__":
    main()
