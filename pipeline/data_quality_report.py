"""Export sensor data-quality summaries as JSON reports."""

import json
from datetime import datetime, timezone
from pathlib import Path


class QualityReportExportError(Exception):
    """Raised when a data-quality report cannot be written."""


def export_quality_report(report, output_path, provenance=None):
    """Write a data-quality summary and generation timestamp to a JSON file.

    Returns the output path. Raises ``QualityReportExportError`` if the output
    directory cannot be created or the file cannot be written.
    """
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": report,
    }
    if provenance is not None:
        if not isinstance(provenance, dict):
            raise TypeError("provenance must be a dictionary.")
        payload["provenance"] = provenance
    contents = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    output_path = Path(output_path)

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(contents, encoding="utf-8")
    except OSError:
        raise QualityReportExportError(
            "Unable to write the data-quality report."
        ) from None

    return output_path
