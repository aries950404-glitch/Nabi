"""Create the classroom Compose credentials once without printing their values."""

import os
from pathlib import Path
import secrets
import subprocess

from dotenv import dotenv_values


root = Path(__file__).resolve().parents[1]
target = root / ".env.compose"
required = (
    "CLOUDFLARE_TUNNEL_TOKEN",
    "R2_ACCOUNT_ID",
    "R2_BUCKET_NAME",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
)


def main():
    if target.exists():
        print("保留既有 .env.compose。")
        return

    volumes = subprocess.check_output(["docker", "volume", "ls", "--format", "{{.Name}}"], text=True)
    if {"smile-journey_postgres-data", "smile-journey_redis-data"} & set(volumes.splitlines()):
        raise SystemExit("已有課堂資料 volume，請先找回原本的 .env.compose。")

    source = dotenv_values(root / ".env")
    missing = [name for name in required if not source.get(name)]
    if missing:
        raise SystemExit("現有 .env 缺少 " + ", ".join(missing))

    password = secrets.token_urlsafe(48)
    values = {name: source[name] for name in required}
    values.update(
        RESEND_API_KEY=source.get("RESEND_API_KEY") or "",
        DJANGO_SECRET_KEY=secrets.token_urlsafe(64),
        DJANGO_PUBLIC_HOST="smile.nabii.stream",
        POSTGRES_USER="smile",
        POSTGRES_DB="smile",
        POSTGRES_PASSWORD=password,
        DATABASE_URL=f"postgresql://smile:{password}@postgres:5432/smile",
        REDIS_PASSWORD=secrets.token_urlsafe(48),
    )
    if any(any(character in value for character in "'\r\n\\") for value in values.values()):
        raise SystemExit("來源設定包含無法安全轉寫的引號、反斜線或換行。")

    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as output:
        for name, value in values.items():
            output.write(f"{name}='{value}'\n")
    print("已建立 .env.compose。")


if __name__ == "__main__":
    main()
