"""Start, refresh and stop previews of pull requests on this machine.

Code from a pull request only ever runs in a container without network access.
The build recipe comes from this checkout, never from the pull request.
See docs/preview.md.
"""

import argparse
import contextlib
import fcntl
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONTAINERS = ROOT / "containers" / "preview"
STATE = Path.home() / ".local" / "state" / "grip-preview"
REPOSITORY = "NederlandseDigitaleDienst/grip"
PORTS = range(9400, 9500)
MAC_TAILSCALE = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
# Without one, a question for consent that is never seen keeps the lock.
TAILSCALE_TIMEOUT = 30


class PreviewError(Exception):
    """A reason to stop that the user can act on."""


class NothingToRunError(PreviewError):
    """The pull request has no application."""


class TailscaleUnavailableError(PreviewError):
    """Tailscale is missing, not running or failing, so nothing is known about what it serves."""


def archive(sha: str) -> bytes:
    # A pull request can name filters in .gitattributes. Without the settings of the user there are none to run.
    env = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    command = ["git", "archive", sha]
    return subprocess.run(command, stdout=subprocess.PIPE, check=True, cwd=ROOT, env=env).stdout


def run(*command: str, env: dict[str, str] | None = None, timeout: float | None = None) -> str:
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True, cwd=ROOT, env=env, timeout=timeout)
    return result.stdout


def tailscale(*args: str) -> str:
    binary = shutil.which("tailscale") or (MAC_TAILSCALE if Path(MAC_TAILSCALE).exists() else None)
    if binary is None:
        raise TailscaleUnavailableError("Tailscale is not installed.")
    try:
        return run(binary, *args, timeout=TAILSCALE_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as error:
        raise TailscaleUnavailableError(f"`tailscale {args[0]}` failed.") from error


def tailnet_host() -> str:
    """The name of this machine in the tailnet. Raises unless Tailscale is logged in and running."""
    try:
        status = json.loads(tailscale("status", "--json"))
        if status["BackendState"] != "Running":
            raise TailscaleUnavailableError(f"Tailscale is not running (state {status['BackendState']}).")
        return str(status["Self"]["DNSName"]).rstrip(".")
    except (ValueError, KeyError) as error:
        raise TailscaleUnavailableError("`tailscale status` gave an answer this script does not understand.") from error


def check_trust(pull_request: dict[str, Any], reviewed_sha: str | None) -> None:
    if pull_request["state"] != "OPEN":
        raise PreviewError("This pull request is not open.")
    if not pull_request["isCrossRepository"]:
        return
    if reviewed_sha is None:
        raise PreviewError(
            "This pull request comes from a fork. Read the whole diff first, then run "
            "`just preview <number> --reviewed-sha <full commit id you read>`."
        )
    if reviewed_sha != pull_request["headRefOid"]:
        raise PreviewError("The pull request has changed since the commit you reviewed.")


def state_file(number: int) -> Path:
    return STATE / f"{number}.json"


def read_states() -> dict[int, dict[str, Any]]:
    return {int(path.stem): json.loads(path.read_text()) for path in STATE.glob("*.json")}


def serve_status() -> dict[str, Any]:
    status: dict[str, Any] = json.loads(tailscale("serve", "status", "--json") or "{}")
    return status


def served_ports(status: dict[str, Any]) -> set[int]:
    configs = [status, *(status.get("Foreground") or {}).values()]
    return {int(port) for config in configs for port in (config.get("TCP") or {})}


def is_ours(status: dict[str, Any], port: int) -> bool:
    """Whether the port is served exactly as this script sets it up."""
    ours = {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{port}"}}}
    return [web for host, web in (status.get("Web") or {}).items() if host.endswith(f":{port}")] == [ours]


def is_served(state: dict[str, Any]) -> bool:
    """Whether this script may have served the preview over the tailnet. An older state file does not say."""
    return bool(state.get("served", True))


def check_tailnet(state: dict[str, Any]) -> str:
    """The name in the tailnet, if Tailscale runs and still is where the preview was served."""
    host = tailnet_host()
    # Another account has its own serve settings, so an empty status there says nothing about this preview.
    if state.get("host", host) != host:
        raise TailscaleUnavailableError(f"It was served as {state['host']} and Tailscale is now {host}.")
    return host


def require_tailnet(number: int, state: dict[str, Any]) -> None:
    """A preview that is served over the tailnet is only changed while Tailscale can stop serving it."""
    try:
        check_tailnet(state)
    except TailscaleUnavailableError as error:
        raise PreviewError(
            f"The preview of pull request {number} is also served over your tailnet. {error} Nothing was changed. "
            "Start Tailscale with the same account and try again. Only if that is gone from this machine for good, "
            f'set "served" to false in {state_file(number)}.'
        ) from error


def can_bind(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def choose_port(number: int, taken: set[int]) -> int:
    first = number % len(PORTS)
    candidates: list[int] = [*PORTS[first:], *PORTS[:first]]
    for port in candidates:
        if port not in taken and can_bind(port):
            return port
    raise PreviewError("No free port left for a preview.")


def check_npm(directory: Path) -> None:
    """Fail closed: every package comes from the npm registry, in a lockfile format this check knows."""
    lock = json.loads((directory / "package-lock.json").read_text())
    packages = lock.get("packages")
    if lock.get("lockfileVersion") != 3 or not isinstance(packages, dict) or "dependencies" in lock:
        raise PreviewError("The npm lockfile does not have the expected format.")
    for name, package in packages.items():
        resolved = str(package.get("resolved", ""))
        if package.get("hasShrinkwrap"):
            raise PreviewError(f"{name} brings its own lockfile, which this check does not see.")
        if name and not resolved.startswith("https://registry.npmjs.org/"):
            raise PreviewError(f"The npm lockfile does not fetch {name} from the npm registry.")
    manifest = json.loads((directory / "package.json").read_text())
    if "overrides" in manifest:
        raise PreviewError("package.json may not override versions, this check does not follow them.")
    for entry in [manifest, *packages.values()]:
        for kind in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            for name, spec in entry.get(kind, {}).items():
                # A URL, a file, a git repository or a GitHub shorthand has a colon or a slash.
                if not str(spec).startswith("npm:") and (":" in str(spec) or "/" in str(spec)):
                    raise PreviewError(f"The dependency {name} is not a version from the npm registry.")


def check_lockfiles(context: Path) -> None:
    """The build fetches what the lockfiles name, with network. Only the public registries may be named."""
    check_npm(context / "frontend")
    uv = tomllib.loads((context / "backend" / "uv.lock").read_text())
    for package in uv.get("package", []):
        source = package.get("source", {})
        local = source in ({"editable": "."}, {"virtual": "."})
        urls = [file.get("url", "") for file in [*package.get("wheels", []), package.get("sdist", {})] if file]
        if not (local or source == {"registry": "https://pypi.org/simple"}) or not all(
            url.startswith("https://files.pythonhosted.org/") for url in urls
        ):
            raise PreviewError(f"The uv lockfile fetches {package.get('name')} from outside PyPI.")


def regelhet_image(image: str) -> str:
    """The image of RegelHet that belongs to the image of a preview."""
    return image.replace("/grip-preview:", "/grip-preview-regelhet:")


def has_image(name: str) -> bool:
    return subprocess.run(["podman", "image", "exists", name], check=False).returncode == 0


def build_regelhet(context: str, image: str) -> None:
    # The version of this checkout, not of the pull request: building another one would fetch and compile what it names.
    pinned = (ROOT / "regelhet" / "versie.env").read_text()
    theirs = Path(context) / "regelhet" / "versie.env"
    if not theirs.is_file() or theirs.read_text() != pinned:
        print("Notice: regelhet/versie.env differs in this pull request. The preview runs the one of your checkout.")
    [commit] = re.findall(r"^REGELRECHT_COMMIT=([0-9a-f]{40})$", pinned, re.MULTILINE)
    base = f"localhost/grip-regelhet:{commit}"
    if not has_image(base):
        arguments = ["--tag", base, "--build-arg", f"REGELRECHT_COMMIT={commit}", str(ROOT / "regelhet")]
        subprocess.run(["podman", "build", *arguments], check=True)
    recipe = str(CONTAINERS / "regelhet" / "Containerfile")
    arguments = ["--file", recipe, "--build-arg", f"REGELHET_IMAGE={base}", "--tag", regelhet_image(image), context]
    subprocess.run(["podman", "build", "--network=none", "--pull=never", *arguments], check=True)


def build(number: int, sha: str) -> str:
    reference = f"refs/grip-preview/{number}"
    run("git", "fetch", "--no-tags", "--no-recurse-submodules", "origin", f"+refs/pull/{number}/head:{reference}")
    if run("git", "rev-parse", reference).strip() != sha:
        raise PreviewError("The pull request changed while it was fetched. Try again.")
    # An archive, not a checkout: no hooks and nothing of the pull request in a working tree.
    sources = archive(sha)
    image = f"localhost/grip-preview:{number}-{sha[:12]}"
    with tempfile.TemporaryDirectory(prefix="grip-preview-") as context:
        with tarfile.open(fileobj=io.BytesIO(sources)) as tar:
            tar.extractall(context, filter="data")
        if not (Path(context) / "frontend").is_dir() or not (Path(context) / "backend").is_dir():
            raise NothingToRunError("This pull request has no application to preview.")
        check_lockfiles(Path(context))
        command = ["podman", "build", "--file", str(CONTAINERS / "Containerfile"), "--tag", image, context]
        subprocess.run(command, check=True)
        if (Path(context) / "regelhet" / "bron.yaml").is_file():
            build_regelhet(context, image)
    return image


def compose(number: int, port: int, image: str, *args: str) -> None:
    regelhet = regelhet_image(image)
    env = os.environ | {
        "GRIP_PREVIEW_PORT": str(port),
        "GRIP_PREVIEW_IMAGE": image,
        "GRIP_PREVIEW_REGELHET_IMAGE": regelhet,
    }
    project = ["--project-name", f"grip-pr-{number}", "--file", str(CONTAINERS / "compose.yml")]
    # Always to take everything down, so no RegelHet of an earlier start stays behind.
    if args[0] == "down" or has_image(regelhet):
        project.extend(["--profile", "regelhet"])
    run("podman", "compose", *project, *args, env=env)


def remove_image(image: str) -> None:
    # Never prune: other projects share this Podman.
    run("podman", "image", "rm", "--ignore", image, regelhet_image(image))


def answers(port: int) -> bool:
    # http.client follows no redirect, so a preview cannot send this request elsewhere.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", "/api/v1/gezondheid")
        return connection.getresponse().status == 200
    except OSError, http.client.HTTPException:
        return False
    finally:
        connection.close()


def wait_until_healthy(port: int) -> None:
    for _attempt in range(30):
        if answers(port):
            return
        time.sleep(1)
    raise PreviewError("The preview started but does not answer. Look at it with `podman logs`.")


def write_state(number: int, state: dict[str, Any]) -> None:
    state_file(number).write_text(json.dumps(state))


def port_taken(status: dict[str, Any], state: dict[str, Any]) -> bool:
    """Whether the port is served by something else. Only a preview that was served may own an entry."""
    port = state["port"]
    return port in served_ports(status) and not (is_served(state) and is_ours(status, port))


def serve(number: int, state: dict[str, Any]) -> tuple[str | None, str | None]:
    """Serve a healthy preview over the tailnet. Gives its address there, or a note on why there is none."""
    port = state["port"]
    try:
        host = check_tailnet(state)
        status = serve_status()
    except TailscaleUnavailableError as error:
        return None, unchanged_note(state, error)
    # Read again: building took a while, and another project may have taken the port.
    if port_taken(status, state):
        raise PreviewError(f"Port {port} was taken by something else during the start.")
    address = f"https://{host}:{port}/"
    # Recorded before serving, so a port is never served without the state file saying so.
    write_state(number, state | {"served": True, "host": host})
    if is_ours(status, port):
        return address, None
    failure = ""
    try:
        tailscale("serve", "--bg", f"--https={port}", f"http://127.0.0.1:{port}")
    except TailscaleUnavailableError as error:
        failure = f"{error} "
    try:
        # It can also succeed without serving anything, so only the status counts.
        check_tailnet({"host": host})
        status = serve_status()
    except TailscaleUnavailableError as error:
        return None, f"{failure}It is unknown whether port {port} is served over your tailnet. {error}"
    if is_ours(status, port):
        return address, None
    if port in served_ports(status):
        return None, f"{failure}Port {port} is not served as expected. Look at `tailscale serve status`."
    # A state file without a host may belong to another account, so it stays marked as served.
    if "host" in state or not is_served(state):
        write_state(number, {key: value for key, value in state.items() if key != "host"} | {"served": False})
    return None, (
        f"Not served over your tailnet. {failure}Check that HTTPS and Serve are enabled for your tailnet, "
        f"then run `just preview {number}` again."
    )


def unchanged_note(state: dict[str, Any], error: TailscaleUnavailableError) -> str | None:
    if is_served(state):
        return f"{error} This preview was served over your tailnet before and may still be."
    if str(error) == "Tailscale is not installed.":
        return None
    return f"Not served over your tailnet. {error}"


def start(number: int, reviewed_sha: str | None = None) -> None:
    fields = "number,state,headRefOid,isCrossRepository"
    pull_request = json.loads(run("gh", "pr", "view", str(number), "--repo", REPOSITORY, "--json", fields))
    check_trust(pull_request, reviewed_sha)
    sha = pull_request["headRefOid"]
    states = read_states()
    before = states.get(number, {})
    served = bool(before) and is_served(before)
    if served:
        require_tailnet(number, before)
    image = build(number, sha)

    unavailable = None
    try:
        tailnet_host()
    except TailscaleUnavailableError as error:
        unavailable = error
    try:
        status = serve_status()
    except TailscaleUnavailableError as error:
        status, unavailable = {}, unavailable or error
    if before:
        port = before["port"]
    else:
        port = choose_port(number, served_ports(status) | {state["port"] for state in states.values()})
    state = {"port": port, "sha": sha, "image": image, "served": served}
    if served and "host" in before:
        state["host"] = before["host"]
    if port_taken(status, state):
        raise PreviewError(f"Port {port} is now used by something else. Run `just preview-stop {number}` first.")
    # Written before anything starts, so a failed start can still be stopped.
    write_state(number, state)
    previous = before.get("image")
    try:
        compose(number, port, image, "up", "--detach", "--wait", "--force-recreate")
        wait_until_healthy(port)
        if unavailable:
            address, note = None, unchanged_note(state, unavailable)
        else:
            address, note = serve(number, state)
    except (PreviewError, subprocess.CalledProcessError) as failed:
        # Never leave a port served without a preview behind it.
        try:
            if is_served(read_states()[number]):
                check_tailnet(read_states()[number])
            stop(number)
        except (PreviewError, subprocess.CalledProcessError) as refusal:
            raise PreviewError(
                f"{failed}\nThe preview was not taken down and is still recorded. {refusal} "
                f"Run `just preview-stop {number}` when Tailscale is back."
            ) from failed
        finally:
            if previous and previous != image:
                # Still in use when the containers were not replaced, and that must not hide the failure.
                with contextlib.suppress(subprocess.CalledProcessError):
                    remove_image(previous)
        raise
    if previous and previous != image:
        remove_image(previous)
    addresses_now = "  ".join(filter(None, [f"http://127.0.0.1:{port}/", address]))
    print(f"Pull request {number} at {sha[:12]}: {addresses_now}")
    if note:
        print(note)


def stop(number: int) -> None:
    state = read_states().get(number)
    if state is None:
        raise PreviewError(f"There is no preview of pull request {number}.")
    port = state["port"]
    if is_served(state):
        require_tailnet(number, state)
        if is_ours(serve_status(), port):
            tailscale("serve", f"--https={port}", "off")
            if port in served_ports(serve_status()):
                raise PreviewError(f"Tailscale still serves port {port}. Nothing else was stopped.")
    compose(number, port, state["image"], "down", "--volumes")
    remove_image(state["image"])
    state_file(number).unlink()
    print(f"Stopped the preview of pull request {number}.")


def addresses(state: dict[str, Any]) -> str:
    local = f"http://127.0.0.1:{state['port']}/"
    if not is_served(state):
        return local
    try:
        return f"{local}  https://{check_tailnet(state)}:{state['port']}/"
    except TailscaleUnavailableError as error:
        return f"{local}  (served over your tailnet, address unknown: {error})"


def show() -> None:
    for number, state in sorted(read_states().items()):
        print(f"{number}  {state['sha'][:12]}  {addresses(state)}")


def sync() -> None:
    """Give every open pull request of this repository an up-to-date preview, and stop the rest."""
    fields = "number,headRefOid,isCrossRepository"
    listed = json.loads(
        run("gh", "pr", "list", "--repo", REPOSITORY, "--state", "open", "--limit", "100", "--json", fields)
    )
    states = read_states()
    failed = []
    for number in states.keys() - {pull_request["number"] for pull_request in listed}:
        try:
            stop(number)
        except Exception as error:
            failed.append(f"{number}: {error}")
    for pull_request in listed:
        number = pull_request["number"]
        state = states.get(number)
        if state and state["sha"] == pull_request["headRefOid"] and answers(state["port"]):
            continue
        if pull_request["isCrossRepository"]:
            print(f"Skipped pull request {number}: it comes from a fork.")
            continue
        try:
            start(number)
        except NothingToRunError as error:
            print(f"Skipped pull request {number}: {error}")
        except Exception as error:
            # One broken pull request must not stop the others.
            failed.append(f"{number}: {error}")
    if failed:
        raise PreviewError("Some previews failed.\n" + "\n".join(failed))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start_parser = commands.add_parser("start")
    start_parser.add_argument("number", type=int)
    start_parser.add_argument("--reviewed-sha")
    commands.add_parser("stop").add_argument("number", type=int)
    commands.add_parser("list")
    commands.add_parser("sync")
    options = parser.parse_args()

    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            if options.command == "start":
                start(options.number, options.reviewed_sha)
            elif options.command == "stop":
                stop(options.number)
            elif options.command == "sync":
                sync()
            else:
                show()
        except PreviewError as error:
            print(error, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
