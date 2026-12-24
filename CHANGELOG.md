# Changelog

Changes to Whistle are recorded here; until 0.6.0 the app was called Whistle
Dictation, and the entries of those versions keep that name. Versions follow semantic
versioning; the 0.x series is an early release while desktop compatibility is evaluated.

## [0.8.2] — 2026-12-24

A graphics driver that is slow once no longer costs a new copy its best model, and
an update with Setup leaves the desktop alone. The project's own files no longer
name an account or a hosting site, so the same files can be published anywhere.

### Fixed

- **A slow graphics check no longer rules a PC out.** On its first start a new
  copy asks the graphics driver whether the PC can run Cohere Transcribe 2, and
  waits at most 20 seconds. In 0.8.1 a driver that gave no answer in that time
  counted as "no graphics processor": the copy was marked as unsuitable and never
  asked again. Now no answer decides nothing about the download. The app starts
  on Parakeet v3, which needs no graphics processor, and asks again at the next
  start, on three starts in all, as for a download that failed. A model that is
  already in the folder waits for the answer in the same way.
- **Setup no longer puts a deleted desktop icon back.** The desktop icon is
  offered on a first installation only, like the start with Windows; an update
  leaves both as they are.

### Changed

- The licence names "Whistle contributors" as the copyright holder.
- The documents no longer link to one hosting site. The README, the security
  policy, the contributing guide and the troubleshooting guide say "the Releases
  page of this repository" and "the issue tracker of this repository".
  `pyproject.toml` has no project links, and this changelog no longer ends with
  links to the versions. Credits for other people's work keep their links.
- The configuration for test runs on every push and the templates for issues and
  proposed changes are no longer part of the project. Nothing runs the tests
  after a push: the full suite and the linter are run on the source before a
  release, as `docs/RELEASE_PROCESS.md` says.

### Not changed

- A copy that 0.8.1 has already marked as unsuitable stays so. Afterwards the app
  cannot tell a slow driver from a missing one, and it starts no 2.35 GB download
  in a copy whose owner may have chosen a model since. Use **Download** under
  **Settings → Models** there.
- The model a start without an answer begins on. When the first-run guide is
  finished on such a start, Parakeet v3 is saved as the model in use and stays it
  until Cohere Transcribe 2 has arrived. On a PC whose graphics processor has
  room for Nano only, the app does not move to Nano by itself afterwards: choose
  it under **Settings → Models**.
- Dictation, the models, the four designs and the settings file are as in 0.8.1.

### Checked on the development laptop

- **763 automated tests and 19 subtests pass** from source, and Ruff is clean. The
  new tests cover a graphics check without an answer on two starts and with one
  on the third (the download starts), three starts without one (given up), and a
  model that is already in the folder.
- The release ZIP, unpacked into an empty folder: the doctor passed and wrote
  nothing, the offscreen start test passed in each of the four designs and
  downloaded nothing, and a synthetic clip was transcribed.
- The published Setup program of 0.8.1 installed into an empty folder, its
  desktop icon deleted and its start with Windows switched off, then the
  published Setup program of 0.8.2 over it: the icon stayed away, the start with
  Windows stayed off, the settings were unchanged, a model folder added
  afterwards was kept and a left-over runtime file was gone. With the icon put
  back, the uninstaller removed it together with the Start menu entry.
- The published Setup program of 0.8.2 installed into an empty folder: all 2,208
  files equal to the unpacked ZIP; the Start menu entry, the desktop icon and the
  Run value start that copy; the doctor and the offscreen start test pass there;
  the uninstaller with `/PURGE` leaves nothing. It is the first time the
  published file itself, not a twin of it, was installed from start to finish.
  All of these installations ran silently.
- The published Setup program refuses to install while Whistle runs (exit code 1,
  nothing written).
- Setup over an installation, looked at with a stand-in payload built from the
  same script: the page "Ready to Install" and the last page, and no page with
  the two boxes.
- The unpacked release, searched also inside the program file: an account name
  or a link to a hosting site occurs only in the credits for other people's work
  and inside other people's components.

### Not checked

- A graphics driver that is really slow: the new path was tested with stand-ins
  for the driver's answer.
- Setup's pages on a first installation: they are as in 0.8.1 and were not looked
  at again.
- A model download with this build; the downloader is as in 0.8.1.
- A PC other than the development laptop, Windows 10, and Windows SmartScreen:
  both downloads are unsigned, so Windows warns before it runs them.

## [0.8.1] Setup program — 2026-12-24

Version 0.8.1 can now be installed with a Setup program, beside the portable ZIP.
The app itself is unchanged: Setup installs exactly the files of the 0.8.1 ZIP.

### Added

- **`Whistle-v0.8.1-windows-x64-setup.exe`**, added to the 0.8.1 release. It
  installs for the current user, without administrator rights, into a folder the
  app may write to (`%LOCALAPPDATA%\Programs\Whistle` unless another is chosen),
  because Whistle keeps its settings and models beside its program file.
- Setup adds a Start menu entry. A desktop icon and **Start with Windows** are two
  boxes, ticked; they write the same entries the app's own Settings read, so the
  ticks under **Settings → Advanced** agree with them. Start with Windows is
  offered on a first installation only: a later one leaves it as it is.
- Setup and the uninstaller ask to quit a running Whistle first and say where its
  tray icon is; nothing is closed behind the user's back.
- Installing over an installation keeps `data/` and every downloaded model, and
  clears the old version's runtime files first.
- The uninstaller removes what Setup installed, the shortcuts and a start with
  Windows that points at this copy. It asks before it deletes settings, history
  and downloaded models; a silent run keeps them unless `/PURGE` is given.
- `scripts/BuildInstaller.ps1` builds the Setup program with Inno Setup 6 from the
  release ZIP, after checking the ZIP against `SHA256SUMS.txt`, and writes a
  `.sha256` file beside it. `installer/Whistle.iss` is the script;
  `scripts/make_installer_art.py` draws Setup's two pictures from the app's mark.

### Checked on the development laptop

- The published Setup program refuses to install while Whistle runs (exit code 1,
  nothing written).
- A twin that differs only by not checking for a running Whistle, installed
  silently into an empty folder: all 2,208 files equal to the unpacked ZIP; the
  Start menu entry, the desktop icon and the Run value start that copy; the
  packaged doctor and the offscreen start test pass there.
- The twin installed over that copy: settings unchanged, a model folder added
  afterwards kept, a left-over runtime file gone, a start with Windows that had
  been switched off still off.
- The twin's uninstaller, silently: shortcuts, Run value and uninstall entry gone,
  `data/` and the added model kept; with `/PURGE` they are gone too, and a Run
  value that starts another copy is left alone.
- Setup's pages for the folder, the two boxes, the summary and the end, its
  message about a running Whistle and the three messages of the uninstaller,
  looked at with a stand-in payload built from the same script.

### Not checked

- The published file installed from start to finish: every installation used the
  twin, because Whistle was in use on the PC.
- A PC other than the development laptop, and Windows 10.
- Windows SmartScreen and company policies: the Setup program is unsigned, so
  Windows warns before it runs a downloaded copy and may block it.

### Known limitation

- Installing over an installation puts the desktop icon back when the user had
  deleted it.

## [0.8.1] — 2026-12-23

A new copy gets the most accurate model by itself. Cohere Transcribe 2 (2.35 GB)
is too large for the release ZIP, so the app fetches it on its first start, on a
PC that is sure to run it, and starts using it when it is there. **This is the
first time the app goes online without a click**; the entry says exactly when it
does and how to stop it.

### Added

- **Cohere Transcribe 2 comes by itself.** On the first start of a copy that has
  no settings yet, when the graphics driver of the PC reports enough memory for
  the model (its size plus 20 %, about 2.8 GB) and the disk has room for it and
  1 GB to spare, the app downloads the model from Hugging Face in the background,
  without asking. Dictation works meanwhile with the bundled model. When the file
  has passed its checksum and no dictation is running, the app starts using it
  and says so. A model that cannot start on the PC gives way to the one before,
  which is then kept.
- **Progress, and a way to stop, in four places**: the first-run guide (**Stop**),
  the line under the status in every design ("37 % of Cohere Transcribe 2
  downloaded"), the tray menu (**Stop the download**) and **Settings → Models**
  (**Cancel**). With the window closed, a tray message says that the download has
  started.
- **When it does not happen**: on a PC without a suitable graphics processor, with
  one that is too small, or with a driver that does not say how much memory it
  has; in a copy that already has settings, so an update keeps the model in use;
  after the download was stopped; after the user chose a model; after three starts
  on which it failed; and in the offscreen start test.
- **Partly downloaded** models on the Models tab: **Continue download** goes on
  from where the download was, and **Remove** deletes the partial files.
- `data/model-download.json` records what became of the first download. It is a
  file of its own, so `data/settings.json` has no new field and older versions
  can still read it.

### Changed

- The **Download…** button of the first-run guide fetches the model in the
  background and the app uses it when it is there. Before, the button opened
  Settings, and the model had to be saved there.
- A download goes on when Settings is closed. Before, closing Settings asked
  whether to cancel it. Quitting the app ends a download; the next one goes on
  from the bytes that are there.
- Downloads use plain HTTPS instead of the hub library's Xet transport. With Xet a
  download that was stopped started its file again from zero, and a cache was kept
  in the user's profile folder; now the partial file is continued and everything
  stays in the app's folder. A Hugging Face account token stored on the computer
  is no longer sent: the models are public.
- A download whose bytes fail the checksum has those files removed, so that the
  next download fetches them again. Before, they stayed and **Download** kept them.
- While a model is downloaded, the sentence at the foot of the window reads
  "Voice and text stay on this computer." instead of "Nothing leaves this
  computer.".

### Fixed

- Download progress stayed at 0 % when the app's folder had a long path: the
  partial file has a name of about 110 characters, and beyond 260 characters
  Windows refused to give its size. Such a partial download could not be removed
  either.

### Checked on the development laptop

- **759 automated tests and 19 subtests pass** from source, and Ruff is clean. No test can reach the real
  downloader: a stand-in that fails takes its place in every test.
- The real download process, driven by the app's controller in a scratch folder
  with a stand-in for the speech engine, in the environment the app sets up
  (`HF_HUB_OFFLINE=1`): it started by itself, showed its progress, ended when the
  app quit, went on from the same bytes at the next start (52 MB to 84 MB), ended
  for good after **Stop**, and was not started again.
- The same harness to the end: after a quit the download went on, finished and
  passed its SHA256; the controller switched to Cohere Transcribe 2, saved it and
  restarted the engine, and the next start had nothing left to do. To save
  traffic the middle of the file was copied from a verified local copy, after the
  42 MB that had been downloaded were found equal to it; the last 150 MB came
  over the resumed connection.
- The downloader on its own: stopped at 220 MB, a second run reached 294 MB after
  12 seconds. With Xet, 89 MB fell back to 18 MB.
- The home page and the first-run guide of the four designs with a download in
  progress, rendered through the real widgets at 820×600 and 980×720 and looked
  at; the percentage was changed on an open window in each design and moved.
- A packaged copy built from this source into a scratch folder: the doctor and
  the offscreen start test passed, the start test in each of the four designs,
  and the start test started no download and wrote no
  `data/model-download.json`. Its own `--download cohere`, the command
  the app runs, was stopped after 30 seconds at 262 MB and run again: it finished
  the 2.35 GB with exit code 0, and the doctor then picked Cohere Transcribe 2 and
  loaded it on the Intel Arc 140V in 5.7 s.

### Not checked

- The windowed first start of a packaged copy with the download running from
  start to finish in one piece: the window, the tray menu and the switch were
  driven through the controller offscreen, and the packaged program's download
  and the loading of the downloaded model were run from the command line.
- A PC other than the development laptop (Intel Arc 140V, 16 GB): the rule is the
  memory the driver reports, nothing else. On a weak graphics processor with
  enough memory the larger model may answer more slowly than Nano; **Settings →
  Models** goes back.
- A metered connection. The app cannot tell one from another; the download is
  2.35 GB.
- A first start without a connection, on a real PC: tested with a stand-in for the
  download process only.

## [0.8.0] — 2026-12-23

Four designs to choose from. A design is a whole look: the window, the floating
pill, the buttons, the key, the navigation, the tray icon and the mark. The app
starts in **Sand**, the look of 0.7.0, and the three new designs are one click
away. The speech models and the way dictation works are unchanged.

### Added

- **Chrome.** A pale studio in which one word stands in polished chrome and says
  what the app is doing: *speak.*, *listening*, *writing*, *written.*, *copied.*,
  *loading* or *stopped.* The pointer turns the light on the metal, and while the
  microphone is on, the floor under the word glows red.
- **Departures.** A split-flap board in a steel frame on brushed aluminium. Your
  key, the state and your last dictation are set in flaps that turn over letter by
  letter, and a lamp on the board says *Your key*, *On air*, *One moment*, *Done*
  or *Attention*.
- **Terminal.** An airport sign in emerald with white pictograms: your key at
  gate-number size, a plate for each state, and a row of small signs for what the
  key does.
- **Sand**, the window of 0.7.0, unchanged: gold sand on a night plate. A new copy
  starts in it, and a copy that comes from an older version keeps it.
- **A switch.** **Design**, at the right end of the navigation, opens the list of
  the four, with the one in use marked. The tray menu has the same list, and so
  has **Settings → Output → Design**. The window, the pill and the tray icon change at once and the choice is
  remembered. The design cannot be changed in the middle of a dictation.
  `--design <name>` starts the app in a design.
- **A pill for each design**: a chrome capsule, a row of flaps, a green sign, and
  the dark pill with grains of sand.
- **A mark for each design**: a chrome whistle on a graphite tile, a W on a flap
  with a lamp, a white whistle on emerald, and the W of sand. Each has a second
  form for the tray while the microphone is on; Chrome's tile turns red. The window
  and the tray wear the mark of the design in use; the program file wears Sand's,
  as before.

### Changed

- A dictation that could only be copied is called **Copied** in the three new
  designs (*copied.* in Chrome, *COPIED · CTRL+V TO PASTE* on the board), not
  *Written*.
- The window is told how a recording ends, so that the three new designs say *Press
  your key to finish* during the microphone test and in hands-free, where no key is
  held, and *Let go to finish* only while a key is held.
- The list of models beside **Re-transcribe** says *No speech model installed*
  when it is empty.
- A speech engine that has stopped shows as a problem in the window until it runs
  again, in every design. Before, the window went back to its resting look after a
  few seconds while the status still said that the engine had stopped.
- **Appearance** (dark, light, match Windows) belongs to the Sand design. Chrome,
  Departures and Terminal each have one appearance, and Settings shows the row
  only while Sand is chosen.
- `data/settings.json` has a new field, `design`. Files from older versions load
  with Sand. Version 0.7.0 and older do not know the field and refuse to start
  with a file that has it (*Unknown settings: design*): remove that line to go back.

### Checked on the development laptop

- **732 automated tests and 19 subtests pass** from source, and Ruff is clean.
- A packaged copy built from this source into a scratch folder passed the doctor
  and the offscreen start test in each of the four designs, and its first
  `settings.json` named Sand.

### Not checked by hand

- Every design was rendered through the real widgets in every state, at 820×600,
  980×720 and 1500×900, and looked at, together with Settings, Quick check and
  Compare models. Hover, press and keyboard focus were drawn from simulated events
  and not tried with a real pointer or keyboard.
- Chrome casts its words on a second thread on a real screen. That path ran in
  the tests on Qt's offscreen platform only.

### Developer notes

- `src/whistle/designs/`: `base.py` (what a design is: `Design`, `Scene`,
  `PillLook`, `NavLook`, the `Facts` a scene is given), one module per design, and
  `kit.py`, `marks.py` and `metal.py` for what they share. `designs.use(name)`
  chooses, `designs.active()` is what the window, the pill and the controls ask.
- One `MainWindow` and one `Indicator` serve all four. A design that gives a
  `scene` paints the home page itself and seats the window's own buttons in it;
  Sand gives none and the window draws the plate as before.
- `scripts/preview.py` writes `docs/design-<name>.png` for each design and copies
  the default design's picture to `docs/app-preview.png`. `scripts/make_icon.py`
  writes `assets/whistle.ico` from the default design's mark.
- A scene builds its words from `Facts`; `base.aside` and `base.line` give the
  sentence and the model for the status row without repeating what the heading or
  the picture already say. `Facts.ends` and `Facts.escape` say how a recording ends
  and whether Escape cancels. A design may draw the last line of the window under
  the first-run guide (`FOOT`, `paint_foot`), make its pill two lines high
  (`PillLook.height`) and run the names of the bar to the edges (`NavLook.column`).
  Buttons name a pictogram for their action in the `sign` property.
- `tests/test_designs.py` runs every design through every state and window size,
  checks the contrast of every text pair in each palette, and paints each pill,
  button, key and navigation. `tests/conftest.py` puts Sand on before each test.

## [0.7.0] — 2026-12-23

A new name, a mark of its own and a new window. The floating pill, the speech
models and the way dictation works are unchanged.

### Changed

- **The app is called Whistle.** The window, the tray, the Start menu entry, the
  messages and the documentation say Whistle. The program is `Whistle.exe`, the
  build folder `dist\Whistle`, the build recipe `Whistle.spec` and the release
  archive `Whistle-v<version>-windows-x64.zip`. The Python package
  (`python -m whistle`), the command and the repository are called `whistle`;
  they were `whistle_dictation` and `whistle-dictation`. Links to the old
  repository address are forwarded.
- **The window is the plate.** The sand now fills the window from edge to edge,
  and your key stands in the middle of it, in a clearing whose edge the sand draws.
  Along the lower edge the sand comes to rest on one line. Below it, on the plain
  window, are the status, the last dictation and the figures, without boxes. The
  plate is tall on the home page and becomes a ribbon above the history and above
  the first-run guide.
- **A string instead of a sidebar.** One string runs across the top of the window.
  It swings in a loop under the page you are on, the loop travels when you change
  page, and the pointer plucks the string under a name. Home and History are on the
  left; Settings, Quick check and Compare models on the right. Settings uses the
  same string for its tabs.
- **The light theme has its own plate**: dark sand on a pale ground. The pill stays
  dark in both themes.
- Settings, Quick check and Compare models have no boxed cards any more: their rows
  are separated by a thin line. The window of the model comparison is titled
  **Compare models**, and the Settings window **Settings**.
- The 17 MB model is listed as **Cactus Whistle**, so that it is not taken for the
  app. Its identifier in `settings.json` is still `whistle`.
- The Windows AppUserModelID is `Whistle.App`. Windows treats that as a new program:
  a taskbar pin of Whistle Dictation does not carry over, so pin Whistle again.

### Added

- **A mark.** A W drawn as a standing wave, with a full stop after it: sound,
  then writing. It is the icon of the program, the window and the tray. Small sizes
  use a bold cut, medium sizes add the other end of the wave's swing, and large
  sizes are drawn in grains of sand.
- **The sand draws the mark** once after each start, the first time the key is on
  show: when the window first opens (also while the speech model is still loading),
  or when the first-run guide is finished. It holds the mark for a moment and then
  makes room for the key. Starting a dictation lets go of the mark at once, and with
  animation switched off the key is there from the beginning.
- **Coming from Whistle Dictation.** A Start menu entry or a *Start with Windows*
  entry that the old name left for this copy of the app is renamed the first time
  Whistle starts. An entry whose program no longer exists is removed, and an entry
  of another copy that still exists is left alone. Only one copy runs at a time,
  old or new: if Whistle Dictation is still running, Whistle says so and asks you to
  quit it from its tray menu.

### Developer notes

- `brand.py` holds the mark: its geometry, the three cuts and the icon.
  `scripts/make_icon.py` writes `assets/whistle.ico` from it.
- `plate.py`: `SandField.clearings` and `form()` (grains asked to lie in a shape),
  `Plate(framed=False)`, `set_clearings`, `show_mark` and `set_day`.
- `widgets.py`: `StringNav`, `StringNote` and `StringTabs` replace `NavRail` and
  `NavButton`; `KeyCap` takes a scale and `StatNumber` an inline form.
- The single-instance lock and the control pipe keep the names they had
  (`Local\WhistleDictation.SingleInstance`, `WhistleDictation.Control.<user>`), so
  that an old and a new copy never run side by side. The pipe answers the new
  word `version`; a copy older than 0.7 hangs up without answering, which is how
  Whistle recognises it.

## [0.6.0] — 2026-12-22

The portable app, built and checked: it starts on the fast GPU model, offers the
more accurate one, and every screen has had a polish pass.

### Added

- **A Start menu entry.** **Settings → Advanced → Windows → Show Whistle Dictation in
  the Start menu** writes (or removes) a shortcut for the current user that points
  at this copy of the app. After you move the folder the box is no longer ticked:
  tick it again and save, and the entry points at the new place.
- **An application icon.** The executable, its windows and the taskbar now show the
  ring-and-dot mark of the tray icon (`assets/whistle.ico`, drawn by
  `scripts/make_icon.py`), and the windows group under their own taskbar button.
- **The first-run guide offers the better model.** When the graphics processor could
  run a model that is ranked above the one in use and is not downloaded, the guide
  says so in one line with a **Download…** button. It opens **Settings → Models**,
  downloads the model and selects it; **Save** starts using it. The offer is shown in
  the guide only.
- **Choosing a model where you see it.** Every downloaded model in **Settings →
  Models** has a **Use this model** button, the best one for this computer is marked
  **Best for this PC**, and a GPU model this computer cannot run says so and offers
  no download.
- **History rows that say more.** Each dictation shows its time (its date, for an
  earlier day), its words, the model, how many seconds were spoken and how long the
  writing took; a small label marks hands-free, re-transcribed and not-inserted
  entries. An empty history says what will appear there.

### Changed

- **The portable build bundles Cohere Transcribe 2 Nano and Parakeet v3** (and the
  small Whistle model) in place of Whisper large-v3-turbo for the CPU. A fresh copy
  starts on Nano on a computer with a suitable GPU and on Parakeet otherwise, where
  0.5.0 would have started on the CPU model. On the development laptop (Intel Arc
  140V) the text of an 8-second dictation comes after about 0.2 s with Nano and
  about 5 s with that CPU model. The ZIP stays under the 2 GiB limit for a
  release file; every other model is one click away in **Settings → Models**.
- **Rebuilding keeps what a build has collected.** `scripts\Build.ps1` moves the
  `data` folder and downloaded models of an existing build aside and puts them back,
  and refuses to build while the app is running from the output folder.
  `-LocalModels` links every model of the project into the build.
- **The first dictation after loading is as fast as the later ones.** While loading,
  a GPU model now also runs once on 28 seconds of silence, the longest piece a
  dictation is cut into. With Cohere Transcribe 2 the text of the first dictation
  came 1.9 s after an 8-second recording before and 0.3 s now; loading takes about
  0.6 s longer. Nano was fast both ways.
- **The doctor checks the model the way the app runs it.** `--doctor` loads the model
  once, inside the speech worker with its deadlines, and gives it a second of faint
  noise; it no longer loads the model in its own process as well.
- **A first-start fallback only goes down the list and is saved at once.** When the
  model the app picked cannot start, the next installed model below it is tried and
  written to the settings immediately, so quitting during that load cannot bring the
  failed model back at the next start.
- **The Models tab and the first-run guide never wait for a graphics driver.** What
  the GPU can run is asked once, in the background, when the app starts; they use
  the answer when it is there. Only the very first start, which has to pick a model,
  waits for it.
- **Start with Windows and the Start menu entry are about this copy of the app.**
  Their boxes are ticked only when the entry starts the copy you are looking at.
  An entry left by a copy in another folder shows as unticked (before, **Start with
  Windows** showed as on for any entry), and ticking it replaces that entry.
- **Compare models** marks and selects the model with the fewest words wrong, aligns
  its numbers and names a model that could not run in the line above the table.
- Checkboxes draw a tick; **Save** and **Use selected model** are the main buttons.
- Both lock files pin ten more packages that were installed without a pin
  (annotated-doc, certifi, httpcore, httpx, markdown-it-py, mdurl, pyreadline3,
  rich, shellingham, typer).
- The portable build ships the Cohere Transcribe licence and notice files.

### Fixed

- **Model downloads work in a release ZIP.** Packaging leaves out key and certificate
  files so that no secret can slip into a release, and that also removed the public
  list of certificate authorities, without which no model can be downloaded. That
  one file is now kept, and packaging stops when it is missing.
- **`scripts\Build.ps1` works when its output is redirected to a file.** Windows
  PowerShell 5.1 treated the progress lines of the build tool as errors and stopped
  at the first one.

### Checked on the development laptop (Intel Arc 140V GPU)

- **638 automated tests and 19 subtests pass** from source, and Ruff is clean.
- **End to end without a microphone, with the app run from source.** Recorded speech
  was played into a virtual audio cable that the app recorded as its microphone,
  with English and German both ticked. This is the **Test microphone** path, so nothing was typed. An 8-second
  and a 24.5-second English clip and a 19-second German clip came back with 0 of
  15, 0 of 64 and 0 of 32 words wrong, in the language spoken, with Cohere
  Transcribe 2 and with Nano. The text was there 0.2 to 0.6 s after stopping with
  Nano and 0.3 to 0.8 s with Cohere Transcribe 2. Three clips show that the path
  works; they do not measure accuracy, for which see 0.5.0 below.
- **A first start with only the portable models**, from source in a scratch folder:
  the graphics driver had answered after 1.2 s, the app picked Nano and was ready,
  and the guide offered Cohere Transcribe 2 with **Download 2.4 GB…**.
- **The portable build.** `scripts\Build.ps1 -LocalModels` ran with every stream
  redirected; a file in `data` and the models already in the build folder were
  still there afterwards. With Cohere Transcribe 2 selected, `--doctor` and
  `--smoke-test` passed; the speech worker was ready 5.7 s after start. Each of the
  eight models was then selected in turn: the doctor loaded it in the speech worker
  and named it in its report, and `--transcribe` wrote a recorded English sentence
  with 0 of 15 words wrong.
- **The release ZIP** is 1.16 GB. Unpacked into an empty folder, `--doctor` picked
  and loaded Nano in 2.2 s, `--smoke-test` passed and saved that choice (worker
  ready 1.9 s after start), `--download whisper_small` fetched and verified the
  0.49 GB model, and `--transcribe` wrote a recorded English sentence with 15 of 15
  words right in 0.11 s. Parakeet v3, on which a computer without a suitable GPU
  starts, Whistle and the downloaded Whisper small loaded and wrote the same
  sentence there too. The download left nothing outside the app folder.

### Not yet checked by hand

- Typing and pasting into real applications, a physical key press and a live
  microphone. No check above types anywhere or opens a real microphone: run
  **Quick check** once.
- The built program started as a window: the checks above start it offscreen. That
  leaves its tray icon, the taskbar icon and the Start menu entry to look at.
- Recording in the built program. Its checks load every model and transcribe a
  recorded file; the recording through the virtual cable was made with the app run
  from source, and the doctor only lists the microphones.
- The offer in the first-run guide with a real download through the Settings
  window. The download command it starts was checked on its own.
- A computer without a suitable graphics processor, which should start on Parakeet,
  and graphics processors from AMD or NVIDIA: only an Intel Arc 140V was tested.

## [0.5.0] — Unreleased

One key, two languages, hands-free dictation and a new, animated interface.

### Added

- **One-key dictation.** The default shortcut is now **Right Ctrl** on its own: hold
  it and speak, let go and the text is written. Any single key from a fixed list
  (Right Ctrl, Right Shift, Caps Lock, Pause, Scroll Lock, Insert, Menu, the Copilot
  key, Home, End, Page Up, Page Down, F1 to F24) can be used, chosen by pressing it
  in **Settings → General → Press a key**. Key combinations still work.
  A single key is read through a low-level keyboard hook whose callback only queues
  the event; a modifier key used this way still works in shortcuts such as
  Right Ctrl+C, which simply cancels the recording.
- **Hands-free dictation.** Double-tap the key and keep talking: each sentence is
  written when you pause (0.9 seconds by default) while the microphone keeps
  listening. Press the key once to finish; hands-free also ends after a minute of
  silence. Enter is never pressed in this mode, and Escape discards what is not yet
  written. A single short tap is discarded with a hint.
- **Several languages with one key.** Tick the languages you dictate in (English,
  German, French, Spanish, Italian, Dutch, Polish). With more than one, each
  dictation is written in the language that was spoken: recognition is kept inside
  the ticked languages and a text check settles what the recognizer leaves open.
- **Cohere Transcribe 2 and Cohere Transcribe 2 Nano on a GPU** through
  transcribe.cpp 0.6.0 (MIT), the engine the Handy dictation app uses. Both are Q8_0
  GGUF conversions of Cohere Labs' speech models (about 2.35 GB and 0.53 GB), pinned
  and SHA256-checked before loading like every other model, and recognise 14
  languages, including all seven you can tick here. They run through Vulkan on any
  GPU with a Vulkan driver; only an Intel Arc 140V has been tried. Setup downloads
  Nano on a computer with such a GPU; the full model is downloaded from
  **Settings → Models** (or with `--download cohere`). On first start the app picks
  the most accurate GPU model that is installed and can run; a model downloaded
  later is chosen under **Settings → General → Speech model**.
  Both write punctuated, capitalised text. They take no vocabulary prompt and do not
  report the language they heard, so, as with Parakeet, dictionary words are
  applied after recognition by near-miss correction, and with several languages
  ticked the app decides from the text. They cannot translate. The voice filter runs
  before decoding: without it, both models write a stock phrase such as
  "I'm not sure." for pure digital silence when a language is given.
- **Whisper large-v3-turbo on an Intel GPU** through OpenVINO (INT8, 828 MB, pinned
  and SHA256-checked like every other model). On first start it is chosen when an
  Intel GPU and the model are present and neither Cohere model can be used. A style
  prompt in the user's languages gives punctuated, capitalised text.
- **New interface, built around a plate of sand.** A pure tone makes sand on a
  vibrating plate settle into a figure (a Chladni figure); the home page shows that
  plate. Your voice shakes the grains, a pause lets them settle into a new figure,
  the pointer pushes them aside and they run back behind it, the figure travels
  sideways while the text is written, the sand turns to ice in hands-free mode,
  and it falls when something goes wrong. Deep indigo and gold, Bahnschrift for
  display type. Dark by default; a light theme and *Match Windows* are in Settings
  (the plate is dark in every theme).
- **Motion that answers you.** Buttons carry a light that follows the pointer and
  give when pressed; the key on screen goes down with your real key; rail entries
  and numbers grow heavier under the pointer; the page marker slides; numbers count
  up; pages fade in. All of it is switched off when Windows has *Animation effects*
  off, and nothing is drawn while the window is hidden. In a maximised window the
  home page keeps a readable width in the middle.
- **The overlay pill** has a ribbon of grains that follows the microphone, a wave
  that runs along it while the text is written, and grains that settle into a tick.
  It fades and slides into place, and has distinct states: listening, hands-free,
  writing, inserted, not inserted. With several languages the pill shows which one
  was written. The pill can sit beside the text cursor in applications that report
  one.
- **First-run guide** on the home page: your key, your languages, and a box to try
  dictation in.
- **Quick check**: a dialog that tests, for real, that Windows delivers the key,
  that the microphone hears you, and that typing and pasting reach a text field and
  the clipboard is put back. Its results can be copied as text for a bug report.
- **Write the last dictation again** with Alt+Shift+Z (configurable, can be turned
  off) when text landed nowhere, and an overlay message that says so.
- More ways to deliver text: paste with Ctrl+Shift+V or Shift+Insert, or copy only.
- Local statistics (words today and in total, words a minute, minutes saved) kept
  as numbers only in `data/stats.json`.
- `--download-gpu`, which setup runs, downloads Cohere Transcribe 2 Nano when the
  computer has a GPU with a Vulkan driver and the Intel-GPU Whisper model when it
  has an Intel GPU; an Intel Arc laptop gets both.

### Changed

- Default shortcut: Right Ctrl with "hold to talk, double-tap for hands-free"
  (previously Ctrl+Alt+Shift+Space with hold-or-tap). Existing settings files keep
  their shortcut.
- A dictation started where no text field can be identified is no longer refused:
  it is recorded, and the text goes to the field that has the keyboard when it is
  ready. Store apps, whose content lives in a child window of another process, and
  windows that report no focused control are now valid targets. The checks before
  inserting (same window, same control, same process) are unchanged.
- Personal-dictionary matching ignores accents, so entries with umlauts match.
- History rows show the time, a note and the text; the model is shown under the
  transcript. Cancel and Retry are only on screen when they apply.
- OpenVINO's optional telemetry package is installed as a dependency of OpenVINO but
  is never imported: the import is blocked before OpenVINO loads.
- First start (no settings file yet) takes the first installed model this computer
  can run, in this order: Cohere Transcribe 2, Cohere Transcribe 2 Nano, Whisper
  large-v3-turbo on the Intel GPU, Whisper Turbo on the CPU, Parakeet v3, Whisper
  small, Parakeet v2, Whistle. A fresh install on an Intel Arc laptop therefore
  starts with Nano. Existing settings files keep their model.
- The GPU check runs once per app run in a short-lived separate process, so no
  graphics driver loads into the tray app and a driver fault cannot take it down;
  the checks of one run share at most 20 seconds of waiting.
  For the Cohere models it accepts a separate or built-in GPU with a Vulkan driver,
  a separate one first, that has room for the model plus 20 % working space; a
  driver that does not report its memory is trusted. The Intel-GPU Whisper model
  still needs an Intel GPU. Messages say "GPU" instead of "Intel GPU" where they
  cover both.
- If the GPU model picked at first start cannot load (an untested driver, too
  little graphics memory), the app loads the next model in the order above and says
  so in the status line; a dictation waiting for the model is kept for the new one,
  and history names the model that wrote it. Once the new model runs it is saved,
  so later starts do not try the failed one again. A GPU model the app picked is
  saved once it has run, so a later failure there (for example while a game holds
  the graphics memory) shows the error with Retry instead of switching models. Until the model the app picked
  has run once, the settings file marks it as automatic (`automatic_model`), so
  quitting during the first load does not turn it into a fixed choice. A model you
  chose yourself, including choosing the one already loading, or one that has
  already run, is never swapped. Saving the model this way writes only the model,
  never a shortcut given for one launch.
- `--doctor`, which Setup runs, checks the model a first start would pick when
  there is no settings file yet, and a saved pick of the app's that has not run
  yet the same way (otherwise the saved model, as before). It tries
  GPU models in the speech worker first, as the app loads them, so a driver that
  crashes or hangs cannot stop the check; it moves on the same way and lists the
  GPU models that failed.
- A Cohere model with too little graphics memory, while loading or while writing a
  long dictation, says so and names what to choose instead: Nano for the full
  model, a CPU model for Nano. When the engine stops a run early (too long, or
  repeating itself), the text recognised up to that point is kept. Messages that
  suggest another model name it as the model list shows it and point to
  **Settings → General → Speech model**.
- Release packaging checks for the transcribe.cpp native library, its Vulkan
  backend, the entry point it is found by and its licence, and leaves out models
  downloaded into the build folder after the build.
- New dependencies: transcribe-cpp and transcribe-cpp-native 0.6.0 (the Windows
  wheel is 18.3 MB, built on ggml with Vulkan and CPU backends). The native
  library's log output is switched off.

### Measured on the development laptop (Intel Arc 140V GPU)

- All engines on the same 40 English and 40 German audiobook clips: read-speech
  recordings by other speakers, not a promise for any particular voice. The German
  clips are old literary German, half of them from the same novel. The full tables
  and what they do not show are in [docs/BENCHMARKS.md](docs/BENCHMARKS.md).
- The wait through the app's own speech worker, English and German ticked: the text
  is back (median) 0.08, 0.14 and 0.19 seconds after a 3-second, an 8-second and a
  7 to 15-second dictation with Cohere Transcribe 2 Nano; 0.19, 0.31 and 0.42
  seconds with Cohere Transcribe 2; 0.22, 0.28 and 0.36 seconds with Intel-GPU
  Whisper Turbo; 0.52, 0.92 and 1.14 seconds with Parakeet v3 on the CPU. With each
  of the three GPU models the language was right for 40 of 40 dictations
  (20 English, 20 German) at every length; for the Cohere models the app decides it
  from the text. Typing into the other application comes after this and is not
  included.
  The speech worker is ready 2.0 seconds after start with Nano, 6.2 seconds with
  Cohere Transcribe 2 and 5.0 seconds with Intel-GPU Whisper. The very first run on
  a computer prepares the GPU programs, which took about 7.5 seconds once; the app
  does it while loading.
- Word errors in English (784 words) and German (1,062 words): Cohere Transcribe 2
  1.7 % and 3.9 % (13 and 41 words), Nano 2.0 % and 7.6 % (16 and 81), Intel-GPU
  Whisper Turbo 3.1 % and 8.3 % (24 and 88). Cohere Transcribe 2 makes half the
  German errors of Whisper Turbo and fewer English ones at about the same speed; it
  made fewer errors on 27 of the 40 German clips, as many on 10 and more on 3.
  Through the worker Nano answers 1.9 to 2.8 times as fast as Whisper Turbo with
  the same accuracy: 16 against 24 and 81 against 88 words are within chance.
- Parakeet v3 on the CPU: 2.6 % English and 16.5 % German errors. The English
  difference to Intel-GPU Whisper Turbo is 4 words in 784 and means nothing; the
  German one holds clip by clip on this material. Handy's own Parakeet v3 build, in
  transcribe.cpp, made 12.9 % German errors, so the gap to Whisper is smaller with
  Handy's build than with this app's ONNX one.
- Handy's engine (transcribe.cpp 0.6.0) and its catalog model files were run on
  this laptop with `scripts/benchmark_transcribe_cpp.py`; the Handy app itself (its
  recording, voice filter, settings and text insertion) was not. With Handy's pick
  for English plus German, Cohere Transcribe 2 Nano, Handy's engine made 2.2 %
  English and 7.7 % German errors in 0.12 and 0.20 seconds per clip (median). This
  app runs the same model file in the same engine and adds its voice filter and
  language decision; with the language given it made 2.0 % and 7.6 % in 0.12 and
  0.23 seconds. The two are level by construction: nothing measured shows this app
  faster or more accurate than Handy with the same model, and Handy also offers the
  full Cohere Transcribe 2. Wispr Flow was not run: it transcribes on its servers,
  needs an account and sends audio away. Its published figures cannot be set
  against these measurements; the wait measured here with the GPU models (0.08 to
  0.42 seconds, before typing) is below the 700 milliseconds Flow gives as its
  target, and this app works offline.
- Telling English from German with no language given, on clips cut short and
  decoded directly: at 3 seconds both Cohere models with the app's text decision
  were right for 39 of 40 clips in each language, Intel-GPU Whisper for 40 of 40; at
  1.5 seconds the Cohere models were right for 38 of 40 English clips and 30 (Nano)
  or 34 of 40 German ones, Whisper for 40 and 35. An undecided dictation is written
  in the first ticked language. Handy's language-detector model, limited to English
  and German, was right for 31 of 40 German clips at 3 seconds, so the app keeps its
  text decision.
- One frame of the animated plate takes about 5 milliseconds to compute and draw
  on this laptop in the default window at 125 % scaling: about a third of one
  processor core while you speak with the window open, half of that while it only
  breathes, nothing when the window is hidden. The sand is drawn at a fixed
  resolution and scaled up, so the largest plate (maximised window) takes 5 to 9
  milliseconds depending on the screen's scaling, and the frame rate halves where
  a frame takes more than 8. With the real frame timer, 95 % of the frames came
  within 16.7 milliseconds of the one before (the target is 16).
- The key hook delivered synthetic key presses with a median delay of 0.2 ms, and
  5.6 ms under heavy CPU load.
- Four hands-free utterances alternating German and English were transcribed and
  delivered in order by the real controller and GPU worker with a scripted recorder.

### Not yet checked by hand

Physical key presses, a live microphone, and real typing and pasting into other
applications could not be exercised from the development session; the Quick check
exists so that these can be confirmed on the user's desktop. The overlay beside the
text cursor, Store apps as targets, and the portable build with OpenVINO are
covered by unit tests only. Cohere Transcribe 2 and Nano have run only on an Intel
Arc 140V: GPUs from other makers (AMD, NVIDIA), GPUs with little memory, and the
portable build with transcribe.cpp have not been tried. The first-start fallback
has only met simulated failures (the engine told that no GPU is there), never a
GPU or driver that really fails. Their model files were
fetched with the same pinned revisions and checksums and placed in `models/`; a
download from scratch through setup has not been run.

## [0.4.0] — Unreleased

Closes the remaining gaps with the open-source Handy dictation app, reimplemented
for this app, with privacy-affecting features off by default.

### Added

- Model catalog with in-app downloads (Settings → Models): Whisper large-v3-turbo,
  Parakeet TDT 0.6B v3, Parakeet TDT 0.6B v2 (English), Whisper small, Whistle.
  Every file is pinned to an upstream revision and SHA256; downloads run in a
  separate, cancellable process; unused models can be removed.
- Translate speech into English text with Whisper small.
- **Check my voice**: read five sentences, compare every downloaded model's word
  errors and speed on your own voice, and adopt the one you choose. Recordings stay
  in memory; each model runs in its own temporary worker.
- History of recent dictations (default 5, up to 50) with raw and final text,
  copy, delete, and re-transcription with another model in a separate worker.
  Audio stays in memory; saving history text to disk is opt-in.
- Escape cancels recording, transcription and AI clean-up; it is registered only
  while a dictation is active.
- Overlay with a live level meter, top/bottom/hidden placement, and warnings for
  very quiet or clipping input.
- Optional paste insertion with full clipboard restore, a sequence check that never
  overwrites a newer copy, and exclusion from Windows clipboard history and sync.
- Optional Enter or Ctrl+Enter after a complete insertion.
- Optional AI clean-up (off, on a second shortcut, or always) through any
  OpenAI-compatible endpoint, defaulting to local Ollama; API keys only from a named
  environment variable; falls back to the plain transcript on failure or timeout.
- Optional rewrite command that receives the text on standard input.
- Idle model unloading (off by default); dictation may start while a model loads or
  sleeps and is transcribed once it is ready.
- Optional always-open microphone with 0.3 s pre-roll, speaker muting while
  recording, and start with Windows.
- Command-line control of the running app: `--toggle`, `--toggle-ai`, `--cancel`;
  a second plain launch shows the window.
- Sound themes (chime, pop, soft, custom WAV) with volume; extra filler words.

### Changed

- Whistle now runs behind Silero voice-activity detection like the other models,
  so non-speech (such as a sound cue) no longer produces invented text.
- Filler removal uses the language a model detected when it reports one.
- An engine failure keeps the recording in history for re-transcription instead of
  discarding it.
- Escape is also registered with the dictation shortcut's modifiers, so it cancels
  while the shortcut is still held (never as Ctrl+Shift+Escape, Task Manager's key).
- Translation with the default English language setting auto-detects the spoken
  language instead of telling Whisper the speech is English.
- AI requests to a local address bypass system proxies.
- `--cancel` and `--toggle` hand off to a running copy without starting the GUI;
  `--cancel` exits when nothing is running.
- `Run.ps1` no longer requires Whisper Turbo, which can now be removed in Settings.
- Settings are organised in tabs; older settings files load with the new defaults.

### Validation

- 371 automated tests and 19 subtests pass; none need models, network, clipboard,
  registry or a microphone (five consecutive runs, no flakes).
- Checked natively on the development machine: model downloads and verification for
  Parakeet v2 and Whisper small; all five models on seven generated clips; the voice
  check comparing all five models in separate workers (54.5 s); AI clean-up against
  local Ollama (self-correction resolved, question not answered; 18 s cold, 2.7 s
  warm); Core Audio mute read and write; command-line hand-off to a running instance;
  hold/tap detection with real key events; the in-app Download button running its
  child process while the app itself is offline; offscreen smoke test; every window
  and Settings tab rendered and reviewed.
- Not verified live: clipboard paste (the build environment denies clipboard
  access), Enter after insertion, Escape with real keys (synthetic input was
  blocked during the final probe), the always-open microphone and pre-roll, sound
  themes on real speakers, start with Windows (tested against a fake registry),
  translation of real non-English speech, and the portable build.

## [0.3.0] — Unreleased

Features adopted from the open-source Handy dictation app, reimplemented for this app.

### Added

- Parakeet TDT 0.6B v3 (ONNX INT8, about 0.67 GB) as a third offline recognizer,
  revision-pinned with SHA256 checks on all five files. Silero voice-activity
  detection trims silence before Parakeet decodes.
- Hold-or-toggle shortcut (new default): hold to talk and let go of any of its keys
  to stop, or tap (under 0.3 s) to keep recording until the next press. Toggle-only and
  hold-to-talk-only modes are available in Settings.
- Near-miss vocabulary correction ported from Handy: one to three words that are
  spelled or sound almost like a dictionary entry are replaced by it. On by default.
- Filler-sound and stutter removal ("uh", "hmm", "um" for English; words repeated
  three or more times). On by default.
- Optional start/stop sound cues, synthesized by the app. Off by default.
- `scripts/compare_recognizers.py` to compare recognizer accuracy and speed on
  recordings you choose, scoring raw recognizer output.
- `--download-parakeet` setup step; `--doctor` and `--transcribe` support every recognizer.
- Log lines for outcomes that were previously silent: no speech, lost microphone
  audio, microphone test result, too-short recording, and engine readiness.

### Changed

- Whisper Turbo remains the default recognizer. The main window shows the active model.
- Cleanup inserts a missing space before a currency amount ("is$420" → "is $420").
- Setup also downloads Parakeet; portable builds bundle it with its CC BY 4.0 notice.

### Fixed

- Near-miss correction does not let a long dictionary entry swallow the word before
  it ("to kubernetes" stays "to Kubernetes"), unlike the upstream algorithm.

### Validation

- 231 automated tests and 19 subtests pass, including a real Parakeet worker run and
  an offscreen Settings dialog round trip. The offscreen app smoke test passes, and
  `--doctor` and `--transcribe` pass with Parakeet selected.
- On seven generated English clips (98.7 s), Parakeet took 8.4 s and Whisper Turbo
  41.0 s after warm-up, with similar word error rates (mostly digit formatting).
  Generated speech is not evidence for the user's voice or accent.
- Through the worker process, Parakeet is ready about 4.9 s after start (Turbo 4.3 s)
  and returns its first 6-second dictation in 0.8 s (Turbo 5.2 s).
- With the start cue mixed before speech, all three recognizers transcribe the
  speech without extra text. A cue-only recording gives no text with Turbo or
  Parakeet but "Thank you." with Whistle. One-word clips survive Parakeet's VAD.
- Hold-to-talk release detection was checked with the real Windows hotkey and
  synthetic key presses: a 0.5 s hold, a 0.05 s tap, and letting go of Ctrl first
  were each reported at the right time.
  A physical keyboard session, live microphone dictation and the portable build
  have not been exercised yet.

## [0.2.0] — 2026-10-07

### Added

- CPU INT8 transcription with a pinned Whisper large-v3-turbo checkpoint, available
  offline after the one-time model download.
- Speech model selection in Settings; the compact Cactus Whistle model remains available.
- Revision and SHA256 checks for the Turbo model download and runtime.
- Local example scoring for substitutions, deletions, insertions, and aggregate WER.

### Changed

- New installations default to Whisper Turbo. The portable Windows bundle grows by
  roughly 1.6 GB to include the checkpoint.
- Personal vocabulary is passed as a short prompt to Whisper and as decoder keywords
  to Whistle; this does not fine-tune either model.

### Validation

- Local Whisper model download and inference remain unverified in the restricted
  build shell; actual voice accuracy and latency also need desktop acceptance.
- Whisper assets are revision-pinned, hash-checked, and loaded from disk offline.

## [0.1.0] — 2026-10-05

First release of local Windows hotkey dictation.

### Added

- Windows tray application with a configurable global toggle shortcut.
- A passive recording indicator and microphone preview.
- CPU speech recognition using the pinned Cactus Whistle model and Windows runtime.
- Unicode text insertion at the original focused native control, with transcript
  recovery when the target changes or delivery fails.
- English, German, French, Spanish, Italian, Dutch, Polish, and language detection.
- Personal dictionary keyword biasing, exact phrase replacements, and optional cleanup.
- Quiet-boundary segmentation into clips of at most 28 seconds for long recordings.
- Bounded recording duration and 96 MB raw-audio budget.
- Isolated speech worker, shared-memory audio transport, cancellation, timeouts,
  retry, and cleanup after worker failures.
- Artifact integrity checks, offline operation after setup, and disabled telemetry.
- Portable Windows AMD64 executable, source setup scripts, test/build tools,
  professional documentation, and automated tests on every push.

### Validation

- 156 automated tests and 19 subtests passed on the original Windows AMD64 machine.
- Native runtime, offscreen application startup, and packaged executable checks passed.
- A 51-second generated speech clip decoded in two segments, with 1.87% normalized
  word error rate in that synthetic trial. This is not personal-voice accuracy evidence.
- Immediate cancellation with large audio and settings released shared memory and
  queue feeder threads.

### Known limitations

- Live microphone and application-specific insertion checks remain desktop acceptance work.
- Browser and Electron fields can share native handles, limiting field-change detection.
- Elevated applications can block input; partial insertion is possible and is not retried.
- Output is one line; spoken words are not interpreted as keyboard commands.
- Windows ARM64 artifacts are available upstream but this release was tested on AMD64.
- Meeting translation and speech fine-tuning are outside this release.
