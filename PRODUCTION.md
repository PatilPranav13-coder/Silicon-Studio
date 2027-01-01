# HTTPS deployment for a private team

This profile targets a dedicated Linux host with a trusted operator, a small group of approved users and one persistent local store. Use a dedicated DNS name and a trusted certificate. The service shares a kernel and a Docker daemon. Keep it behind a firewall or VPN and review HDL sources. It has no high availability, identity provider integration or protection against a compromised host.

## Topology and limits

Only nginx listens on the network. It serves an allowlisted static build and forwards `/api` to a single FastAPI process over a Unix socket. The production path does not need a Node server. nginx enforces the configured authority, TLS 1.2 or 1.3, HSTS for one year, build-specific script hashes, request buffering, size limits, timeouts and per-IP throttles. Plain HTTP redirects GET and HEAD to the configured HTTPS origin and rejects mutations. Use HTTPS for the first request. HSTS persists in browsers after rollback.

The API checks the socket path, the gateway's HTTPS header, the configured Host and the exact browser Origin. Include that Origin on **all** mutations, including JSON login, and send the session CSRF header on authenticated mutations. Cookies use the `__Host-` prefix, Secure, HttpOnly, SameSite Strict and path `/`. Use a dedicated origin without unrelated apps. Registration is closed. Operators manage accounts and PDKs offline. Review the [account limits and job recovery rules](ACCOUNTS.md).

Production requires a Docker daemon with cgroup v2 CPU, memory, swap and PID controllers. The API probes the compiler image before recovering jobs. Every worker reads the kernel limits inside its own private cgroup namespace before it unpacks user files. A missing or mismatched limit stops execution. Images run without network, host mounts or Linux capabilities, using a read-only root filesystem and private temporary storage.

| Workload | CPU per container | Memory per container | Maximum tasks |
| --- | ---: | ---: | ---: |
| Verify, Run, Synthesize and Analyze | 1 | 1536 MiB | 128 |
| RTL and gate Sandbox | 1 | 512 MiB | 32 |
| Layout, signoff and tapeout | 1 | 4096 MiB | 128 |

All three profiles disable container swap. The corresponding settings are in [studio.env.example](deploy/studio.env.example). `STUDIO_WORKER_CPUS` accepts 1–4 whole CPUs. The permitted memory ranges in MiB are 256–8192 for HDL, 128–2048 for Sandbox and 1024–16384 for Physical. Tool-specific time, file and address-space limits still apply. There are two concurrent workers and each account can occupy one. Size for two simultaneous maximum jobs, the API's 2 GiB budget, nginx's 512 MiB, the OS and Docker overhead. Start with at least 16 GiB for physical work. Monitor free space separately from saved project quotas.

## Prepare the host

1. Use Linux x86-64, systemd, nginx with SSL support, OpenSSL, Docker, Python 3.12 and Node 24. Reserve ports 80 and 443 for the dedicated gateway or select other ports. Check for an existing distribution nginx service before starting this second instance. Do not publish ports 3000 or 8010.
2. Use separate unprivileged service users named `silicon` and `silicon-edge`. Give both access to the `silicon-edge` group for the Unix socket. The API service owns `/var/lib/silicon-studio` with mode 0700. Only the gateway user should have read access to the TLS private key. Never give that user access to Docker. Keep the API code, tool profiles, configuration and releases read-only to the services.
3. Configure a dedicated rootless Docker daemon with systemd delegation for CPU, memory and PIDs. Verify `docker info` as the API user. A daemon reporting no cgroup driver cannot run this profile. Keep Docker on a local Unix socket. Access to a rootful daemon is effectively root access. Do not expose a daemon over TCP.
4. In a trusted checkout at `/opt/silicon-studio`, run `./setup.sh` and `npm run build` as a build user with access to the intended Docker daemon. If setup selected Landlock, also run `docker build -t silicon-native:1 - < scripts/Dockerfile.native`. Provision optional workers and kits using [the setup guide](DEVELOPMENT.md) before deployment. Ensure the service can read the checkout and execute its virtual environment. Keep the store separate from both the checkout and the release root.
5. Install [the environment template](deploy/studio.env.example) as `/etc/silicon-studio/studio.env`. Set `STUDIO_ORIGIN` to the lowercase HTTPS origin without a trailing slash or default port. For a nonstandard port include it in the origin. Use absolute, canonical paths. In `/etc/silicon-studio/docker.env` put one line such as `DOCKER_HOST=unix:///run/user/1001/docker.sock` using your actual daemon socket. The service manager reads these root-owned files. Do not put secrets in the checkout.

## Build and start

Use a certificate chain and matching private key provisioned by your CA or certificate manager. Install them at stable, regular file paths readable by nginx. The following example uses a new release directory for each build. Use the final absolute release path when generating the configuration. The script defaults to loopback. Change the bind address to the selected private interface when ready.

```bash
cd /opt/silicon-studio
set -a
. /etc/silicon-studio/studio.env
set +a
release=/srv/silicon-releases/$(git rev-parse --short HEAD)
.venv/bin/python release.py "$release" --bind 127.0.0.1 \
  --certificate /etc/silicon-studio/tls/fullchain.pem \
  --key /etc/silicon-studio/tls/key.pem
```

Create the parent directory first. Give the build user permission to create the release there. The gateway needs read and directory traversal permissions for the release, its parents and the certificate paths. Provision the first account with the API stopped. For an upgrade, back up the whole store and follow the [ownership migration steps](ACCOUNTS.md#existing-installations).

```bash
sudo install -d -m 0700 -o silicon -g silicon-edge "$STORE"
sudo -u silicon env STORE="$STORE" STUDIO_SIGNUP=0 /opt/silicon-studio/.venv/bin/python accounts.py create alice
sudo chown -R root:silicon-edge "$release"
sudo chmod -R u=rwX,g=rX,o= "$release"
sudo ln -sfnT "$release" /etc/silicon-studio/current
sudo install -m 0644 deploy/silicon-{api,edge}.service /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/silicon-{api,edge}.service
sudo systemctl daemon-reload
sudo systemctl enable --now silicon-api.service silicon-edge.service
```

Check `systemctl status silicon-api silicon-edge` and `journalctl -u silicon-api -u silicon-edge`. The origin should serve the sign-in screen. `curl -i "$STUDIO_ORIGIN/api/auth/session"` should return 401 without credentials. Investigate certificate errors with verification enabled. Configure certificate renewal to run `systemctl reload silicon-edge` after replacing the files. Reloading also picks up a new release symlink and its matching CSP hashes. Never mix the HTML and nginx configuration from different builds.

Stop the API before backups or upgrades and keep the SQLite registry, hidden files and projects together. For rollback, restore the compatible API code, environment and store backup, select the corresponding static release, restart the API and reload nginx. Rotate certificates and credentials if a backup is exposed. Do not reuse a production store in a development instance.

## Reproduce the checks

In a clean development shell without production variables, use a delegated Docker daemon, the compiler image, Chromium or Google Chrome, nginx and OpenSSL. After setup and a production build, run the following commands.

```bash
.venv/bin/python -m pytest -q
NGINX_BIN=/usr/sbin/nginx .venv/bin/python check_production.py
```

The test uses a temporary store, an ephemeral certificate and loopback ports. It reads actual kernel limits for all three worker profiles using the compiler image. A browser checks login and the editor. Eight more clients race project changes, verify ownership, fill the shared queue, retry explicit queue rejections and check simulation outputs and logout. No existing user credentials, public domain or live certificates are used. Measure capacity separately on the intended hardware.
