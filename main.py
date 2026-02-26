from __future__ import annotations

from pathlib import Path

from app import TimeTrackerApp


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    db_path = base_dir / "data" / "time_tracker.db"
    app = TimeTrackerApp(db_path)
    app.mainloop()


if __name__ == "__main__":
    main()

