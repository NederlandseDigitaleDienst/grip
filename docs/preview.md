# Previews

A preview runs one pull request on the machine of a developer, at `http://127.0.0.1:<port>/`. If that machine is in a tailnet, the preview is reachable there too. It starts with an empty database and fictional data only.

## Use

```bash
just preview 12        # start or refresh the preview of pull request 12
just preview-sync      # all open pull requests, and stop those of closed ones
just preview-list
just preview-stop 12
```

You need Podman and the GitHub CLI. Tailscale is optional.

When Tailscale is logged in and running, a preview is also served over your tailnet and `just preview` prints that address too. A preview that started without it is served there after the next `just preview <number>`.

A preview that is served over your tailnet can only be refreshed or stopped while Tailscale runs with the same account. Otherwise its port could stay served with nothing of Grip behind it.

If Tailscale cannot serve a preview, for instance because HTTPS or Serve is off for your tailnet, the preview stays on localhost and the script says so.

A preview runs its own RegelHet, the server from RegelRecht, with the regulations of the pull request. RegelHet is built from the version in `regelhet/versie.env` of your checkout, not of the pull request, and the first build takes about ten minutes. It says so when the pull request has another version. It starts without facts, so every budget is empty until something records, such as `just voorbeeld http://127.0.0.1:<port>` with invented data. It has 512 MB and one processor, which is enough for a few dozen claims in one year. With more it is killed and starts again by itself with its facts, and the request gets an error. A year that is too large for it keeps doing that. Starting the preview again starts it empty.

## What protects your machine

A preview runs code of a pull request. There is no runner and no webhook: a person starts it.

- A pull request from a fork is refused until you pass the commit you read: `just preview 12 --reviewed-sha <full commit id>`.
- The sources are an archive in a temporary folder, not a checkout, so no hooks or settings of the pull request apply.
- The build and compose files come from your own checkout.
- The regulations of the pull request are only copied into the image of RegelHet. RegelHet runs them, after a small script of the pull request that fills in the names of the instance, without a port and without a way out.
- Steps with network access run no code of the pull request, and steps that run it have no network.
- The app runs on a network without a way out, read only and without capabilities.
- A proxy removes the identity headers of Tailscale and all cookies except the session of Grip, before a request reaches the preview. The other way it lets nothing through but that one cookie.
- The lockfiles may only name the public registries, because the build fetches what they name.

## What remains

- All previews on one machine share the session cookie, because a cookie does not look at the port. Sign in again when you switch to another preview. A preview can read the session of another one, which only holds invented people.
- An escape from the virtual machine of Podman, which can normally read your home folder.
- A script in the page shares the host name with other projects on your machine. It can read their cookies that are not `HttpOnly`, and send your browser elsewhere. Open a preview of a fork in a private window.
- Anyone your tailnet allows can open a preview that is served there.
- None of this applies when you check out a fork yourself and run `just start`, commit or open a coding assistant there.

Never use `tailscale serve reset`: it removes what other projects serve.
