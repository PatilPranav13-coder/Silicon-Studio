# Local setup

For a shared installation use the [HTTPS deployment guide](PRODUCTION.md). Local Docker workers use cgroup limits when available. Local development still works with per-process limits alone. Production requires the full set of controllers.

Use Linux x86-64, Node 24 with npm and Python 3.12 with venv and pip. Provide a working Docker daemon accessible to this user, or install the [host tools](TOOLS.md) on a kernel with Landlock ABI 3+ and seccomp. From the repository root run the setup command once and again after dependency changes.

    ./setup.sh

The script installs `requirements.txt` into `.venv`, runs `npm ci`, compiles the guard when available and checks the runner. Set `PYTHON=python3.12` if needed. Python pins are generated from `requirements.in` with the command in the lock file. Setup uses the Docker fallback when the host lacks protected execution or the native tools. The fallback builds `silicon-native:1` with an empty Docker context. No project directories are mounted into the worker. The separate Sandbox, layout workers and mapping library are optional.

Start the API in one terminal and the UI in another.

    .venv/bin/python -m uvicorn api:app --host 127.0.0.1 --port 8010 --no-proxy-headers

    npm run dev

Visit [Studio](http://127.0.0.1:3000) and create an account. See [account setup and migration](ACCOUNTS.md) for older projects and administrator access. For a production build on loopback, run `npm run build` and `npm start`. Both servers accept only localhost, 127.0.0.1 or IPv6 loopback authorities on their respective fixed ports. Use plain HTTP on the same origin. A link from another site can open the home page in a top-level tab. Only a document navigation using `GET /` gets this exception. Cross-site API requests, embedded frames and writes are blocked. A foreign or opaque Origin is always rejected. Non-browser clients without Origin must still use an approved Host. Sign in before accessing the API. Keep both services private and use trusted HDL.

**Leave TRUSTED_LOCAL unset.** Setting it to 1 requests an unsafe runner. Studio refuses native jobs in that mode. The UI and API startup log warn when it is active. Stop the API, unset the flag and restart. If neither protected runner works, native jobs fail closed. Check Docker access, rerun setup and restart the API.

## Tests and examples

Activate the environment with `source .venv/bin/activate` before the remaining Python commands. For tests that start servers, stop any existing servers on ports 3000 and 8010.

    npm test
    npm run build
    python -m pytest -q -rs
    python scripts/check-local-access.py --accounts
    python scripts/check-local-access.py --dev

The live HTTP checks launch both servers with a temporary store. The optional `--accounts` flag uses Chromium or Google Chrome to test two concurrent accounts, independent Verify jobs, private downloads, quotas, deletion and sign-in. With the Docker compiler, run `python scripts/check-recovery.py` to kill a disposable API mid-run and check queue recovery and snapshot retry. The backend suite runs actual protected Verilator and Yosys jobs. Optional tests require the separately installed workers, process kits or local results described below. CI builds and tests a clean checkout on Ubuntu. Browser coverage includes a link from a different site and toolbar access at 375, 720 and 940 pixels.

The [Ember-8 physical workflow](.github/workflows/physical.yml) runs Mondays at 04:17 UTC, on changes to the workflow or its worker installers on main, and on manual dispatch. It installs the physical and simulation workers and both PDKs, routes the core on Nangate45 and SKY130HD, reads back each GDSII, checks routing, DRC, setup and hold, and tests the routed netlists in Icarus. Active I/O and full signoff require the additional workers described below.

The **New** dialog offers Ember-8 and PWM controller from [examples](examples). Each starts a fresh project with the HDL, testbench and settings. Simulations that exit cleanly without `trace.vcd` open Console. Add `$dumpfile("trace.vcd")` and `$dumpvars(0, tb)` to a bench named `tb` for waveforms.

Browser regressions use `/usr/bin/chromium` and both running servers. Start the API with a disposable empty `STORE` for each workflow. Most scripts register a disposable account automatically. For tests that reuse a project, set `STUDIO_TEST_USER` and `STUDIO_TEST_PASSWORD` in the test shell to sign in to the appropriate disposable account. For the counter smoke test, create an empty test account with `python accounts.py create smoke` before starting the API. Set those two variables, run `python verify.py` and then `python smoke.py` against the same API. Keep credentials out of source control.

Run `python safety_browser.py` against the protected API and a disposable store to create Ember-8, remove the VCD statements, and check the Console and the warning banner. The test mocks the mode in the browser and leaves the worker protected.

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

Restart the API after provisioning. Both Docker tools are independent of the native Landlock guard. They refuse to run if their image is unavailable. Keep the app on loopback and restrict registration for shared workstations. Do not give public services access to the Docker socket. User projects and run outputs live under `STORE/users/<owner>/<project>/` (default store `projects/`).

Run the integration suite on a configured machine with the repository examples only.

    npm test
    npm run build
    PYTHONPATH=eda/py RUN_GDS=1 python -m pytest -q

The full integration tests build two CPU layouts and a clockless half-adder. To read back both streams, build [both core layouts](PHYSICAL.md#build-the-ember-8-demonstration) and test the routed gates for each. Find the matching `project.json` under the store. Set `PROJECT` to its containing directory. Run `python scripts/check-ember.py "$PROJECT"` before adding pad frames. Each physical run lives under `$PROJECT/<job-id>`. Hover over a Run history entry for its job ID. With both servers running and that Ember-8 project selected, run `python physical_browser.py` to exercise layer controls, cell search, PDK validation, the export, RTL, positive and negative test vectors and routed gates. Set REBUILD=1 for an additional browser-triggered implementation. These tests write to the disposable store.

## Optional SKY130A signoff worker

First install the physical and sandbox workers above. Add zstd, Tcl 8.6, the Magic runtime dependencies including libGLU, libGL, cairo and X11, and Docker BuildKit. Run the installer from the repository root.

    bash scripts/install-signoff.sh
    docker image inspect silicon-sky-signoff:1

The installer validates the SHA-256 of each downloaded archive. It builds a local layer on silicon-physical:1 with the SKY130A subset from open_pdks revision 0fe599b2afb6708d281543108caf8310912f54af, Magic 8.3.703, a private Magic loader, and Netgen 1.5.133. It leaves the operating system libraries unchanged. SKY_CACHE can point to a pre-populated cache of the six pinned files. The built-in SKY130HD kit must also be valid and enabled. The server detects availability on reload.

Build [Ember-8 with passive pads](SIGNOFF.md#open-and-repeat). Set `RUN` to the physical job directory containing `signoff.json` and `final.gds` under your project. Run the following from the application root.

    PYTHONPATH=eda/py python scripts/check-signoff.py "$RUN" --negative
    PYTHONPATH=eda/py python -m pytest -q test_signoff.py

The script checks the GDS digest, pad continuity, LVS and timing reports, then creates an in-memory clock open and requires its detection. It does not alter the saved stream. With both servers and your passive-pad Ember-8 project selected, run `python signoff_browser.py` to check the UI and downloaded files.

## Active SKY130A worker

After installing the physical and sandbox workers and the SKY130HD kit, run the following. The installer reuses the pinned signoff downloads and installs the signoff image if needed.

    bash scripts/install-tapeout.sh
    docker image inspect silicon-sky-tapeout:1

Restart the local API. The active mode requires `physical.tapeout=true`, `physical.signoff=true`, `physical.pdk="sky130hd"` and `physical.clocked=true`. Supply `activity` between 0.01 and 2 transitions per cycle and `dropLimit` between 0.01 and 15 percent. A finished worker can return artifacts for a job marked Review. Check `signoff.json` and the release limitations. The API job status describes execution, while the engineering checks have their own verdict.

Each active run checks the full-die KLayout database against the verification log, including the top cell and item count. The signoff total includes marker multiplicity. Studio also reloads the worker’s original SKY130A I/O files and checks separated masters independently. In **Physical → Signoff → I/O comparison**, download `io-library.lyrdb` and `io-origin.json`. The JSON includes PDK file digests, branch counts, unmatched findings on both sides, placement transforms and any changed cell hierarchies. The full-die report stays intact. An unexplained difference keeps signoff under review even if the die has fewer markers than the reference.

After building [Ember-8 with active GPIOs](TAPEOUT.md#repeat-the-run), set `RUN` to your active physical job directory containing `signoff.json` and `final.gds`. Run these checks from the source root.

    PYTHONPATH=eda/py python scripts/check-tapeout.py "$RUN" --negative
    PYTHONPATH=eda/py python scripts/check-io-origin.py "$RUN" /tmp/io-ring.lyrdb
    python scripts/gpio-delays.py "$RUN" /tmp/gpio_delays.csv --load 5 --transition 0.15
    PYTHONPATH=eda/py python -m pytest -q test_tapeout.py
    python tapeout_browser.py

For new runs, `check-tapeout.py` verifies the digests and replays the independent comparison against the exported databases. It fails on unexplained differences or changed pad hierarchies. Older runs are explicitly identified when this evidence is missing.

The additional `check-io-origin.py` comparison uses the locally installed SKY130HD KLayout engine to recheck the assembled, unrouted ring. Its second argument is a new report file. The original full-die report remains intact. The checker exits with code 1 if either layout contains unmatched markers. It prints the first ten discrepancies per layout and saves the complete comparison in the adjacent JSON file. `different` lists extra full-die findings and `unroutedOnly` lists unmatched ring findings, each with cell, rule and geometry. `transformed` records exact child-to-parent edge matches. Keep the JSON with both reports and the GDSII to investigate differences across builds. The JSON includes SHA-256 hashes and the KLayout version. Its `referenceGeometry` section measures derived edge pairs and tests whether the non-touching pairs fit inside drawn metal with a one-unit margin. A match explains marker origin and grants no waiver.

The browser test expects the active Ember project on the local servers, with the development UI on port 3000.
