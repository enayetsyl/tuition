from pathlib import Path
from .db import get_conn


def run_sql(path: Path):
    sql = path.read_text(encoding="utf-8")
    with get_conn() as conn:
        # Execute full migration in one go
        conn.execute(sql)


def main():
    migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
    files = sorted(migrations_dir.glob("*.sql"))
    if not files:
        print("No migrations found.")
        return
    for f in files:
        print(f"Applying {f.name}...")
        run_sql(f)
    print("Migrations applied.")


if __name__ == "__main__":
    main()
