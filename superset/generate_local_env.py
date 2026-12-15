"""Generate ignored local Superset credentials without printing their values."""

import secrets
from pathlib import Path


LOCAL_ENV = Path(__file__).resolve().parents[1] / ".superset.local.env"


def main():
    contents = "\n".join(
        (
            "SUPERSET_SECRET_KEY={}".format(secrets.token_urlsafe(64)),
            "SUPERSET_ADMIN_USERNAME=atmosync-admin",
            "SUPERSET_ADMIN_PASSWORD={}".format(secrets.token_urlsafe(36)),
            "SUPERSET_ADMIN_EMAIL=atmosync-admin@localhost",
            "",
        )
    )
    try:
        with LOCAL_ENV.open("x", encoding="utf-8") as environment_file:
            environment_file.write(contents)
    except FileExistsError as error:
        raise SystemExit(
            "Refusing to overwrite .superset.local.env; keep the existing "
            "credentials or remove the file intentionally first."
        ) from error
    print("Created ignored .superset.local.env; generated values were not displayed.")


if __name__ == "__main__":
    main()
