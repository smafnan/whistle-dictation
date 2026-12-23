# Whistle — portable Windows app

Keep this entire folder together. Double-click **Whistle.exe**; no separate
Python installation is required. Wait for the status to say **Ready**.

Until version 0.6.0 this app was called Whistle Dictation. Quit that version from
its tray menu before you start this one, and copy its `data` and `models` folders
into this folder if you want to keep your settings, history and downloaded models.
The user guide has the details under *Coming from Whistle Dictation*.

1. Open a textbox in Notepad or another application and leave it focused.
2. Hold **Right Ctrl** to start recording.
3. Speak while holding it, then let go to stop. Double-tap it instead to dictate
   hands-free: each sentence is written when you pause, until you press it again.
4. Wait for the completed text to appear. Do not change fields while it processes.

The passive recording indicator leaves keyboard focus in your application and shows
the microphone level. Press Escape to cancel. Recognition runs locally. By default
the text is typed, the clipboard is left alone and Enter is never pressed; pasting,
Enter after inserting, AI clean-up and starting with Windows are opt-in Settings.
Closing the main window keeps the tray app running; use the tray menu to quit.

Run **Quick check** once to confirm your key, the microphone and text insertion on
this PC. Use **Test microphone** to preview speech recognition without entering text
in another app, and **Compare models** to find the model that recognizes you best. **Settings**
covers the shortcut, speech model and downloads (Models tab), microphone, language,
dictionary, text clean-up, insertion, sounds, AI clean-up and advanced options.
**Copy transcript** deliberately replaces your clipboard with the selected transcript.
Run `Whistle.exe --toggle`, `--toggle-ai` or `--cancel` to control the running
app from a launcher. If a shortcut is already taken, choose another in Settings.

Longer recordings are split into clips of at most 28 seconds. Capture is bounded by
the configured duration and a 96 MB sample budget. Cancellation destroys a processing
worker and reloads it; cancelled results cannot later be inserted.

If the foreground window, native text control, or process changes, the app stops
insertion and keeps the transcript for review/copying. Browser/Electron fields can
share native handles: avoid changing textboxes within the same window during dictation.
Some applications block simulated Unicode input, especially elevated applications.
If delivery is partial, inspect the destination before manually pasting the full text.

Place this folder somewhere you can write to, such as a folder under your user account.
Settings and metadata-only logs are created in **data/** beside the executable.
Audio is never saved. Transcripts stay in memory unless you turn on **Save the
history text** in Settings → Advanced. **models/** contains the verified local runtime
and speech models; **licenses/** contains upstream license resources.

| In this folder | Contents |
| --- | --- |
| **Whistle.exe** | The app |
| **_internal/** | Python, Qt and the speech engines the app runs on |
| **models/** | The bundled speech models, and every model you download later |
| **data/** | Created on first start: your settings, usage counts, logs and the state of the first download |
| **licenses/**, **THIRD_PARTY.md**, **LICENSE** | License texts and notices |
| **docs/**, **README.md**, **settings.example.json** | Documentation and an example settings file |

Three speech models are bundled: Cactus Whistle (17 MB), Cohere Transcribe 2 Nano (0.53 GB,
runs on a graphics processor) and Parakeet TDT 0.6B v3 (0.67 GB, runs on the
processor). On its first start the app uses Cohere Transcribe 2 Nano when this PC
has a graphics processor with a Vulkan driver that fits it, otherwise Parakeet v3.
If Nano cannot start, the app loads Parakeet v3 instead, says so and keeps it.

**Cohere Transcribe 2 comes by itself.** The most accurate model (2.35 GB) is too
large for the ZIP. On the first start of a new copy, when the graphics processor
of this PC reports enough memory for it (the model's size plus 20 %) and the disk
has room, the app downloads it from Hugging Face in the background, without
asking. You dictate with Nano meanwhile. The first-run guide shows how far the
download is, with a **Stop** button; so do the line under the status, the tray
menu (**Stop the download**) and **Settings → Models** (**Cancel**). When the file
has passed its checksum and no dictation is running, the app starts using it and
says so. If it cannot start on this PC, Nano comes back and is kept.

This is the only time the app goes online without a click. It does not happen on a
PC that is not sure to run the model, in a folder that already has your settings
(copying `data` from an older version keeps the model you use), after you stopped
it, after you chose a model yourself, or after it failed on three starts. The app
cannot tell a metered connection from another one: stop the download if 2.35 GB
matters on yours. A download that was interrupted, or stopped, goes on from where
it was when it is started again; **Remove** on the Models tab deletes a partial
download.

Every other model, including Whisper large-v3-turbo, is downloaded in the app
under **Settings → Models**. A download needs an internet connection. When the
graphics processor of this PC could run a better model than the one in use, and
that model is not on its way already, the first-run guide says so in one line with
a **Download…** button; the offer appears only in that guide. On the Models tab,
**Use this model** selects a downloaded model and **Save** starts using it.

**Settings → Advanced → Windows → Show Whistle in the Start menu** adds a
Start menu entry for your user account that opens this copy of the app. Unticking
it and saving removes the entry.

If you move the app, move the entire folder: your settings and downloaded models
move with it. A Start menu entry and **Start with Windows** still point at the old
place, so in the moved copy both boxes are unticked: tick them again and save.

The source project includes detailed architecture, acceptance checks, setup/build/test
scripts, and measured validation. Start with **docs/USER_GUIDE.md**
and **docs/TROUBLESHOOTING.md**. The bundle also includes
**docs/ARCHITECTURE.md**, **docs/ACCEPTANCE.md**, **docs/VALIDATION.md**,
**docs/app-preview.png** and a picture of each of the four designs
(**docs/design-chrome.png** and so on).

The initial build has automated and synthetic-speech validation. Your live microphone
and intended application fields still need the short manual checks in the acceptance
document. The bundled models are used unchanged; no speech fine-tuning has been
performed.

Application source is MIT licensed; see **LICENSE** in the bundle. Dependencies
and model weights retain their own terms; see **THIRD_PARTY.md** and **licenses/**.
Source and release updates are available at
[smafnan/whistle](https://github.com/smafnan/whistle).
