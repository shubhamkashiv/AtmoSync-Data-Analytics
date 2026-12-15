"""Generate a separate ignored environment file for Superset data access."""

import secrets
from pathlib import Path


DATA_ENV = Path(__file__).resolve().parents[1] / ".superset.data.env"
DATA_USERNAME = "atmosync_superset_reader"


def main():
    contents = "\n".join(
        (
            "SUPERSET_DATA_USER={}".format(DATA_USERNAME),
            "SUPERSET_DATA_PASSWORD={}".format(secrets.token_urlsafe(36)),
            "",
        )
    )
    try:
        with DATA_ENV.open("x", encoding="utf-8") as environment_file:
            environment_file.write(contents)
    except FileExistsError as error:
        raise SystemExit(
            "Refusing to overwrite .superset.data.env; preserve the existing "
            "reader credentials or remove the file intentionally first."
        ) from error
    print("Created ignored .superset.data.env; generated values were not displayed.")


if __name__ == "__main__":
    main()
