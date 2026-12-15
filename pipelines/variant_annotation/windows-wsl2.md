# Run the variant pipeline on Windows 11

One route, from a clean Windows 11 machine to a passing fixture run: WSL2 with Ubuntu, Miniforge,
and Snakemake in its own conda environment. It is the only supported route on Windows. The
tools come from Bioconda, which has no Windows packages
([ADR 0010](../../docs/decisions/0010-workflow-engine.md)), and a container route is not
supported ([ADR 0025](../../docs/decisions/0025-windows-route-wsl2-only.md)).

Checked on 2026-12-15 on Windows 11 Education (10.0.26300), WSL 3.0.5, 8 logical processors, 7 GB
of memory in WSL: steps 3 to 7 were run, in order, in a new Ubuntu 24.04 WSL distribution with a
normal user. Times on that machine, which is slow and uneven (read them as a size, not a promise):

| Step | Time |
|---|---|
| 4 Miniforge | 2 min |
| 5 Snakemake environment (`conda env create`) | 5 min |
| 6 First fixture run, which also builds the rule environments | 14 min |
| 7 `tests/workflow/test_variant_pipeline.py`, 33 tests | 9.5 min |
| 7 `tests/unit/test_variant_*.py`, 310 tests | 14 s |

Disk after the run: Miniforge 1.2 GB, rule environments 0.64 GB, repository 54 MB.

## 1. Install WSL2 and Ubuntu

In PowerShell as administrator:

```powershell
wsl --install Ubuntu-24.04
```

Restart if Windows asks. The first start of Ubuntu asks for a user name and a password: use a
normal user, not root. `wsl -l -v` should list `Ubuntu-24.04` with VERSION 2.

## 2. Open Ubuntu

Start "Ubuntu 24.04" from the Start menu, or run `wsl -d Ubuntu-24.04` in PowerShell. Everything
below is typed in that Ubuntu terminal. A fresh image already has `git` and `curl`.

## 3. Clone the repository inside Ubuntu

```bash
cd ~
git clone https://github.com/Szonja-L/lifesciences-ai-platform.git
cd lifesciences-ai-platform
```

Do not clone below `/mnt/c/` (the Windows drive). On this machine one fixture run took
738 s from `/mnt/c` and 65 s from a clone in the Ubuntu file system, with the same
environments already built (one run each, 2026-12-15; the machine's timings vary from run to
run, so read it as "much slower", not as a ratio).

## 4. Install Miniforge without `conda init`

```bash
curl -L -o ~/miniforge.sh https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash ~/miniforge.sh -b -p ~/miniforge3
```

`-b` answers every question with its default and does not edit `~/.bashrc`. Nothing in the shell
or in conda's configuration changes, so the pipeline's settings stay in one file (next step).

## 5. Create the Snakemake environment

```bash
cd ~/lifesciences-ai-platform
~/miniforge3/bin/conda env create -f pipelines/variant_annotation/workflow/envs/snakemake.yaml
```

Then write the three environment variables to a file and load it:

```bash
cat > ~/lsp-env.sh <<'EOF'
export PATH="$HOME/miniforge3/envs/lsp-variant-snakemake/bin:$HOME/miniforge3/condabin:$PATH"
export CONDA_CHANNEL_PRIORITY=strict
export SNAKEMAKE_CONDA_PREFIX="$HOME/.snakemake-conda"
EOF
source ~/lsp-env.sh
```

| Variable | Why |
|---|---|
| `PATH` | `snakemake`, `python` and `pytest` from the new environment, and `conda` from `condabin`, which Snakemake calls to build the rule environments |
| `CONDA_CHANNEL_PRIORITY=strict` | The same channel rule as CI. Snakemake 9.27.2 still prints its warning about it |
| `SNAKEMAKE_CONDA_PREFIX` | Where the rule environments are built (about 0.7 GB); inside Ubuntu's own file system |

Run `source ~/lsp-env.sh` in every new Ubuntu terminal before using the pipeline.

## 6. Run the fixture

```bash
cd ~/lifesciences-ai-platform
snakemake --snakefile pipelines/variant_annotation/workflow/Snakefile \
  --directory pipelines/variant_annotation --sdm conda --cores 2 \
  --config input_vcf=tests/fixtures/variants/chr22_30300000_30399999.7samples.vcf \
           sample_table=tests/fixtures/variants/7samples_ped_population.txt \
           reference_fasta=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz \
           reference_gff=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3
```

The first run builds the rule environments, which takes the longest. Then compare the 15 outputs
with the committed hashes; the command prints a line only if they match:

```bash
python pipelines/variant_annotation/workflow/scripts/output_hashes.py \
  pipelines/variant_annotation/results/chr22_30300000_30399999.7samples \
  --expected tests/fixtures/variants/expected_outputs.sha256 && echo "all 15 hashes match"
```

The results are in `pipelines/variant_annotation/results/`, which git ignores.

## 7. Run the tests

```bash
cd ~/lifesciences-ai-platform
pytest --noconftest tests/workflow/test_variant_pipeline.py
```

`--noconftest` is needed because `tests/conftest.py` imports the web application's packages,
which this environment does not have. The file runs the fixture, the hash comparison, a second run
that must give identical outputs, every rule alone, and runs that must fail.

```bash
pytest --noconftest tests/unit/test_variant_*.py
```

These run in the same environment: 310 passed in 14 s in the clean Ubuntu.

## Pitfalls found on this machine

| Symptom | Cause and fix |
|---|---|
| From Git Bash, `wsl ... /mnt/c/...` fails with a `C:/...` path | Git Bash rewrites paths that start with `/`. Set `MSYS_NO_PATHCONV=1` first. PowerShell does not do this |
| `wsl bash -c "echo $PATH"` prints the Windows `PATH`, or breaks on its spaces | `$PATH` is expanded by the Windows shell before Ubuntu sees the command. Put the commands in a script file and run `wsl bash /mnt/c/.../script.sh`, or type them in the Ubuntu terminal |
| The older Ubuntu on this machine runs as `root` (home `/root`) | A new install uses the user from its first start. The steps above use `$HOME` and were run as a normal user; nothing in them needs root |
| `snakemake: command not found`, or `conda` not found | The variables are per terminal. Run `source ~/lsp-env.sh`. Do not run `conda init` to fix it |
| `pytest` fails importing `fastapi` or `lifesciences_platform` | Add `--noconftest`, as in step 7 |
| Everything is slow | The repository is below `/mnt/c/`. Clone inside Ubuntu (step 3) |

## What was checked

Run exactly as written, by extracting the code blocks of steps 3 to 7 from this file: steps 4 to 7.
All 15 output hashes matched, all 33 workflow tests and all 310 unit tests passed, and
`~/.bashrc` had no conda block afterwards.

Not run as written:

- **Step 1.** The distribution was created with
  `wsl --install Ubuntu-24.04 --name lsp-clean --no-launch` and a normal user was added by a
  script, so the first-start prompt and a possible restart were not seen.
- **Step 3.** A copy of the working tree stood in for `git clone`, because the files of task 3.6
  were not pushed yet. The repository is public; the clone command itself was not run in a clean
  Ubuntu.

Not checked:

- Editing the Ubuntu clone from Windows tools (for example VS Code's WSL extension).
- Windows 10, other Ubuntu versions, other distributions, or a machine with less memory than 7 GB.
- A container (not supported, [ADR 0025](../../docs/decisions/0025-windows-route-wsl2-only.md)).
- The download of the full region and reference (README, "Download the input").
