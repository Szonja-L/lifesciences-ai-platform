# ADR 0025: Windows route for the variant pipeline: WSL2 only

- Status: accepted (on Szonja's approval of the design, 2026-12-15)
- Date: 2026-12-15
- Task: 3.6

## Context

ADR 0010 chose Snakemake with one conda environment per rule and listed four ways to run it on
Windows 11. It recommended WSL2, said to clone the repository inside the WSL file system, and
marked the Docker route "not tried". Task 3.6 asks for the local route to be documented ("pipeline
runs in WSL or a container"). Plan section 7.1 describes Track C as "reproducible, containerised,
tested in CI"; the pipeline isolates its tools with per-rule conda environments and has no
container image.

Facts below were checked on 2026-12-15 on the development machine (Windows 11 Education
10.0.26300, WSL 3.0.5, 8 logical processors, 7 GB of memory in WSL) by running the commands.

- WSL2 route: written up step by step in
  [windows-wsl2.md](../../pipelines/variant_annotation/windows-wsl2.md) and followed in a new
  Ubuntu 24.04 WSL distribution with a normal user.
- Repository location: one fixture run, rule environments already built, took **738 s** with the
  repository below `/mnt/c` and **65 s** with a clone in the WSL file system. Both runs gave
  the 15 hashes in `expected_outputs.sha256`. It is one run each, and the machine is uneven (the
  same test file took 165 s and 407 s in two runs on 2026-12-15), so this supports the advice
  but not a ratio.
- Docker: Docker Desktop 29.4.1 is installed and running here, and it runs on WSL2 (the
  `docker-desktop` distribution is listed by `wsl -l -v`). Whether it can run without WSL2 was
  not checked.

## Decision

1. **WSL2 with Ubuntu is the only supported way to run the pipeline on Windows.** The repository is
   cloned inside Ubuntu, not below `/mnt/c`.
2. **A container route is not supported, and no Dockerfile is committed.** The row in ADR 0010 is
   changed from "not tried" to "not supported".
3. Native Windows stays unsupported (Bioconda has no Windows packages, ADR 0010).

## Why not a container

- It is not an independent route. On this machine Docker Desktop itself runs on WSL2, so a
  machine that cannot run WSL2 is not helped, and one that can run WSL2 does not need it.
- Trying it would need a Dockerfile (Miniforge base image, the Snakemake environment, the rule
  environments), a build and a fixture run inside the container. A rough estimate, not measured:
  20 to 30 minutes of this machine's time and 1 to 2 GB of disk.
- CI would not exercise it, so the file would go stale without a failing check. Building the image
  in CI would add to a `pipeline` job that has a five-minute limit (106 s on PR #8, cold).
- A route that has not been run must not be documented (CLAUDE.md rule 10 applies to claims in
  general): the README and the note say only what was run.

## What would change this

A requirement for a container image (plan 7.1 says "containerised"), or a user without WSL2. Then
write the Dockerfile, run the fixture and the tests in it, and decide how CI checks it; that is a
task of its own and a new ADR that supersedes this one.

## Consequences

- Plan 7.1's word "containerised" is not met in the strict sense; Track C is reproducible through
  pinned conda environments and hash comparison instead. Say so in interviews and in the evidence
  package for Phase 3.
- Windows users keep two environments: Windows for VS Code, the API and Streamlit, Ubuntu for the
  pipeline (ADR 0010). Editing the Ubuntu clone from Windows tools was not checked.
- The earlier timings in PROGRESS and in ADRs 0019 and 0023 were taken with the repository on
  `/mnt/c` and are the slow case.
