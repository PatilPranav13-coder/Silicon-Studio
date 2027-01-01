# EDA adapters
For a host installation on Debian 13, install verilator, yosys, build-essential, perl, util-linux, linux-libc-dev and libseccomp2 before running `./setup.sh`. The Docker runner installs the compiler tools in its own image. The workspace also supports Debian packages extracted under eda/usr. Restart the API after installation. Check verilator --version and yosys -V.

Verilator 5.032 (Artistic 2.0 or LGPLv3) checks design sources with --lint-only. Simulation uses --binary --timing --trace and executes the generated testbench. End with $finish. Writing trace.vcd with $dumpfile and $dumpvars is optional. See verilator --help.

Yosys 0.52 (ISC) reads the synthesizable SystemVerilog subset and runs synth -noabc, stat, write_verilog and write_json. Inspect generic gates in netlist.v and cell connectivity in cells.json. See yosys -p 'help synth'. No technology mapping or timing signoff.

The separate Physical command runs the OpenROAD flow described below.

## Optional mapped analysis

The Analyze adapter uses Debian berkeley-abc 1.01 or the yosys-abc binary supplied with Yosys, plus OpenSTA 2.0.17 (sta). The Docker image includes yosys-abc and OpenSTA. Check with `berkeley-abc -c version` and `sta -version`. OpenSTA is GPLv3+, ABC uses multiple licenses listed in its Debian copyright file. Install these tools into /usr/bin or extract Debian packages under eda/usr. The optional profile uses the [OpenROAD Flow Scripts Nangate45 typical Liberty file](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/master/flow/platforms/nangate45). Review its terms before use. The library is not bundled.

    mkdir -p eda/usr
    curl -fL https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/1c2948c95624a25774aedc459500cb53ee7d5f90/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib -o eda/usr/nangate.lib
    sha256sum eda/usr/nangate.lib

The supported checksum is 8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1. Restart the API after installing tools. Analysis rejects missing and mismatched libraries. This is a single educational library profile, without a foundry rule deck.

Inputs are RTL, top, one simple clock port and its period in ns. Yosys flattens, maps registers with dfflibmap and combinational cells with ABC. OpenSTA reads mapped.v and timing.tcl. Each successful Analyze run stores these plus metrics.json and the raw log. Area is the sum of mapped cell areas. Slack uses the maximum-delay setup path and ideal clock. There are no external delays, loads, clock uncertainty, extracted interconnect or hold checks. Power is OpenSTA's default activity estimate, independent of the testbench.

## Digital process registry

See [Physical design](PHYSICAL.md) for usage and measured results. The built-in registry in flow/platforms.json pins OpenROAD-flow-scripts revision `1c2948c95624a25774aedc459500cb53ee7d5f90` and a SHA-256 per file. The profiles are experimental SKY130 HD and educational FreePDK45 with the Nangate Open Cell Library. Their Liberty, technology and cell LEFs, GDS, extraction rules, layer maps, grids, power connections, scripts and check decks are downloaded separately. Check applicable license and access conditions. Commercial PDKs are never fetched automatically.

Physical → PDKs shows installation status, layer types, routing pitch, width, preferred directions, corners, the cell count, compatibility issues and file integrity. Install or repair built-ins, validate, enable, disable or assign one to the project. Disable is workspace-wide and preserves old output. The API verifies files again before a job. To use a local checkout matching the pinned revision, run the following from the application root.

    python pdks.py install sky130hd --from-directory /path/to/OpenROAD-flow-scripts
    python pdks.py validate sky130hd
    python pdks.py disable sky130hd
    python pdks.py enable sky130hd

For an authorized local profile, use the inner JSON object of a built-in entry as the schema. Provide a distinct short key for each revision, relative source paths and matching SHA-256 values. Keep the same 15 worker filenames and port and power conventions. Additional verified entries under `models.*` and `devices.*` can inventory transistor models and device libraries. Digital jobs exclude these supplementary files. The registry does not run analog model validation. Only import reviewed profiles because the flow executes their Tcl and Python scripts inside Docker. Registration is an administrator CLI operation.

    python pdks.py register my_process_v1 --manifest /path/to/profile.json --from-directory /path/to/approved/files

Restart the API after registering a new key. Files are kept locally under eda/kits/key/revision. Registration checks file hashes and LEF sites, routing layers and cell references. Run a representative design to check the tool adapter. An arbitrary vendor kit requires porting to this schema. No raw kit upload or public directory sharing is provided.

The physical worker uses Yosys 0.52 with ABC, OpenROAD 26Q4-5229-g4460b8d2ae with OpenSTA and OpenRCX, and KLayout 0.30.14. The simulator uses Icarus Verilog 12.0. Installation instructions and test commands are in DEVELOPMENT.md.
