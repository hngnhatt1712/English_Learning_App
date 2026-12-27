"""Export the OpenAPI document of the backend to docs/api/openapi.json.

Usage (any folder; needs the packages in requirements.txt, but no database and no .env):
    python backend/scripts/export_openapi.py            compare with the file in the repository
    python backend/scripts/export_openapi.py --write    replace that file

Every setting that the application reads on import gets a fixed value first. Environment variables
win over .env, so the result is the same on every machine.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
SPEC_FILE = BACKEND.parent / "docs" / "api" / "openapi.json"
SETTINGS = {
    "APP_NAME": "Owla English API",  # becomes info.title
    "ENV": "production",
    "MEDIA_BASE_URL": "https://media.example.test/static/",
    # Placeholders. Nothing connects to this address or signs a token here.
    "DATABASE_URL": "postgresql+psycopg2://unused:unused@unused.invalid/unused",
    "JWT_SECRET_KEY": "unused",
    # These do not change the document, but a bad value in .env would stop the import.
    "DB_POOL_SIZE": "5",
    "DB_MAX_OVERFLOW": "10",
    "MAX_CONCURRENT_REQUESTS": "12",
    "MAX_CONCURRENT_PASSWORD_HASHES": "2",
    "LOGIN_ATTEMPTS_PER_MINUTE": "10",
    "AUTH_ATTEMPTS_PER_MINUTE_PER_IP": "60",
    "SRS_ALGORITHM": "fsrs",
}


def build() -> dict[str, Any]:
    os.environ.update(SETTINGS)
    sys.path.insert(0, str(BACKEND))
    from app.main import app

    return app.openapi()


def render(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def compare(label: str, stored: dict[str, Any], built: dict[str, Any]) -> list[str]:
    lines = []
    for name in sorted(stored.keys() | built.keys()):
        if name not in stored:
            lines.append(f"  added    {label} {name}")
        elif name not in built:
            lines.append(f"  removed  {label} {name}")
        elif render(stored[name]) != render(built[name]):
            lines.append(f"  changed  {label} {name}")
    return lines


def differences(stored: dict[str, Any], built: dict[str, Any]) -> list[str]:
    """Name every path, schema and remaining part of the document that is not the same."""
    def split(spec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        components = dict(spec.get("components", {}))
        schemas = components.pop("schemas", {})
        rest = {key: value for key, value in spec.items() if key not in ("paths", "components")}
        rest.update({f"components.{key}": value for key, value in components.items()})
        return spec.get("paths", {}), schemas, rest

    labels = ("path", "schema", "section")
    return [line for label, old, new in zip(labels, split(stored), split(built), strict=True)
            for line in compare(label, old, new)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the OpenAPI document")
    parser.add_argument("--write", action="store_true", help="Replace the file in the repository")
    write = parser.parse_args().write
    built = build()
    summary = f"{len(built['paths'])} paths, {len(built['components']['schemas'])} schemas"
    if write:
        content = render(built).encode("utf-8")
        SPEC_FILE.parent.mkdir(parents=True, exist_ok=True)
        SPEC_FILE.write_bytes(content)
        print(f"Wrote docs/api/openapi.json: {summary}, {len(content)} bytes")
        return 0
    try:
        # Not a byte comparison: Git may have changed the line endings.
        found = differences(json.loads(SPEC_FILE.read_text(encoding="utf-8")), built)
    except (OSError, ValueError, AttributeError) as exc:
        found = [f"  cannot read the file ({type(exc).__name__})"]
    if not found:
        print(f"docs/api/openapi.json is up to date: {summary}")
        return 0
    print("docs/api/openapi.json does not match the code:")
    print("\n".join(found))
    print("If the API change is intended, export the file again and commit it:")
    print("  python backend/scripts/export_openapi.py --write")
    return 1


if __name__ == "__main__":
    sys.exit(main())
