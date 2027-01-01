# Local setup
Use Linux x86-64, Node 24, Python 3.12 in a virtual environment and the dependencies in TOOLS.md.

    npm ci
    python -m pip install fastapi pydantic uvicorn httpx pytest playwright
    gcc guard.c -l:libseccomp.so.2 -o guard
    python -m uvicorn api:app --port 8010

In another terminal run `npm run dev -- --hostname 127.0.0.1` and visit http://localhost:3000. API docs are at http://127.0.0.1:8010/docs.

Default execution requires Landlock ABI 3 or newer and seccomp. This Cloud kernel returned ENOSYS for Landlock. For trusted sample code only, prefix backend and Python test commands with TRUSTED_LOCAL=1 to omit filesystem isolation. Never expose this server to other users or remote clients. Stop it after use.

Run npm test and python -m pytest -q. Run python verify.py once to populate a fresh project store with actual results before python smoke.py (requires /usr/bin/chromium and both servers). Smoke tests assume the default counter is the first project.

For the persistence regression, start the API with an empty temporary STORE and run python persistence.py against both servers. This creates two projects and verifies a Monaco edit survives switching projects and reloading.

Run python pwm_browser.py with both servers and a fresh STORE to reproduce the blank-project workflow in REVIEW.md. This creates a project and runs the trusted PWM example through Verilator and Yosys.

With local frontend and backend running against a disposable STORE, run python logic_browser.py to test wiring persistence and half-adder synthesis. Run python ember_browser.py with the optional mapping tools installed to exercise diagnostics, elaboration, synthesis, timing and simulation in Chromium. The test expects the pinned tool versions and allows one deliberate failing Verify run. The supplied browser tests use private trusted sample HDL only.

## Physical design and Sandbox

The optional Docker workers have independent installation scripts. Tested with x86-64 Debian 13, CPython 3.12, a running Docker daemon accessible to the local user, curl, dpkg-deb, tar, GNU coreutils, ldd, Tcl 8.6 and the shared libraries for Yosys, ABC, Icarus and the KLayout Python wheel. Use a clean environment with no project secrets in the Python standard library. The scripts package locally installed runtime dependencies into single-layer images. Review tool and PDK licenses before installation.

    bash scripts/install-sandbox.sh
    bash scripts/install-physical.sh
    docker image inspect silicon-iverilog:12 silicon-physical:1
    python pdks.py validate nangate45
    python pdks.py validate sky130hd

Restart the API after provisioning. Both Docker tools are independent of the native Landlock guard. They refuse to run if their image is unavailable. Run the app on loopback for one local user. Do not give public services access to the Docker socket. The downloadable project archive includes saved results and excludes tools, container images and PDK source trees.

Run the integration suite on a configured machine with the repository examples only.

    npm test
    npm run build
    PYTHONPATH=eda/py RUN_GDS=1 python -m pytest -q
    PYTHONPATH=eda/py python scripts/check-ember.py projects/ab626186765a44f793d1815a95caa16b

The full integration tests build two CPU layouts and a clockless half-adder. The readback script checks the saved Ember archive. With both servers running and a disposable STORE containing only the saved Ember project, run `python physical_browser.py` to exercise layer controls, cell search, PDK validation, the export, RTL, positive and negative test vectors and routed gates. Set REBUILD=1 for an additional browser-triggered implementation. These tests write to the disposable store.

## Optional SKY130A signoff worker

First install the physical and sandbox workers above. Add zstd, Tcl 8.6, the Magic runtime dependencies including libGLU, libGL, cairo and X11, and Docker BuildKit. Run the installer from the repository root.

    bash scripts/install-signoff.sh
    docker image inspect silicon-sky-signoff:1

The installer validates the SHA-256 of each downloaded archive. It builds a local layer on silicon-physical:1 with the SKY130A subset from open_pdks revision 0fe599b2afb6708d281543108caf8310912f54af, Magic 8.3.703, a private Magic loader, and Netgen 1.5.133. It leaves the operating system libraries unchanged. SKY_CACHE can point to a pre-populated cache of the six pinned files. The built-in SKY130HD kit must also be valid and enabled. The server detects availability on reload.

After extracting the signoff archive, run the following from the application root with the physical job directory as the argument.

    PYTHONPATH=eda/py python scripts/check-signoff.py projects/ab626186765a44f793d1815a95caa16b/2ae49e0c37774e79b1592eaae7409021 --negative
    PYTHONPATH=eda/py python -m pytest -q test_signoff.py

The script checks the GDS digest, pad continuity, LVS and timing reports, then creates an in-memory clock open and requires its detection. It does not alter the saved stream. With both servers and a disposable copy of the signed project, run `python signoff_browser.py` to check the UI and downloaded files.

## Active SKY130A worker

After installing the physical and sandbox workers and the SKY130HD kit, run the following. The installer reuses the pinned signoff downloads and installs the signoff image if needed.

    bash scripts/install-tapeout.sh
    docker image inspect silicon-sky-tapeout:1

Restart the local API. The active mode requires `physical.tapeout=true`, `physical.signoff=true`, `physical.pdk="sky130hd"` and `physical.clocked=true`. Supply `activity` between 0.01 and 2 transitions per cycle and `dropLimit` between 0.01 and 15 percent. A finished worker can return artifacts for a job marked Review. Check `signoff.json` and the release limitations. The API job status describes execution, while the engineering checks have their own verdict.

After opening the [active Ember example](TAPEOUT.md), set RUN to the physical job directory in the extracted archive. Run these checks from the source root.

    PYTHONPATH=eda/py python scripts/check-tapeout.py "$RUN" --negative
    PYTHONPATH=eda/py python scripts/check-io-origin.py "$RUN" /tmp/io-ring.lyrdb
    python scripts/gpio-delays.py "$RUN" /tmp/gpio_delays.csv --load 5 --transition 0.15
    PYTHONPATH=eda/py python -m pytest -q test_tapeout.py
    python tapeout_browser.py

The origin comparison uses the locally installed SKY130HD KLayout engine. Its second argument is a new report file. The original full-die report remains intact. The browser test expects the active Ember project on the local servers, with the development UI on port 3000.
