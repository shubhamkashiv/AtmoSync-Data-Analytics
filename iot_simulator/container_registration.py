"""Register demo containers with the AtmoSync FastAPI backend."""

import json
import os
import sys
from dataclasses import dataclass
from json import JSONDecodeError
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .container_metadata import (
    CONTAINER_REGISTRATION_REQUIRED_FIELDS,
    DEMO_CONTAINER_METADATA,
)


API_BASE_URL_ENV = "ATMOSYNC_API_BASE_URL"
API_KEY_ENV = "ATMOSYNC_API_KEY"
REGISTRATION_PATH = "/api/v1/containers"
REGISTRATION_LOOKUP_PATH = "/api/v1/containers/{}/registration"
REQUEST_TIMEOUT_SECONDS = 10
DUPLICATE_DETAIL = "Container already exists."


class ContainerRegistrationError(RuntimeError):
    """Raised when a container cannot be registered safely."""


@dataclass(frozen=True)
class RegistrationResult:
    container_id: str
    succeeded: bool
    message: str


def _validate_api_base_url(api_base_url):
    if not isinstance(api_base_url, str) or not api_base_url.strip():
        raise ContainerRegistrationError(
            "The API base URL must be set in {}.".format(API_BASE_URL_ENV)
        )

    api_base_url = api_base_url.strip()
    try:
        parsed_url = urlsplit(api_base_url)
        valid_url = (
            parsed_url.scheme in ("http", "https")
            and bool(parsed_url.hostname)
            and parsed_url.username is None
            and parsed_url.password is None
            and not parsed_url.query
            and not parsed_url.fragment
        )
    except ValueError:
        valid_url = False

    if not valid_url:
        raise ContainerRegistrationError(
            "{} must be an HTTP(S) base URL without embedded credentials."
            .format(API_BASE_URL_ENV)
        )
    return api_base_url.rstrip("/")


def read_environment():
    api_base_url = os.environ.get(API_BASE_URL_ENV, "").strip()
    api_key = os.environ.get(API_KEY_ENV, "").strip()
    if not api_base_url:
        raise ContainerRegistrationError(
            "Missing required environment variable {}.".format(API_BASE_URL_ENV)
        )
    if not api_key:
        raise ContainerRegistrationError(
            "Missing required environment variable {}.".format(API_KEY_ENV)
        )
    return _validate_api_base_url(api_base_url), api_key


def _validate_metadata(metadata):
    if not isinstance(metadata, dict):
        raise ContainerRegistrationError("Container metadata must be an object.")

    missing_fields = set(CONTAINER_REGISTRATION_REQUIRED_FIELDS).difference(
        metadata
    )
    extra_fields = set(metadata).difference(
        CONTAINER_REGISTRATION_REQUIRED_FIELDS
    )
    if missing_fields or extra_fields:
        problems = []
        if missing_fields:
            problems.append(
                "missing fields: " + ", ".join(sorted(missing_fields))
            )
        if extra_fields:
            problems.append("unexpected fields: " + ", ".join(sorted(extra_fields)))
        raise ContainerRegistrationError(
            "Invalid container metadata (" + "; ".join(problems) + ")."
        )


def _is_duplicate_registration(error):
    try:
        response = json.loads(error.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, JSONDecodeError):
        return False
    return (
        isinstance(response, dict)
        and response.get("detail") == DUPLICATE_DETAIL
    )


def _registration_matches(response_data, metadata):
    return (
        isinstance(response_data, dict)
        and all(
            response_data.get(field) == metadata[field]
            for field in CONTAINER_REGISTRATION_REQUIRED_FIELDS
        )
    )


def verify_registered_container(metadata, api_base_url, api_key):
    """Return whether the backend confirms every stored registration field."""
    _validate_metadata(metadata)
    if not isinstance(api_key, str) or not api_key.strip():
        raise ContainerRegistrationError("The API key is required.")

    api_base_url = _validate_api_base_url(api_base_url)
    endpoint = api_base_url + REGISTRATION_LOOKUP_PATH.format(
        metadata["container_id"]
    )
    request = Request(
        endpoint,
        headers={
            "Authorization": "Bearer " + api_key.strip(),
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise ContainerRegistrationError(
                    "Backend returned HTTP {} while verifying registration."
                    .format(response.status)
                )
            response_body = response.read()
    except HTTPError as error:
        raise ContainerRegistrationError(
            "Backend returned HTTP {} while verifying registration."
            .format(error.code)
        ) from None
    except (URLError, TimeoutError, OSError):
        raise ContainerRegistrationError(
            "Could not reach the backend while verifying registration."
        ) from None

    try:
        response_data = json.loads(response_body.decode("utf-8"))
    except (UnicodeDecodeError, JSONDecodeError):
        raise ContainerRegistrationError(
            "Backend returned an invalid registration verification response."
        ) from None
    return _registration_matches(response_data, metadata)


def register_container(metadata, api_base_url, api_key):
    """Register one container; raise a sanitized error for non-success responses."""
    _validate_metadata(metadata)
    if not isinstance(api_key, str) or not api_key.strip():
        raise ContainerRegistrationError("The API key is required.")

    api_base_url = _validate_api_base_url(api_base_url)
    endpoint = api_base_url + REGISTRATION_PATH
    request = Request(
        endpoint,
        data=json.dumps(metadata).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + api_key.strip(),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            if response.status != 201:
                raise ContainerRegistrationError(
                    "Backend returned HTTP {}.".format(response.status)
                )
            response_body = response.read()
    except HTTPError as error:
        if error.code == 409 and _is_duplicate_registration(error):
            if verify_registered_container(metadata, api_base_url, api_key):
                return
            raise ContainerRegistrationError(
                "Container already exists, but its stored metadata does not "
                "match the demo registration."
            ) from None
        raise ContainerRegistrationError(
            "Backend returned HTTP {}.".format(error.code)
        ) from None
    except (URLError, TimeoutError, OSError):
        raise ContainerRegistrationError(
            "Could not reach the backend while registering the container."
        ) from None

    try:
        response_data = json.loads(response_body.decode("utf-8"))
    except (UnicodeDecodeError, JSONDecodeError):
        raise ContainerRegistrationError(
            "Backend returned an invalid registration response."
        ) from None

    if (
        not isinstance(response_data, dict)
        or response_data.get("container_id") != metadata["container_id"]
        or response_data.get("product") != metadata["product"]
    ):
        raise ContainerRegistrationError(
            "Backend returned an unexpected registration response."
        )


def register_demo_containers(api_base_url, api_key):
    """Attempt registration for every existing demo container."""
    results = []
    for container_id, metadata in DEMO_CONTAINER_METADATA.items():
        try:
            register_container(metadata, api_base_url, api_key)
        except ContainerRegistrationError as error:
            results.append(
                RegistrationResult(container_id, False, str(error))
            )
        else:
            results.append(
                RegistrationResult(container_id, True, "registered")
            )
    return results


def verify_demo_containers(api_base_url, api_key):
    """Verify all simulator containers against persisted backend metadata."""
    results = []
    for container_id, metadata in DEMO_CONTAINER_METADATA.items():
        try:
            verified = verify_registered_container(
                metadata,
                api_base_url,
                api_key,
            )
        except ContainerRegistrationError as error:
            results.append(RegistrationResult(container_id, False, str(error)))
        else:
            results.append(
                RegistrationResult(
                    container_id,
                    verified,
                    (
                        "registered metadata verified"
                        if verified
                        else "stored metadata does not match the demo registration"
                    ),
                )
            )
    return results


def main():
    try:
        api_base_url, api_key = read_environment()
    except ContainerRegistrationError as error:
        print("Configuration error: {}".format(error), file=sys.stderr)
        return 1

    results = register_demo_containers(api_base_url, api_key)
    for result in results:
        if result.succeeded:
            print("Registered {} successfully.".format(result.container_id))
        else:
            print(
                "Failed to register {}: {}".format(
                    result.container_id,
                    result.message,
                ),
                file=sys.stderr,
            )
    return 0 if all(result.succeeded for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
