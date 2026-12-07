"""Operational commands.

python -m evidencehub.cli migrate           # alembic upgrade head
python -m evidencehub.cli seed              # demo orgs + users
python -m evidencehub.cli ingest-samples    # sample knowledge base -> demo org
python -m evidencehub.cli download-models   # pre-fetch embedding + reranker models
python -m evidencehub.cli eval [...]        # evaluation suite (see evidencehub.evaluation)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from evidencehub.config import get_settings
from evidencehub.logging_config import configure_logging


def migrate() -> None:
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    command.upgrade(cfg, "head")
    print("Database is at the latest migration.")


def download_models() -> None:
    from evidencehub.embeddings import get_embedder
    from evidencehub.retrieval.rerank import get_reranker

    embedder = get_embedder()
    embedder.embed_query("warm up")
    print(f"Embedding model ready: {embedder.name}")
    reranker = get_reranker()
    if reranker:
        reranker.score("warm up", ["warm up"])
        print(f"Reranker ready: {reranker.name}")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="evidencehub")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    sub.add_parser("seed")
    ingest = sub.add_parser("ingest-samples")
    ingest.add_argument("--org", default="brightpath-demo", help="organization slug")
    ingest.add_argument("--queue", action="store_true", help="enqueue instead of ingesting now")
    ingest.add_argument(
        "--skip-isolation-demo",
        action="store_true",
        help="don't add the Globex document used to demonstrate tenant isolation",
    )
    sub.add_parser("download-models")
    sub.add_parser("eval", add_help=False)

    if argv and argv[0] == "eval":
        from evidencehub.evaluation.__main__ import main as eval_main

        return eval_main(argv[1:])

    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=False)

    if args.command == "migrate":
        migrate()
    elif args.command == "seed":
        from evidencehub.seed import seed

        seed()
    elif args.command == "ingest-samples":
        from evidencehub.samples import SAMPLES_DIR, SampleDoc, ingest_samples_into_org
        from evidencehub.seed import ISOLATION_ORG_SLUG

        print(f"Ingesting sample documents into '{args.org}'...")
        ingest_samples_into_org(args.org, synchronous=not args.queue)
        if args.org == "brightpath-demo" and not args.skip_isolation_demo:
            print(f"Ingesting isolation-demo document into '{ISOLATION_ORG_SLUG}'...")
            ingest_samples_into_org(
                ISOLATION_ORG_SLUG,
                [
                    SampleDoc(
                        SAMPLES_DIR / "globex" / "globex-security-handbook.md",
                        "Globex Security Handbook",
                    )
                ],
                synchronous=not args.queue,
            )
    elif args.command == "download-models":
        download_models()
    return 0


if __name__ == "__main__":
    sys.exit(main())
