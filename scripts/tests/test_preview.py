import json
import socket
import subprocess
from pathlib import Path
from typing import Any

import pytest

import preview


def pull_request(fork: bool, state: str = "OPEN") -> dict[str, Any]:
    return {"state": state, "isCrossRepository": fork, "headRefOid": "a" * 40}


def test_a_fork_needs_the_commit_that_was_read() -> None:
    with pytest.raises(preview.PreviewError):
        preview.check_trust(pull_request(fork=True), None)
    with pytest.raises(preview.PreviewError):
        preview.check_trust(pull_request(fork=True), "b" * 40)
    preview.check_trust(pull_request(fork=True), "a" * 40)


def test_a_closed_pull_request_gets_no_preview() -> None:
    with pytest.raises(preview.PreviewError):
        preview.check_trust(pull_request(fork=False, state="MERGED"), None)


def test_served_and_bound_ports_are_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    first = preview.PORTS[1]
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        bound = other.getsockname()[1]
        monkeypatch.setattr(preview, "PORTS", [first, bound, first + 1])
        assert preview.choose_port(0, {first}) == first + 1


def served(target: str, *extra: str) -> dict[str, Any]:
    handlers = {path: {"Proxy": target} for path in ["/", *extra]}
    return {"TCP": {"9400": {"HTTPS": True}}, "Web": {"host.example:9400": {"Handlers": handlers}}}


def test_only_our_own_port_counts_as_ours() -> None:
    assert preview.is_ours(served("http://127.0.0.1:9400"), 9400)
    assert not preview.is_ours(served("http://127.0.0.1:8080"), 9400)
    assert not preview.is_ours(served("http://127.0.0.1:9400", "/other"), 9400)
    assert not preview.is_ours({}, 9400)


def test_stop_leaves_a_port_of_someone_else(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(preview, "STATE", tmp_path)
    monkeypatch.setattr(preview, "serve_status", lambda: served("http://127.0.0.1:8080"))
    monkeypatch.setattr(preview, "tailnet_host", lambda: "host.example")
    monkeypatch.setattr(preview, "tailscale", lambda *args: calls.append(args))
    monkeypatch.setattr(preview, "compose", lambda *args: None)
    monkeypatch.setattr(preview, "remove_image", lambda image: None)
    preview.state_file(1).write_text('{"port": 9400, "sha": "a", "image": "i"}')
    preview.stop(1)
    assert calls == []


def write_npm(path: Path, packages: dict[str, Any], version: int = 3, spec: str = "^1.0.0") -> None:
    lock = {"lockfileVersion": version, "packages": packages}
    (path / "frontend" / "package-lock.json").write_text(json.dumps(lock))
    (path / "frontend" / "package.json").write_text(json.dumps({"dependencies": {"a": spec}}))


def lockfiles(path: Path, npm: str, pypi: str) -> Path:
    (path / "frontend").mkdir()
    (path / "backend").mkdir()
    write_npm(path, {"": {"name": "x"}, "node_modules/a": {"resolved": npm}})
    source = 'source = { registry = "https://pypi.org/simple" }'
    lock = f'[[package]]\nname = "a"\n{source}\nsdist = {{ url = "{pypi}" }}\n'
    (path / "backend" / "uv.lock").write_text(lock)
    return path


NPM = "https://registry.npmjs.org/a/-/a-1.tgz"
PYPI = "https://files.pythonhosted.org/packages/a.tar.gz"


def test_public_registries_pass(tmp_path: Path) -> None:
    preview.check_lockfiles(lockfiles(tmp_path, NPM, PYPI))


@pytest.mark.parametrize(
    ("npm", "pypi"),
    [("http://host.containers.internal/a.tgz", PYPI), (NPM, "http://127.0.0.1/a.tar.gz")],
)
def test_other_addresses_are_refused(tmp_path: Path, npm: str, pypi: str) -> None:
    with pytest.raises(preview.PreviewError):
        preview.check_lockfiles(lockfiles(tmp_path, npm, pypi))


@pytest.mark.parametrize(
    ("packages", "version", "spec"),
    [
        ({"node_modules/a": {}}, 3, "^1.0.0"),
        ({}, 1, "^1.0.0"),
        ({"node_modules/a": {"inBundle": True, "resolved": "http://127.0.0.1/a.tgz"}}, 3, "^1.0.0"),
        ({"node_modules/a": {"resolved": NPM}}, 3, "http://host.containers.internal/a.tgz"),
        ({"node_modules/a": {"resolved": NPM}}, 3, "someone/a"),
    ],
)
def test_what_the_check_cannot_vouch_for_is_refused(
    tmp_path: Path, packages: dict[str, Any], version: int, spec: str
) -> None:
    lockfiles(tmp_path, NPM, PYPI)
    write_npm(tmp_path, packages, version, spec)
    with pytest.raises(preview.PreviewError):
        preview.check_lockfiles(tmp_path)


def test_overrides_are_refused(tmp_path: Path) -> None:
    lockfiles(tmp_path, NPM, PYPI)
    manifest = {"overrides": {"a": "http://127.0.0.1/a.tgz"}}
    (tmp_path / "frontend" / "package.json").write_text(json.dumps(manifest))
    with pytest.raises(preview.PreviewError):
        preview.check_lockfiles(tmp_path)


def test_a_package_with_its_own_lockfile_is_refused(tmp_path: Path) -> None:
    lockfiles(tmp_path, NPM, PYPI)
    write_npm(tmp_path, {"node_modules/a": {"resolved": NPM, "hasShrinkwrap": True}})
    with pytest.raises(preview.PreviewError):
        preview.check_lockfiles(tmp_path)


def test_one_broken_pull_request_does_not_stop_the_others(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    listed = [{"number": n, "headRefOid": "a", "isCrossRepository": False} for n in (1, 2)]
    started: list[int] = []

    def start(number: int) -> None:
        started.append(number)
        if number == 1:
            raise FileNotFoundError("package-lock.json")

    monkeypatch.setattr(preview, "STATE", tmp_path)
    monkeypatch.setattr(preview, "run", lambda *args: json.dumps(listed))
    monkeypatch.setattr(preview, "start", start)
    with pytest.raises(preview.PreviewError):
        preview.sync()
    assert started == [1, 2]


def test_a_port_taken_during_the_start_is_left_alone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    statuses = iter([{}, served("http://127.0.0.1:8080")])
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(preview, "STATE", tmp_path)
    monkeypatch.setattr(preview, "run", lambda *args: json.dumps(pull_request(fork=False)))
    monkeypatch.setattr(preview, "build", lambda number, sha: "image")
    monkeypatch.setattr(preview, "choose_port", lambda number, taken: 9400)
    monkeypatch.setattr(preview, "serve_status", lambda: next(statuses, served("http://127.0.0.1:8080")))
    monkeypatch.setattr(preview, "tailnet_host", lambda: "host.example")
    monkeypatch.setattr(preview, "tailscale", lambda *args: calls.append(args))
    monkeypatch.setattr(preview, "compose", lambda *args: None)
    monkeypatch.setattr(preview, "wait_until_healthy", lambda port: None)
    monkeypatch.setattr(preview, "remove_image", lambda image: None)
    with pytest.raises(preview.PreviewError):
        preview.start(1)
    assert calls == []
    assert not preview.state_file(1).exists()


class FakeTailscale:
    """A Tailscale CLI in the given backend state, or one that is not there. It never runs the real one."""

    def __init__(self, state: str | None = "Running", on_serve: str = "serve", entry: bool = False) -> None:
        self.state, self.on_serve, self.entry = state, on_serve, entry
        self.host = "host.example"
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
        if self.state is None:
            raise preview.TailscaleUnavailableError("Tailscale is not installed.")
        self.calls.append(args)
        if args[0] == "status":
            return json.dumps({"BackendState": self.state, "Self": {"DNSName": f"{self.host}."}})
        if args[:2] == ("serve", "status"):
            return json.dumps(served("http://127.0.0.1:9400") if self.entry else {})
        if args[-1] == "off":
            self.entry = False
        elif self.on_serve == "serve":
            self.entry = True
        elif self.on_serve == "fail":
            raise preview.TailscaleUnavailableError("`tailscale serve` failed.")
        elif self.on_serve == "drop":
            self.state = "Stopped"
        return ""

    def changes(self) -> list[tuple[str, ...]]:
        return [args for args in self.calls if args[0] == "serve" and args[1] != "status"]


def stub_containers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[tuple[Any, ...]]:
    composed: list[tuple[Any, ...]] = []
    monkeypatch.setattr(preview, "STATE", tmp_path)
    monkeypatch.setattr(preview, "compose", lambda *args: composed.append(args))
    monkeypatch.setattr(preview, "remove_image", lambda image: None)
    monkeypatch.setattr(preview, "wait_until_healthy", lambda port: None)
    monkeypatch.setattr(preview, "build", lambda number, sha: "image")
    monkeypatch.setattr(preview, "choose_port", lambda number, taken: 9400)
    monkeypatch.setattr(preview, "run", lambda *args: json.dumps(pull_request(fork=False)))
    return composed


@pytest.mark.parametrize("state", [None, "Stopped", "NeedsLogin"])
def test_without_tailscale_a_preview_lives_on_localhost(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], state: str | None
) -> None:
    composed = stub_containers(monkeypatch, tmp_path)
    fake = FakeTailscale(state)
    monkeypatch.setattr(preview, "tailscale", fake)
    preview.start(1)
    preview.show()
    preview.stop(1)
    output = capsys.readouterr().out
    assert "http://127.0.0.1:9400/" in output and "https://" not in output
    assert fake.changes() == []
    assert [args[-1] for args in composed] == ["--force-recreate", "--volumes"]
    assert not preview.state_file(1).exists()


def test_with_tailscale_a_preview_is_served_and_recorded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stub_containers(monkeypatch, tmp_path)
    fake = FakeTailscale()
    monkeypatch.setattr(preview, "tailscale", fake)
    preview.start(1)
    assert fake.changes() == [("serve", "--bg", "--https=9400", "http://127.0.0.1:9400")]
    saved = json.loads(preview.state_file(1).read_text())
    assert saved["served"] and saved["host"] == "host.example"
    assert "http://127.0.0.1:9400/  https://host.example:9400/" in capsys.readouterr().out


@pytest.mark.parametrize("state", [None, "Stopped"])
@pytest.mark.parametrize("recorded", [{"served": True}, {}])
def test_a_served_preview_is_left_as_it_is_without_tailscale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, state: str | None, recorded: dict[str, bool]
) -> None:
    composed = stub_containers(monkeypatch, tmp_path)
    monkeypatch.setattr(preview, "tailscale", FakeTailscale(state))
    saved = json.dumps({"port": 9400, "sha": "b", "image": "old"} | recorded)
    preview.state_file(1).write_text(saved)
    for action in (preview.stop, preview.start):
        with pytest.raises(preview.PreviewError, match="Nothing was changed"):
            action(1)
    assert composed == []
    assert preview.state_file(1).read_text() == saved


def test_a_failing_tailscale_is_not_taken_for_an_absent_serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def broken(*command: str, timeout: float) -> str:
        raise subprocess.CalledProcessError(1, command)

    composed = stub_containers(monkeypatch, tmp_path)
    monkeypatch.setattr(preview.shutil, "which", lambda name: "/usr/bin/tailscale")
    monkeypatch.setattr(preview, "run", broken)
    preview.state_file(1).write_text('{"port": 9400, "sha": "a", "image": "i", "served": true}')
    with pytest.raises(preview.PreviewError, match="Nothing was changed"):
        preview.stop(1)
    assert composed == []
    assert preview.state_file(1).exists()


SAVED = {"port": 9400, "sha": "b", "image": "old", "served": True, "host": "host.example"}


def saved_state() -> dict[str, Any]:
    return json.loads(preview.state_file(1).read_text())


def test_a_preview_served_by_another_account_is_left_as_it_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    composed = stub_containers(monkeypatch, tmp_path)
    fake = FakeTailscale()
    fake.host = "other.example"
    monkeypatch.setattr(preview, "tailscale", fake)
    preview.write_state(1, SAVED)
    for action in (preview.stop, preview.start):
        with pytest.raises(preview.PreviewError, match=r"host\.example and Tailscale is now other\.example"):
            action(1)
    assert composed == [] and fake.changes() == []
    assert saved_state() == SAVED


@pytest.mark.parametrize("on_serve", ["fail", "nothing"])
def test_a_preview_stays_when_tailscale_does_not_serve_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], on_serve: str
) -> None:
    composed = stub_containers(monkeypatch, tmp_path)
    monkeypatch.setattr(preview, "tailscale", FakeTailscale(on_serve=on_serve))
    preview.start(1)
    output = capsys.readouterr().out
    assert "http://127.0.0.1:9400/" in output and "https://" not in output
    assert "Not served over your tailnet." in output
    assert [args[-1] for args in composed] == ["--force-recreate"]
    assert saved_state()["served"] is False and "host" not in saved_state()


def test_a_preview_stays_recorded_as_served_while_that_is_unknown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    composed = stub_containers(monkeypatch, tmp_path)
    monkeypatch.setattr(preview, "tailscale", FakeTailscale(on_serve="drop"))
    preview.start(1)
    assert "unknown whether port 9400 is served" in capsys.readouterr().out
    assert [args[-1] for args in composed] == ["--force-recreate"]
    assert saved_state()["served"] is True


def test_a_tailscale_call_that_waits_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    def waits(*command: str, timeout: float) -> str:
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(preview.shutil, "which", lambda name: "/usr/bin/tailscale")
    monkeypatch.setattr(preview, "run", waits)
    with pytest.raises(preview.TailscaleUnavailableError):
        preview.tailscale("serve", "--bg")


@pytest.mark.parametrize("recorded", [None, {"port": 9400, "sha": "b", "image": "old", "served": False}])
def test_an_entry_that_was_already_there_is_never_adopted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recorded: dict[str, Any] | None
) -> None:
    composed = stub_containers(monkeypatch, tmp_path)
    fake = FakeTailscale(entry=True)
    monkeypatch.setattr(preview, "tailscale", fake)
    if recorded:
        preview.write_state(1, recorded)
    with pytest.raises(preview.PreviewError, match="used by something else"):
        preview.start(1)
    assert composed == []
    if recorded:
        preview.stop(1)
    assert fake.changes() == [] and fake.entry


def test_a_failed_start_without_tailscale_says_what_failed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stub_containers(monkeypatch, tmp_path)
    removed: list[str] = []
    fake = FakeTailscale(entry=True)

    def unhealthy(port: int) -> None:
        fake.state = "Stopped"
        raise preview.PreviewError("The preview does not answer.")

    monkeypatch.setattr(preview, "tailscale", fake)
    monkeypatch.setattr(preview, "wait_until_healthy", unhealthy)
    monkeypatch.setattr(preview, "remove_image", removed.append)
    preview.write_state(1, SAVED)
    with pytest.raises(preview.PreviewError) as raised:
        preview.start(1)
    message = str(raised.value)
    assert "does not answer" in message and "not taken down" in message
    assert "Nothing was changed" not in message
    assert removed == ["old"] and saved_state()["served"]


def test_tailscale_dropping_during_a_build_gives_one_note(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stub_containers(monkeypatch, tmp_path)
    fake = FakeTailscale(entry=True)

    def build(number: int, sha: str) -> str:
        fake.state = "Stopped"
        return "image"

    monkeypatch.setattr(preview, "tailscale", fake)
    monkeypatch.setattr(preview, "build", build)
    preview.write_state(1, SAVED)
    preview.start(1)
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2 and "may still be" in lines[1]
    assert "Not served" not in lines[1]
    assert saved_state()["served"] and saved_state()["host"] == "host.example"


@pytest.mark.parametrize(
    ("action", "built", "profile"), [("up", True, True), ("up", False, False), ("down", False, True)]
)
def test_regelhet_runs_only_when_it_was_built(
    monkeypatch: pytest.MonkeyPatch, action: str, built: bool, profile: bool
) -> None:
    calls: list[tuple[str, ...]] = []
    environments: list[dict[str, str]] = []

    def run(*command: str, env: dict[str, str]) -> str:
        calls.append(command)
        environments.append(env)
        return ""

    monkeypatch.setattr(preview, "has_image", lambda name: built)
    monkeypatch.setattr(preview, "run", run)
    preview.compose(1, 9400, "localhost/grip-preview:1-abc", action)
    assert ("--profile" in calls[0]) is profile
    assert environments[0]["GRIP_PREVIEW_REGELHET_IMAGE"] == "localhost/grip-preview-regelhet:1-abc"


@pytest.mark.parametrize(("theirs", "noticed"), [("a", False), ("b", True)])
def test_regelhet_is_built_from_the_version_and_recipe_of_this_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], theirs: str, noticed: bool
) -> None:
    root, context = tmp_path / "checkout", tmp_path / "pull-request"
    for directory, letter in ((root, "a"), (context, theirs)):
        (directory / "regelhet").mkdir(parents=True)
        (directory / "regelhet" / "versie.env").write_text(f"REGELRECHT_COMMIT={letter * 40}\n")
    commands: list[list[str]] = []
    monkeypatch.setattr(preview, "ROOT", root)
    monkeypatch.setattr(preview, "has_image", lambda name: False)
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: commands.append(command))
    preview.build_regelhet(str(context), "localhost/grip-preview:1-abc")
    base, regelhet = commands
    assert f"REGELRECHT_COMMIT={'a' * 40}" in base and base[-1] == str(root / "regelhet")
    assert regelhet[regelhet.index("--file") + 1] == str(preview.CONTAINERS / "regelhet" / "Containerfile")
    assert {"--network=none", "--pull=never"} <= set(regelhet) and regelhet[-1] == str(context)
    assert ("Notice:" in capsys.readouterr().out) == noticed
