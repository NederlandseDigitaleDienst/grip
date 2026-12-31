import json

import lint_api


def test_only_the_accepted_findings_pass() -> None:
    accepted = [{"code": code, "path": [], "message": "x"} for code in lint_api.ACCEPTED]
    other = {"code": "nlgov:paths-kebab-case", "path": ["paths"], "message": "not kebab-case"}
    assert lint_api.findings(json.dumps({"diagnostics": accepted})) == []
    assert lint_api.findings(json.dumps({"diagnostics": [*accepted, other]})) == [
        "nlgov:paths-kebab-case at ['paths']: not kebab-case"
    ]
