# ADR 0010: Workflow engine for Track C

- Status: accepted
- Date: 2026-12-03
- Task: 3.1

## Context

Track C needs a workflow engine that gives each step its own software environment, can be dry-run in GitHub Actions, and records what ran. The plan (section 12.5) says: "Recommend Snakemake unless there is a concrete reason for Nextflow". The rest of the repository is Python 3.12 with ruff, strict mypy and pytest (ADR 0002). Szonja develops on Windows 11 and CI runs on Ubuntu (task 0.3).

Facts were checked on 2026-12-03 against the sources below. Sources marked (h) were read for this task by the web-fetch helper, because direct requests to those sites timed out from this machine. Anything not found in a source is marked **unverified**.

## Comparison

| | Snakemake | Nextflow |
|---|---|---|
| Language of the workflow | Python-based rules; the docs install it with pixi, conda or pip [W1] | Groovy-based DSL; needs "Bash 3.2 (or later) and Java 17 (or later, up to 26)" [W3] |
| Per-step environments | `conda:` directive per rule, run with `--software-deployment-method conda` (`--sdm`) [W2]. Per-rule `container:` too, run with `--sdm apptainer` [W2] | Conda and containers per process. Not checked in detail for this ADR, because nothing below depends on it (**unverified**) |
| Windows | Install docs: "If you use Windows 10, you can set up the Windows Subsystem for Linux (WSL)". No native Windows route is described [W1] | "on Windows through WSL" [W3] |
| Fit with this repository | Same language and same tooling (pip, pytest). One more Python dependency | A second runtime (JVM) and a second language to lint and test |

Neither engine gives Windows users anything the other lacks: both point Windows users to WSL. So the operating system is not a reason to pick Nextflow. No other concrete reason for Nextflow came up: no nf-core pipeline is being reused and there is no cluster or cloud executor requirement in the plan. The plan's default stands.

## Decision

**Snakemake**, with one conda environment file per rule (`--sdm conda`).

## How it runs on Windows 11

The blocker is the tools, not Snakemake. Bioconda, where `bcftools` comes from, "supports only Linux (64-bit and AArch64) and macOS (x86_64 and ARM64)" [W4]. The bcftools recipe (latest 1.25) lists no Windows build [W5]. So per-rule conda environments cannot be built on native Windows.

| Route | Use | Notes |
|---|---|---|
| **WSL2 (Ubuntu), recommended** | Local development and full runs | Snakemake and conda/pixi installed inside WSL, as the Snakemake docs describe [W1]. Clone the repository inside the WSL file system (`~/...`), not under `/mnt/c/`. Reading files across the Windows boundary is slower, and Windows line endings can break shell scripts. The performance point is a general WSL property not checked against a source in this task (**unverified**); measured on 2026-12-15, see [ADR 0025](0025-windows-route-wsl2-only.md) |
| Docker image with Snakemake and conda inside | Alternative if WSL2 is not available | Snakemake's per-rule `container:` support runs through Apptainer [W2], which Docker Desktop on Windows does not provide. So this route runs the **whole** workflow inside one Linux container, with conda doing per-rule environments inside it. **Not supported** since 2026-12-15, never run: [ADR 0025](0025-windows-route-wsl2-only.md) |
| GitHub Actions, `ubuntu-latest` | CI | Native Linux, so Bioconda works. The tiny fixture runs here (phase gate) |
| Native Windows | Not supported | Bioconda has no Windows packages [W4]. Snakemake's own docs describe only WSL for Windows [W1] |

Task 3.2 confirms the local route by running it, as `prompts/phase-3.md` asks. This ADR only recommends WSL2.

## Trade-offs and known limitations

- Szonja's day-to-day tools (VS Code, the API, Streamlit) stay on Windows while the pipeline runs in WSL2. Two environments must be kept in step. The Track A integration in Phase 4 will call the pipeline across that boundary, or through a container.
- Snakemake 9 is current (docs show 9.27.2 [W1]). The deployment page uses `--software-deployment-method conda` [W2], while many older tutorials use `--use-conda`. Whether the old flag still works in 9.x was not checked (**unverified**). Pin the major version so the command line does not shift under us.
- Conda environment creation is slow the first time. CI should cache it; task 3.3 decides how.
- The plan's CI gate is `snakemake --dry-run`. The Snakemake testing page found no explicit guidance on `--lint` or dry runs in CI [W6]. `snakemake -n` appears in the deployment page in another context [W2]. Whether `--lint` should also run in CI is left to task 3.3 (**unverified** that `--lint` is documented in the current docs).
- Nextflow and nf-core are common in industry genomics teams. Not using them is a gap to be honest about in interviews; the reasons above are the answer.

## Dependencies

None added now. Task 3.2 or 3.3 will add Snakemake (and either conda or pixi) to the pipeline's own environment, not to the application's `pyproject.toml`, and record why.

## Sources

All retrieved 2026-12-03.

- W1. Snakemake installation (h): https://snakemake.readthedocs.io/en/stable/getting_started/installation.html
- W2. Snakemake "Distribution and Reproducibility" (h): https://snakemake.readthedocs.io/en/stable/snakefiles/deployment.html
- W3. Nextflow installation (h; https://www.nextflow.io/docs/latest/install.html redirects here): https://docs.seqera.io/nextflow/install
- W4. Bioconda home page (h): https://bioconda.github.io/
- W5. Bioconda bcftools recipe (h): https://bioconda.github.io/recipes/bcftools/README.html
- W6. Snakemake testing page (h): https://snakemake.readthedocs.io/en/stable/snakefiles/testing.html
