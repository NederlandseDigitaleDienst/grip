"""Check the description of the API against the Dutch API Design Rules.

The rules come with don-checker, the checker of developer.overheid.nl, at the version in the lock file of npm.
Nothing is fetched. Every error and warning fails, except the ones that are accepted below.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from grip.app import create_app
from grip.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "frontend" / "node_modules" / ".bin" / "don-checker"
RULES = "2.2.0"
ACCEPTED = {
    # OpenAPI 3.1 is what FastAPI describes. It is not on the "comply or explain" list yet, 3.0 is.
    "oas3_1-warning",
    # Grip has no public address for its maintainers yet, and an invented one would help nobody.
    "nlgov:info-contact-fields-exist",
    # The server URL is relative, so it follows the host that serves the description.
    "nlgov:servers-use-https",
}


def description() -> str:
    # Nothing connects: the routes are only described.
    nowhere = Settings(
        database_url="postgresql://127.0.0.1:1/x",
        regelhet_url="http://127.0.0.1:1",
        instance_id="ontvanger",
        instance_name="Ontvanger",
        granter_id="verstrekker",
        granter_name="Verstrekker",
    )
    example = nowhere.model_copy(update={"example_instance": True})
    return json.dumps(create_app(example).openapi())


def findings(report: str) -> list[str]:
    found = json.loads(report)["diagnostics"]
    return [
        f"{entry['code']} at {entry['path']}: {entry['message']}" for entry in found if entry["code"] not in ACCEPTED
    ]


def main() -> int:
    if not CHECKER.exists():
        print("don-checker is not installed. Run `npm ci` in frontend/.", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as directory:
        document = Path(directory) / "openapi.json"
        document.write_text(description())
        command = [str(CHECKER), "validate", "--standard", "adr", "--version", RULES, "--format", "json"]
        result = subprocess.run([*command, "--input", str(document)], capture_output=True, text=True, check=False)
    # Exit code 1 with a report means findings. Without a report, the checker itself failed.
    try:
        wrong = findings(result.stdout)
    except ValueError, KeyError:
        print(result.stdout, result.stderr, file=sys.stderr)
        return 1
    for line in wrong:
        print(line, file=sys.stderr)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
