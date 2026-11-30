"""Identify every article newly exposed by the saved edition, including archive-only entries."""
import json
import os
from pathlib import Path
import time

from verify_live import SITE, read


def main():
    built = json.loads(Path("public/data/archive.json").read_text())
    try:
        deployed = json.loads(read(SITE + "data/archive.json?predeploy=" + str(time.time_ns())))
    except (OSError, ValueError) as exc:
        print(f"Current public archive unavailable ({type(exc).__name__}); checking all homepage stories after deployment")
        deployed = []
        built = json.loads(Path("public/data/articles.json").read_text())
    public_ids = {article["id"] for article in deployed}
    pending = sorted(article["id"] for article in built if article["id"] not in public_ids)
    print(f"Saved and awaiting public verification: {len(pending)} article(s)")
    with open(os.environ["GITHUB_ENV"], "a") as variables:
        variables.write("BRIEF_VERIFY_ARTICLE_IDS=" + " ".join(pending) + "\n")


if __name__ == "__main__":
    main()
