"""Identify every article newly exposed by the saved edition, including archive-only entries."""
import json
import os
from pathlib import Path
import time

from verify_live import SITE, read
from release_state import operations


def main():
    built = json.loads(Path("public/data/archive.json").read_text())
    metadata = json.loads(Path("public/data/build.json").read_text())
    try:
        deployed = json.loads(read(SITE + "data/archive.json?predeploy=" + str(time.time_ns())))
        public_ids = {article["id"] for article in deployed}
    except (OSError, ValueError) as exc:
        print(f"Current public archive unavailable ({type(exc).__name__}); using the last verified archive receipt")
        state, _ = operations('releases')
        if not state.get('last_public_ids'):
            raise RuntimeError("Public archive is unavailable and no verified recovery baseline exists") from exc
        public_ids = set(state['last_public_ids'])
    saved_ids = {article["id"] for article in built}
    if not metadata.get('rollback'):
        holds_path = Path('data/publication-holds.json')
        holds = json.loads(holds_path.read_text()) if holds_path.exists() else {}
        disappeared = public_ids - saved_ids - set(holds)
        if disappeared:
            raise RuntimeError(f"Build would remove {len(disappeared)} already public archive records. Last edition preserved.")
    pending = sorted(saved_ids - public_ids)
    print(f"Saved and awaiting public verification: {len(pending)} article(s)")
    with open(os.environ["GITHUB_ENV"], "a") as variables:
        variables.write("BRIEF_VERIFY_ARTICLE_IDS=" + " ".join(pending) + "\n")


if __name__ == "__main__":
    main()
