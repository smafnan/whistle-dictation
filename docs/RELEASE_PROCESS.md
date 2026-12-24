# Release process

Release artifacts contain the portable application and its dependencies. Source
control contains code, documentation, example settings, and build instructions.
Recordings, actual settings, logs, caches, local environments, and downloaded
models do not belong in a commit.

## Prepare a release

1. Update `pyproject.toml`, `src/whistle/__init__.py`, and `CHANGELOG.md`
   to the same version. Record validation and known limitations accurately.
2. Install pinned development dependencies with `Setup.ps1` on Windows AMD64.
3. Run lint and unit tests, native doctor, offscreen smoke, and relevant acceptance
   checks. Synthetic speech checks are available through `scripts/VerifySpeech.ps1`.
4. Build with `scripts/Build.ps1`. Keep the complete one-folder output together.
   The build bundles three models: Cactus Whistle (17 MB), Cohere Transcribe 2 Nano
   (0.53 GB) and Parakeet TDT 0.6B v3 (0.67 GB). CPU Whisper large-v3-turbo
   (1.62 GB) is not bundled; users download it and every other model on the
   Models tab of Settings. Cohere Transcribe 2 (2.35 GB) is not bundled either: a
   new copy fetches it by itself on its first start, on a PC that is sure to run
   it. The executable takes its icon from
   `assets/whistle.ico`; if the icon drawing changed, run `scripts/make_icon.py`
   before building.
5. Run the packaged smoke and doctor (the smoke must start no download and write
   no `data/model-download.json`), then assemble the ZIP with
   `scripts/PackageRelease.ps1`. Packaging excludes mutable `data/` and every
   model other than the three bundled ones (models added with
   `Build.ps1 -LocalModels` or downloaded into the build folder), and generates
   `SHA256SUMS.txt` alongside the ZIP.
6. Read the ZIP size the script prints. A release file must stay under 2 GiB, the
   limit of the release host; the script warns at that size but does not stop.
7. Build the Setup program with `scripts/BuildInstaller.ps1` (it needs Inno Setup 6).
   The script checks the ZIP of step 5 against `SHA256SUMS.txt` and unpacks it, so
   Setup installs exactly the files of the portable release, and writes
   `releases/Whistle-v<version>-windows-x64-setup.exe` with a `.sha256` file
   beside it. Never change `AppId` in `installer/Whistle.iss`: it is how a later
   version finds and replaces an installation.
8. Check the Setup program. It must refuse to install while Whistle runs. A silent
   installation into an empty folder (`/VERYSILENT /DIR=<folder> /LOG=<file>`) must
   hold the same files as the unpacked ZIP, and its Start menu entry and Run value
   must start that copy. Installing over it must keep `data/` and downloaded
   models. The uninstaller must take away the shortcuts, the uninstall entry and a
   start with Windows that points at that copy, and keep `data/` unless `/PURGE`
   is given. On a PC where Whistle is in use, `BuildInstaller.ps1 -NoRunningCheck`
   builds a twin for these checks; never publish the twin.

## Publish

Commit the reviewed source and documentation on `main` after the full test suite
and the linter have passed on that source; nothing runs them for you after a
push. Create an annotated `v<version>` tag. Publish a release from that tag with the
portable ZIP, its checksum file, the Setup program and its `.sha256` file as
assets. Use the corresponding changelog entry
as the basis for release notes, including the early-release status and remaining
manual desktop validation.

Do not overwrite an existing version's assets or move a published tag to different
source. Correct a published release with a new version. Tag creation, pushes,
and release publication are explicit maintainer actions; nothing publishes a
release automatically.

## Licenses and integrity

The bundle must include the project MIT license, upstream dependency license
resources, the model/runtime license, and the runtime manifest. For the bundled
models it must also include `licenses/Cohere-Transcribe-Apache-2.0.txt`,
`licenses/Cohere-Transcribe-NOTICE.txt` (from `models/COHERE-NOTICE.txt`) and
`licenses/Parakeet-CC-BY-4.0-NOTICE.txt`. `scripts/collect_licenses.py` copies
them during the build, and `scripts/PackageRelease.ps1` stops when one is missing.
Verify all local native artifacts before assembly. Upstream revisions and SHA256
pins are in `src/whistle/runtime.py`, `src/whistle/models.py`
and `docs/runtime-findings.md`.

The project does not currently provide reproducible byte-for-byte executable
builds or code signing: the executable and the Setup program are unsigned, so
Windows SmartScreen warns before it runs a downloaded copy. Dependency and model
pins support repeatable setup; build-tool metadata can still change the
executable hash.
