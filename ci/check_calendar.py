"""Exercise the pinned Ryan Tools allocator before building the specialist wheel."""

from datetime import UTC, datetime

from ci.auto_release import calendar_version


def main() -> None:
    current = "26.12.28.1"
    before = datetime(2026, 12, 30, 15, 59, tzinfo=UTC)
    midnight = before.replace(hour=16, minute=0)
    releases = ["26.12.30.68"]
    tags = ["v26.12.30.71", "unrelated"]
    cases: list[tuple[datetime, list[str], str]] = [
        (before, [], "26.12.30.69"),
        (before, tags, "26.12.30.72"),
        (midnight, tags, "26.12.31.1"),
    ]
    for moment, history, expected in cases:
        actual = calendar_version(current, releases, history, moment)
        if actual != expected:
            message = f"expected {expected}, got {actual}"
            raise ValueError(message)


if __name__ == "__main__":
    main()
