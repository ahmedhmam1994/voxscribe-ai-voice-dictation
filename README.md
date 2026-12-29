<p align="center">
  <img src="docs/assets/readme-banner.png" alt="VoxScribe: offline, open source dictation for your PC and your phone" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/actions/workflows/ci.yml"><img src="https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/releases/latest"><img src="https://img.shields.io/github/v/release/ahmedhmam1994/voxscribe-ai-voice-dictation" alt="Latest release"></a>
  <a href="https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/releases"><img src="https://voxscribe.dev/api/downloads" alt="Downloads"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License"></a>
</p>

# VoxScribe

**Offline, open source dictation for your PC and your phone.**

Free, open-source voice typing for **Windows** and **Android**. Talk, and your words are typed straight into whatever app you are using. Your speech is transcribed **locally on your own device** and never uploaded anywhere.

- **Windows:** hold a hotkey (F9 by default) anywhere, talk, release. Also turns audio and video files into text and .srt captions. [Download the installer](https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/releases/latest) or run `winget install ahmedhmam1994.VoxScribe`.
- **Android:** a small floating button appears above your keyboard in any app. Hold or tap it and talk; it works in airplane mode. [Get the APK](#android).

No account, no subscription. MIT licensed.

<p align="center">
  <a href="https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/raw/main/docs/assets/voxscribe-features.mp4">
    <img src="docs/assets/voxscribe-features-preview.webp" alt="VoxScribe feature overview video. Click to watch the full 53 second version." width="720">
  </a>
  <br>
  <sub>Click to watch the full 53 second feature overview.</sub>
  <br>
  <sub>Curious how it works? Read <a href="https://dev.to/ahmed_ibrahim_1994/what-broke-when-i-shipped-a-local-whisper-dictation-app-to-real-windows-hardware-11kg">what broke when I shipped it to real Windows hardware</a>.</sub>
</p>

## Screenshots

**Caption a whole folder in one run.** Drop in a folder of episodes and VoxScribe writes an .srt next to each file. It never overwrites an existing caption file, reports what it saved, skipped and failed, and flags cards that look too fast to read or follow a long silence. Failed files can be retried with one click.

<p align="center">
  <img src="docs/assets/screenshot-batch-report.png" alt="VoxScribe batch import report: 3 of 4 files transcribed, 1 failed, 1 skipped, with review notes for two caption cards" width="720">
</p>

**Fix the words the model keeps getting wrong.** Add a short vocabulary list for names and jargon, and word replacements for anything it mishears the same way every time.

<p align="center">
  <img src="docs/assets/screenshot-settings-text.png" alt="VoxScribe settings, Text page: custom vocabulary, word replacements and filler word cleanup" width="720">
</p>

## Features

New here? The [full tutorial](docs/TUTORIAL.md) walks through every feature step by step.

**What Pro adds:** the optional one-time $39 unlock covers Kits, hands-free mode, the Ask key, the Translate key, form fill, the rewrite assistant and link import (each with 3 free tries), the bigger term packs, Snippets, fill-in templates, per-app profiles (including per-app term packs), dictation modes that switch by app, Code mode and code dictation, smart formatting, a second language key, offline mode with the connection log, learning words from a folder, the Medium, Large turbo and Large Whisper models (also used by Try harder), folders of files beyond 2 free runs, .vtt, .md and .docx export, and speaker labels. Everything else in this list is free. The **Features** page in the app lists all of it, free or Pro, with a button to try each one.

- **Kits (Pro, new in 1.9.2):** one tap sets VoxScribe up for one kind of work: Medical, Legal, Accessibility, Code, or Writer and student. Each kit lists every setting it will change before you use it, and Undo puts your own settings back. Save your own setup as a `.voxkit` file to share with a team; it holds settings and words, never recordings. Ready-made kit files are on the [kits page](https://voxscribe.dev/dictation-kits). Adding a kit file and seeing what it changes is free
- **Hands-free mode (Pro):** talk as long as you like without holding a key; each phrase is typed when you pause. Say "change Tuesday to Friday" or "make it formal" to edit what you said, and "stop listening" to end. 3 free sessions
- **Ask key (Pro):** select text in any app, hold the key and say what to do with it ("make this shorter", "reply saying Thursday works"), or ask about something you said before and get the answer with the notes it came from. Runs on this PC
- **Translate key (Pro):** hold it and speak one language, and VoxScribe types the translation in another, translated on this PC. Your normal key still types what you said. 3 free tries
- **Fill a form by voice (Pro):** say "name Sam Lee, phone 0100 123 4567, email sam at gmail dot com" and each part goes into the box with that label, in a browser or any Windows app. Dropdowns and date boxes work, password boxes are never touched
- **Rewrite assistant (Pro):** after a dictation say "make it formal", "make it shorter" or "bullet points" and a model on your own PC rewrites it in the same window. The model is an optional download
- **Library and My words:** search everything you said in one list, and let VoxScribe learn the spelling fixes you make right after dictating. One file carries your words, snippets and learned words between this PC and the Android app
- **Files and links:** audio files, folders and web links in one page. Paste a YouTube or other site link and VoxScribe uses the site's own captions when it has them, or downloads the audio and transcribes it on this PC, music included
- **Names from the window you type into:** the title of the focused window (a file, a project, a person) is given to the speech model as a hint, so those names come out spelled right. Read on this PC and never leaves it
- **Hold-to-talk hotkey (F9 by default, changeable):** works system-wide, in any app; change it from the tray menu's "Change Hotkey..."
- **Direct typing into the focused window:** not clipboard/paste, so it never overwrites what you've copied
- **100% local transcription:** powered by [faster-whisper](https://github.com/SYSTRAN/faster-whisper) running on your CPU (or your NVIDIA graphics card, optional); your audio never leaves your machine
- **More speech models, only if you want them:** Cohere Transcribe (strong Arabic that keeps your dialect), Parakeet (fast and accurate English plus 24 European languages), Moonshine Arabic and Nemotron (Hindi, Turkish, Chinese, Japanese, Korean and more), each downloaded only when you pick it in Settings, Speech. Whisper stays the default and takes over if a model fails
- **Start meeting:** records your microphone (You) and what the PC plays (Others), removes the echo when you use speakers, and writes a markdown note with action items, decisions, questions and the transcript into a folder you choose, for example your Obsidian vault. Everything stays on the PC. VoxScribe asks you to confirm before it records, and you should tell the other people on the call that it is being transcribed
- **Term packs for medicine, law, business, and software and AI:** words like MRI, metformin, habeas corpus, EBITDA and Kubernetes are written correctly with any speech model. Import your own list as a plain text file. With Pro, pick packs per program
- **Teach VoxScribe your voice:** read a short script and it finds the words it mishears in your voice or accent, then offers to fix them from then on
- **Spoken formats:** "one twenty over eighty" becomes 120/80, "five milligrams twice daily" becomes 5 mg BID, "section twelve subsection b" becomes section 12(b), "fifty thousand dollars" becomes $50,000. Off by default
- **Notes inbox key:** hold it and speak, and the words are saved as a timestamped line in a markdown file instead of being typed
- **Read it back and unsure words:** hear each dictation in Windows' own voice, and see the words the model was unsure about underlined in the transcript. Both are off until you turn them on
- **Rule-based text cleanup:** strips filler words ("um", "uh", "like", "you know") without calling any paid AI API
- **Spoken commands:** say "period", "new line" or "question mark" for symbols, "scratch that" or "delete last word" to take back what you just typed, and "capitalize that", "all caps" or "replace X with Y" to change it. An optional "send it" presses Enter
- **Custom vocabulary and word replacements:** teach it names and jargon, and fix words it mishears the same way every time. **Fix a word** on the Dictation page (or right-click a word in the transcript) makes VoxScribe write it right from then on, even when it splits one word in two, and export or import both lists as one file (the Android app reads it too)
- **Speech models by speed:** Fast, Balanced (the default) and, with Pro, three more accurate ones including Large turbo. "Test speed on this PC" in Settings times each one with your own voice
- **Try harder:** a word came out wrong? Press F8 within 2 minutes and the same recording runs again, through a bigger model if you have one (Small free, Medium or Large with Pro) or the same one more carefully, and only what changed is retyped
- **Dictation modes:** Chat, Email, Code and Notes tidy your words to fit what you write. With Pro the mode switches by itself with the app (chat apps use Chat, mail apps use Email, and so on)
- **Many languages:** Windows dictates in 29 languages plus auto-detect (including Spanish, French, German, Italian, Portuguese, Arabic, Hindi, Chinese, Japanese and Korean); Android dictates in 21. Smaller models make more mistakes outside English, so try Small or larger
- **Never types into password boxes:** in browsers and apps, and what was said there stays out of the history
- **Audio and video to captions:** import a file or a whole folder and get an .srt next to each one, capped at two short lines, timed from the word timestamps and cut at pauses. It never overwrites an existing caption file, and a report lists what was saved, skipped or failed, with a retry. Folder import has 2 free runs, then it is a Pro feature
- **Floating status indicator:** small pill shows Recording/Transcribing state
- **Runs from the system tray:** starts hidden, stays out of your way. Light, dark or Same as Windows look

## Download

Get it from the [Microsoft Store](https://apps.microsoft.com/detail/9NF0H2CHFJMT) (signed by Microsoft, no security warning), or grab the latest installer from the [Releases page](https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/releases).

Prefer a package manager? With winget, which ships with Windows 10 and 11:

```
winget install ahmedhmam1994.VoxScribe
```

Or with [Scoop](https://scoop.sh):

```
scoop bucket add voxscribe https://github.com/ahmedhmam1994/scoop-voxscribe
scoop install voxscribe
```

> **Note on Windows SmartScreen:** since the installer is new and unsigned and the app hooks the keyboard (for the hotkey and to type text), Windows may show a "Windows protected your PC" warning on first run. Click **More info → Run anyway** to proceed. This is expected for unsigned indie software and not a sign of a problem.

The installer does not require admin rights (per-user install). On first launch, VoxScribe downloads the Whisper speech model (a few hundred MB) from Hugging Face. This requires an internet connection once; after that, transcription works fully offline.

## Android

VoxScribe also has an Android app. A small floating button appears above your keyboard whenever you tap a text box, in any app. Hold it, talk, release, and the text is typed into the box. It works with whichever keyboard your phone already uses, and your voice is transcribed on the phone, never uploaded.

**Current version: 1.2.3.** Download `VoxScribe-Android-1.2.3.apk` from the [Android 1.2.3 release](https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/releases/tag/android-v1.2.3) and open it. Android will ask you to allow installs from your browser or file manager. It is an APK only for now, not on the Play Store. Already have VoxScribe? Install the new APK over it: your settings and history are kept (add the Quick Settings tile again after updating).

**If Play Protect says "App blocked to protect your device":** Play Protect blocks any app installed from outside the Play Store that asks for the Accessibility permission, whatever the app does. VoxScribe needs Accessibility because it is the only way Android lets an app type into other apps, so the block is about that permission, not about anything found in the app. To install it:

1. Open the Play Store, tap your profile picture, then **Play Protect**, then the gear icon
2. Turn off **Scan apps with Play Protect**
3. Install the APK
4. Turn **Scan apps with Play Protect** back on

The menu names can differ a little by phone brand. To check the APK first, compare its SHA-256 with the one on the release page, or upload it to [VirusTotal](https://www.virustotal.com/).

**New in 1.2.3:**

- A new look for the floating button: a dark rounded square with the VoxScribe mark, so it no longer looks like a chat app's mic button. The bars follow your voice while it listens and turn amber while it writes
- Arabic, Japanese, Russian and the other languages on the Nemotron model miss fewer of your first words when you start talking right away. Chinese no longer gets stray Thai letters
- The floating button shows up in browser text boxes as soon as the keyboard opens
- Setup shows screenshots of the "Restricted setting" fix, step by step

Known issue: Xiaomi Notes can place dictated text a few characters off, because of its own editor. Gmail, Messages and most other apps are fine.

**If the Accessibility switch is greyed out ("Restricted setting"):** Android 13 and newer do this for apps installed from a file. Tap the switch once and tap OK on the warning, then open Settings, Apps, VoxScribe, tap the three dots at the top right and tap **Allow restricted settings**.

**Skip that step: install with Obtainium.** [Obtainium](https://obtainium.imranr.dev/) installs and updates apps straight from their GitHub releases, and Android treats an app installed this way like one from an app store, so the Accessibility switch is not greyed out (checked on Android 16 and on a Xiaomi phone with HyperOS). In Obtainium, tap Add App, paste this repository's URL, and set "Filter release titles by regular expression" to `Android`, so it skips the Windows releases. It also installs each new version for you.

- Android 8 or newer, 64-bit phone (almost every phone from the last several years)
- The speech model is bundled in the app, so the download is about 115 MB and it works in airplane mode
- Setup takes three permissions, and the app walks you through them: microphone, the Accessibility service (Android requires it to let an app type into other apps), and display over other apps
- Tap the button to start and stop, or hold it. Drag it to the bottom of the screen to hide it for 10 minutes. It never appears in password or PIN boxes
- Transcribe audio and video files on the phone and save the text or .srt captions. A whole folder at once has 2 free runs, then it is Pro
- Dictation modes (Chat, Email, Code, Notes), switching by app with Pro
- Term packs for medicine, law and business, "Teach your voice", spoken formats like "one twenty over eighty" becoming 120/80, and a read-it-back button that reads each dictation aloud with the offline voice on the phone
- A Quick Settings tile to turn the floating button on and off from the notification shade
- Email, web address and number boxes get the text the way they expect, for example "sam at gmail dot com" becomes sam@gmail.com
- Spoken commands ("period", "new line", "scratch that", "capitalize that", "replace X with Y"), an optional "send it" that taps the Send button, "Fix a word", and word replacements with export and import are free, each with its own page in Settings. Smart formatting, code dictation, fill-in templates and per-app profiles unlock with the same Pro key as Windows, which also unlocks Snippets
- When a newer Android release is published, the app shows an update banner with a download button
- Every release lists its SHA-256 so you can check the APK is exactly the build in this repository

<p align="center">
  <img src="docs/assets/android-chat.png" width="230" alt="The VoxScribe button floating over a chat app, with a dictated message typed in">
  <img src="docs/assets/android-dictation.png" width="230" alt="VoxScribe for Android dictation screen">
  <img src="docs/assets/android-settings.png" width="230" alt="VoxScribe for Android Settings">
</p>

The Android source is in [`android/voxscribe_app`](android/voxscribe_app): Flutter for the app screens, Kotlin for the floating button, typing service and speech engine.

## Requirements

- Windows 10 or 11
- A working microphone
- ~1GB free disk space (app + downloaded model); the optional speech models and the NVIDIA GPU option add their own downloads, which you choose

## How it works

1. Hold **F9** (or your chosen hotkey, see the tray menu's "Change Hotkey...")
2. Speak
3. Release the hotkey. The transcribed, cleaned-up text is typed into whatever app you're focused in

## Privacy

- Audio is captured, transcribed, and discarded locally: your audio and text are never sent to a server
- Text cleanup is regex-based, running entirely on your machine: no AI API calls
- Network use is limited to: the one-time Whisper model download on first run, and on Windows a check with Hugging Face at each start that the Whisper model has not changed; downloads you choose yourself (other speech models, GPU files, the Assistant's model, the speaker label model, the web link tool) and, when you paste a web link, the audio from that site; a check for new versions on GitHub; anonymous usage pings (event name, app version, OS version and a random id, plus for some events a short fixed label such as a feature's name, a failure code, a rough time range or your welcome screen answers; sent on launch (every launch on Windows, at most once a day on Android), the first time you dictate, once on each day you dictate, a few first-run steps and failures, the first time you use each feature, and on Windows when a tip is shown or clicked, with no messages, device names, audio or text; can be turned off in Settings); and a one-time activation request if you buy Pro. On Android, Settings has a privacy receipt that lists every one of these connections and what it sent. See the [privacy policy](https://voxscribe.dev/privacy) for details

## Building from source

```
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python.exe main.py
```

See [CLAUDE.md](CLAUDE.md) for architecture notes and build/packaging commands (PyInstaller + Inno Setup).

## Command line

The same local engine can be called from scripts. From a source checkout:

```
venv\Scripts\python.exe cli.py meeting.mp3
venv\Scripts\python.exe cli.py talk.mp4 --format srt --output captions
venv\Scripts\python.exe cli.py interview.m4a --language auto --translate
```

Text goes to stdout, or into the `--output` folder (an existing file is never replaced). Plain text is cleaned and uses your word replacements, like dictation; `--raw` gives it exactly as heard. Plain text and `.srt` are free; `.vtt`, `.md` and the three most accurate models need Pro, as in the app. Run `cli.py --help` for every option.

## Code signing

The Microsoft Store version is signed by Microsoft. The installer on GitHub is currently unsigned, so Windows SmartScreen shows an "unknown publisher" warning on first run. VoxScribe is applying for a free certificate through the [SignPath Foundation](https://signpath.org)'s open-source program: see [CODE_SIGNING.md](CODE_SIGNING.md) for the policy that program requires. Paid alternatives also work: a traditional OV/EV certificate from a CA (SSL.com, Sectigo, roughly $70 to $400/yr), or [Microsoft Trusted Signing](https://learn.microsoft.com/en-us/azure/trusted-signing/) via Azure (usage-based, no hardware token required). With any of these, run `scripts\sign_release.ps1` after building; see that script's header comment for exact usage.

## License

[MIT](LICENSE)

## Trademark

The MIT license covers the code, not the name. "VoxScribe" and the VoxScribe logo are the project's trademarks. You may fork, change and share the code under MIT, but a fork or any product built on it must use a different name and logo, and must not suggest it is VoxScribe or made by its author. Saying a fork is "based on VoxScribe" is fine.
