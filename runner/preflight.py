"""Check the next track's archive and provider without generating or publishing."""
import os

import verse_daily as verse
from provider_check import check_provider


def main() -> int:
    if verse.DRY:
        print(f"{verse.TRACK}: offline dry run, archive and provider checks skipped")
        return 0

    archive_ready = False
    try:
        archive = verse.open_archive(verse.ARCHIVE_REPO, verse.TRACK, verse.HF_TOKEN)
        history = ("new track" if archive.state is None
                   else f"{len(archive.state['runs'])} previous runs")
        print(f"archive: dataset content-write permission verified, {verse.TRACK}: {history}")
        archive_ready = True
    except verse.ArchiveError as error:
        print(f"::error::{error}")

    if verse.TRACK == "rules":
        print("rules: dialogue uses local rules; remote judging is disabled")
    else:
        for message in check_provider(verse.MODEL_URL, os.environ.get("MODEL_TOKEN", ""),
                                      verse.MODEL, verse.JUDGE_MODEL):
            print(message)
    return 0 if archive_ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
