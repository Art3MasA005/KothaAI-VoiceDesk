"""Copy only the two public Supabase values into the local web environment.

Run from any directory: python scripts/configure_web.py. Never copies service keys.
Existing web/.env.local is preserved; edit it yourself to use a different backend.
"""

from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    target = ROOT / "web" / ".env.local"
    if target.exists():
        print("web/.env.local already exists; kept unchanged")
        return
    source = dotenv_values(ROOT / ".env")
    lines = []
    for key in ("SUPABASE_URL", "SUPABASE_ANON_KEY"):
        value = source.get(key) or ""
        if "\n" in value or "\r" in value:
            raise ValueError("Invalid public configuration")
        lines.append(f"NEXT_PUBLIC_{key}={value}")
    lines.append("BACKEND_URL=http://127.0.0.1:8010")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Created web/.env.local with public Supabase settings only")


if __name__ == "__main__":
    main()
