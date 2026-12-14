# VoxScribe tutorial

A step-by-step guide to every feature in VoxScribe for Windows. Most things are free. Pro features are marked **(Pro)**. Settings is at the bottom of the left-hand list in the main window, and **Features**, just above it, lists everything with a button to try each one. Open the window from the tray icon (right-click it, then Show).

Contents

1. [First start](#1-first-start)
2. [Dictate into any app](#2-dictate-into-any-app)
3. [Change the hotkey and the microphone](#3-change-the-hotkey-and-the-microphone)
4. [Language and translation](#4-language-and-translation)
5. [Speech models, speed and GPU](#5-speech-models-speed-and-gpu)
6. [Clean-up, voice commands and "send it"](#6-clean-up-voice-commands-and-send-it)
7. [Custom vocabulary and word replacements](#7-custom-vocabulary-and-word-replacements)
8. [Term packs: medicine, law, business, software](#8-term-packs-medicine-law-business-software)
9. [Teach VoxScribe your voice](#9-teach-voxscribe-your-voice)
10. [Spoken formats](#10-spoken-formats)
11. [Dictation modes](#11-dictation-modes)
12. [Try harder](#12-try-harder)
13. [Notes inbox key](#13-notes-inbox-key)
14. [Read it back and unsure words](#14-read-it-back-and-unsure-words)
15. [Start meeting](#15-start-meeting)
16. [Audio and video to text or captions](#16-audio-and-video-to-text-or-captions)
17. [Library, My words and learned words](#17-library-my-words-and-learned-words)
18. [Fill forms by voice (Pro)](#18-fill-forms-by-voice-pro)
19. [Rewrite assistant (Pro)](#19-rewrite-assistant-pro)
20. [Hands-free mode (Pro)](#20-hands-free-mode-pro)
21. [The Ask key (Pro)](#21-the-ask-key-pro)
22. [Snippets (Pro)](#22-snippets-pro)
23. [Per-app profiles and the second language key (Pro)](#23-per-app-profiles-and-the-second-language-key-pro)
24. [Code dictation and smart formatting (Pro)](#24-code-dictation-and-smart-formatting-pro)
25. [Command line](#25-command-line)
26. [Privacy, offline mode and disabled apps](#26-privacy-offline-mode-and-disabled-apps)
27. [Startup, look, history, Insights, Settings tips and updates](#27-startup-look-history-insights-settings-tips-and-updates)
28. [Pro license](#28-pro-license)
29. [Kits (Pro)](#29-kits-pro)
30. [Troubleshooting](#30-troubleshooting)

---

## 1. First start

1. Run the installer. It needs no admin rights.
2. Start VoxScribe. It sits in the system tray (bottom right, maybe behind the `^` arrow) and shows no window on purpose.
3. The first launch downloads the Whisper speech model (a few hundred MB). This is the only download you cannot skip; after it, dictation works offline.
4. Windows may show "Windows protected your PC" because the app is new and unsigned. Click **More info**, then **Run anyway**.
5. The tray menu has: Show, Settings, Start hands-free, Start meeting, Try harder, Welcome, Check for updates, logs, Quit. Closing the window only hides it; **Quit** in the tray menu really exits.

After your first dictation VoxScribe asks once whether to start with Windows. You can change that later (see section 27).

---

## 2. Dictate into any app

1. Click into any text box: a document, a browser, a chat, an editor.
2. **Hold F9**, talk, **release**.
3. A small pill at the bottom of the screen shows Recording, then Transcribing. The text is typed into the window that has focus.

Notes

- The text is typed key by key, not pasted, so your clipboard is never touched.
- VoxScribe never types into password boxes, and what was said there is kept out of the history.
- The main window also has a **Start Recording** button. It works as a plain toggle: click to start, click to stop.
- The transcript appears in the main window. **Copy**, **Save Transcript** and **Clear** sit under it. Right-click a word to correct it for good (section 7).

---

## 3. Change the hotkey and the microphone

**Hotkey.** Settings, General, **Dictation key**. Pick another key from the list (F-keys and a few rarely typed keys). The list is limited on purpose: the hook is global, and a normal typing key would stop working everywhere while VoxScribe runs.

**Microphone.** Settings, Audio, **Microphone**.

1. Choose your microphone, or leave Auto-detect. Auto-detect skips Stereo Mix and similar inputs that record the PC's playback.
2. Click **Test my microphone** and talk. The level bar should move.
3. **Keep the microphone ready** avoids clipping the first word, at the cost of the microphone staying open between dictations.
4. **Play a sound at start and stop** is under Audio too.

---

## 4. Language and translation

- Settings, Speech, **Language I speak**: pick one of 29 languages or Auto-detect.
- The language badge in the main window is clickable, and the tray menu has a Dictation language item, so you can switch without opening Settings.
- **Translate to English** speaks in your language and types English.
- **Translate key (Pro):** on the **Translate** page in the sidebar, pick a key, the language you speak and the language to type (28 to choose from). Hold that key and talk: VoxScribe writes down what you said, translates it on this PC with the assistant model (section 19) and types the translation. Your normal dictation key still types what you said. 3 free tries, then Pro.
- Smaller models make more mistakes outside English. If a language comes out poorly, try Small or larger.

---

## 5. Speech models, speed and GPU

All in Settings, Speech.

**Speech model.** Whisper is the default and the fallback for everything. Four more are optional, and each is downloaded only when you choose it, under **Add or remove models**:

- **Cohere Transcribe:** far better Arabic, and it keeps your dialect.
- **Parakeet:** the most accurate and fastest on English, plus 24 more European languages.
- **Moonshine Arabic:** small and fast.
- **Nemotron:** Hindi, Turkish, Chinese, Japanese, Korean, Vietnamese, Russian and more, far better than Whisper Small on Hindi.

Pick one and VoxScribe downloads it with a progress bar. Or choose **Automatic** and it uses the best downloaded model for your dictation language. If a model fails, Whisper takes over.

**Whisper: faster or more accurate.** Fast, Balanced (default), and with Pro three more accurate ones including Large turbo. Click **Test speed on this PC...** to time each one with your own voice before you pick.

**Graphics card.** Tick **Use my NVIDIA graphics card** for a much faster Whisper. It needs a one-time download of about 1.1 GB and falls back to your processor by itself if anything goes wrong.

---

## 6. Clean-up, voice commands and "send it"

Settings, Text.

- **Clean up filler words** removes "um", "uh", "you know" and filler "like", collapses repeated words and fixes spacing and capital letters. It is rule-based, with no AI service.
- **Voice commands:** say **period**, **comma**, **colon**, **question mark**, **exclamation mark**, **new line**, **new paragraph**, **open quote**, **open paren** and the text gets the symbol.
- Take back what you just typed: **scratch that**, **delete last word**.
- Change it: **capitalize that**, **all caps**, **replace X with Y**.
- **Say "send it" to press Enter** (off by default). Useful at the end of a chat message.

---

## 7. Custom vocabulary and word replacements

Settings, Text.

**My names and special words** is for names and jargon: type them separated by commas (for example `Kubernetes, PostgreSQL, Ahmed`). They help Whisper hear the word, and the finished text is also corrected to your spelling, so they help the other speech models too.

**Word replacements** fix a word the model gets wrong the same way every time. One per line:

```
cube cuddle => kubectl
my email => me@example.com
```

**Faster way:** click **Fix a word** above the transcript on the Dictation page. Type what VoxScribe wrote and what it should be, one word or several, so `man fully` can become `mainfully`. Select the wrong words in the transcript first and they are filled in for you. Right-clicking a word and choosing **Always correct "..."** does the same.

**Move your lists:** **Export...** and **Import...** under Settings, Text, **Back up my words**, save and load your vocabulary, replacements and learned words as one file. The Android app reads the same file, so one file keeps both devices in step.

**Names from the window you are typing into.** Settings, Text, More options, **Use names from the window I am typing into** (on by default). When you start dictating, VoxScribe reads the title of the focused window, such as `Q3 forecast.xlsx - Excel`, and passes distinctive names from it (up to 8) to the speech model as hints. Dictating into a file called `Kowalczyk contract.docx` makes the model far more likely to spell Kowalczyk correctly. Only the title text is read, on this PC, and nothing is stored or sent. Untick the box to turn it off.

**Learn words from a folder (Pro)**, under My names and special words, reads your own documents and adds the unusual words it finds.

---

## 8. Term packs: medicine, law, business, software

Settings, Text, **Word packs**.

1. Tick **Medical**, **Legal**, **Business** or **Software and AI**. Each shows how many terms it holds. Nothing is downloaded.
2. Dictate normally. Words such as MRI, metformin, habeas corpus, EBITDA, Kubernetes and PostgreSQL are written correctly, with any speech model. The software pack also repairs rare tool names that sound like ordinary words.
3. **Import a term file...** adds your own list as a plain text file, one term per line (an imported pack has a **Remove** button).
4. **(Pro)** With Pro each pack holds hundreds more terms, including rare drug names fixed when they are misspelled.
5. **(Pro)** Pick packs per program in Per-app profiles (section 23), for example `winword.exe => packs=legal`.

The packs are starting lists. A doctor or lawyer will want to add their own terms.

---

## 9. Teach VoxScribe your voice

Settings, Text, **Teach it your voice**, then **Start...**

1. Click the button and read the short script (about three minutes) at your normal speed, in your normal voice or accent.
2. VoxScribe compares what it heard with what you read and lists the words it mishears.
3. Tick the fixes you want. They become word replacements from then on.

Recordings stay on this PC.

---

## 10. Spoken formats

Settings, Text, More options, **Write numbers the way my field does** (off by default).

| You say | You get |
|---|---|
| one twenty over eighty | 120/80 |
| five milligrams twice daily | 5 mg BID |
| section twelve subsection b | section 12(b) |
| fifty thousand dollars | $50,000 |
| twenty five percent | 25% |

It follows the term packs you switched on and only rewrites a number that sits next to the unit or word that shows what it is, so ordinary sentences are left alone.

---

## 11. Dictation modes

Pick a mode in the **Mode** list on the Dictation page (also in Settings, Text, **Mode**). It decides how your words are tidied to fit what you write, and you don't need to change it while you talk:

- **Default:** your own settings as they are.
- **Chat:** tidy text, no full stop after a one-line message.
- **Email:** full sentences with punctuation.
- **Code (Pro):** for programming text.
- **Notes:** tidy text, nothing rewritten.

**Automatic, by app (Pro)**, on by default with Pro: chat apps (Slack, Discord, WhatsApp, Teams) use Chat, Outlook and Thunderbird use Email, code editors and terminals use Code, Word, Notion, Obsidian and Notepad use Notes. It is decided from the program's name only, never from the screen.

---

## 12. Try harder

A word came out wrong?

1. Within 2 minutes, press **F8** (or tray menu, Try harder).
2. The same recording runs again through a bigger model if you have one (Small free; Medium, Large turbo or Large with Pro), or through the same model in careful mode.
3. Only what changed is retyped.

Change the key in Settings, General, **Try harder key**.

---

## 13. Notes inbox key

For quick thoughts that should not be typed anywhere.

1. Settings, General, More keys, **Notes inbox key**: choose a key and a **Browse...** folder. A folder inside your Obsidian vault works well.
2. Hold the key and speak, then release.
3. The words are saved as a line with the time in a markdown file in that folder, and nothing is typed.

---

## 14. Read it back and unsure words

Both are off until you turn them on.

- **Read each dictation aloud** (Settings, Audio): after each dictation Windows' own voice reads it back, so you can check it without looking. It stays quiet during hands-free mode (section 20). In the transcript, right-click for **Read aloud** or **Read the last line aloud**, and **Stop reading**.
- **Underline words it is unsure about** (Settings, Text, More options): words the speech model was not sure about are underlined (Whisper and Parakeet). Check those first.

---

## 15. Start meeting

Records a meeting or call and writes notes. Everything stays on the PC.

1. Settings, General, **Meeting notes**: choose where notes go (default `Documents\VoxScribe Meetings`). Point it at your Obsidian vault if you like.
2. Leave **Also record what this PC plays (calls)** ticked to capture the other people. Untick it for a microphone-only recording.
3. Click **Start meeting** in the main window, or use the tray menu. VoxScribe asks you to confirm before it starts. Tell everyone on the call that it is being transcribed: recording other people needs their consent in many places.
4. Talk or join your call. The button turns into a stop button. Normal dictation is paused during a meeting.
5. Click it again to stop. VoxScribe transcribes both tracks, puts them in time order, removes the echo that comes from your speakers, and writes a markdown note with action items, decisions, questions and the full transcript. Your lines are labelled **You**, everyone else **Others**.
6. If you quit during a meeting, VoxScribe asks first. The recording is kept for a week even if no notes were written.

Tip: with headphones there is no echo to remove, and the notes come out cleanest.

---

## 16. Audio and video to text or captions

1. Open **Files** in the left-hand list. Click **Import Audio** and pick a file, **Import Folder** to do a whole folder, or **Import Link** to paste a web address (see below).
2. Tick **Save .srt captions** to also get a subtitle file next to each source. Captions are capped at two short lines and cut at pauses. An existing caption file is never overwritten.
3. When a folder finishes, a report lists what was saved, skipped and failed, flags cards that look too fast to read, and lets you retry failures in one click.
4. **(Pro)** **Also .vtt, .md, .docx** and **Label speakers**. Name the speakers in Settings, Files, and the names appear in the output.
5. Caption line length and the speaker names are in Settings, Files.

Folder import has 2 free runs, then it is a Pro feature.

**Import Link.** Paste the address of a video or audio page, such as a YouTube video. VoxScribe uses the site's own captions when it has them. If not, it downloads the audio and transcribes it here with your speech model. The first time, it fetches a small download helper (`yt-dlp`) into your VoxScribe folder. The result is saved to the Library (section 17), and as captions if **Save .srt captions** is ticked. Link import gives 3 free tries, then needs Pro. Only import what you have the right to use.

---

## 17. Library, My words and learned words

Three pages in the left-hand list keep your work together. All of it stays on this PC.

**Library.** Everything you dictated, imported or sent to notes, in one place.

1. Type in the search box ("Search everything you said, imported or noted") to find any of it.
2. Click an item to read it on the right. **Summarize**, **Save**, **Copy** and **Delete** sit above the text.
3. **Keep dictations and file transcripts** sets how long items are kept.

**My words.** How VoxScribe spells for you.

- **Learned from your fixes.** When you correct a word in the transcript, VoxScribe remembers the fix and applies it next time. Untick **Learn from my fixes** to stop, or click **Clear all** to forget them.
- **What you mostly write** and **Where you write most** tell VoxScribe your field and your main apps, so it picks sensible packs and modes.
- **Teach VoxScribe your voice** is the same reading exercise as in section 9.
- **Edit word lists in Settings** opens your vocabulary and replacements (section 7).

**Insights** shows your own statistics, such as words per day (section 27).

---

## 18. Fill forms by voice (Pro)

Settings, Text, **Fill forms by voice**.

1. Click into the first box of a form on a web page or in an app.
2. Hold the hotkey and say a label then its value for each box: "Name Sam Lee, phone 0100 123 4567, email sam at gmail dot com".
3. Release. VoxScribe types each value into its box and moves on.

It only fills when the sentence starts with a label and names at least 2 boxes, so ordinary dictation is never turned into a form fill by accident. Password boxes are never touched. Form fill gives 3 free tries, then needs Pro.

---

## 19. Rewrite assistant (Pro)

Say what you want done to the text you just dictated.

1. The **Assistant** page in the sidebar: pick a model and click **Download** (an optional download of a few GB; **Change folder...** puts it on another drive, **Remove** deletes it).
2. Dictate as usual.
3. Right after, say **make it formal**, **make it friendly**, **make it shorter**, **bullet points** or **fix the grammar**.

A local language model on your PC rewrites the text, and VoxScribe checks that every number is kept before it replaces what was typed. Nothing leaves the computer. The assistant gives 3 free tries, then needs Pro.

---

## 20. Hands-free mode (Pro)

Talk for as long as you like without holding a key. Each phrase is typed when you pause.

1. Start it one of three ways: **Start hands-free** on the Dictation page, **Start hands-free** in the tray menu, or a key you pick in Settings, General, More keys, **Hands-free key (Pro)**. Tap that key once; there is nothing to hold.
2. Click into a text box and talk. When you pause for about a second, the phrase is typed. A phrase that sounds cut off mid-sentence waits a moment for the rest.
3. Spoken commands work as in normal dictation: **new line**, **new paragraph**, **period**, **comma**, **question mark**, **scratch that**, **delete last word**, **send it**, **capitalize that**, **all caps**.
4. Edit what you said: **change Tuesday to Friday** replaces the words, and **make that shorter**, **make it formal**, **make it friendly**, **bullet points** or **fix that** rewrite it with the rewrite assistant (section 19). Both work on everything said since the last new line.
5. To end, say **stop listening**, tap the hands-free key again, or press the dictation key. After two minutes with no speech it ends by itself.

Notes

- Hands-free listens on the microphone chosen in Settings, Audio. If that microphone is not connected it does not start, rather than quietly using another one.
- Read each dictation aloud (section 14) is paused while hands-free listens, so the microphone does not hear the speakers.
- What was heard and done is written to a session log on this PC (tray menu, logs), useful if a phrase came out wrong.
- Hands-free gives 3 free sessions, then needs Pro.

---

## 21. The Ask key (Pro)

One key that works on the text you select, or answers from everything you said before. It uses the rewrite assistant model (section 19), so download that first. Everything runs on this PC.

1. Settings, General, More keys, **Ask key (Pro)**, or the Assistant page: pick a key.
2. **On a selection.** Select text in any app, hold the Ask key and say what to do with it: "make this shorter", "translate this to Spanish", "reply saying Thursday works". Let go. The result is typed over the selection.
3. **With nothing selected.** Hold the Ask key and ask about something you said before: "what did I tell John about the budget last week?" The answer opens in a small window, with the Library notes and dates it came from. **Copy answer** copies it.

The key is kept from the app you are in, so a key like F6 does not also move the focus in a browser or Word. Your clipboard is put back after VoxScribe reads the selection. The model can still get things wrong, so check the notes it shows. Each of the two uses gives 3 free tries, then needs Pro.

---

## 22. Snippets (Pro)

Say a short phrase, get a whole block of text.

1. Settings, Pro, **Snippets**. One per line:

```
my address => 12 Example Street, Cairo
sign off => Best regards, Ahmed
today is => {date}
paste it => {clipboard}
```

1. Dictate the trigger phrase on its own. The snippet is typed in its place.
2. Variables: `{date}`, `{time}`, `{clipboard}` are filled in live.

---

## 23. Per-app profiles and the second language key (Pro)

**Per-app profiles.** Settings, Pro, **Settings for each app**. One line per program, matched by its executable name:

```
code.exe => code=on, cleanup=off, language=en
slack.exe => mode=chat, smart=off
winword.exe => packs=legal
```

Options: `mode`, `language`, `cleanup`, `voice_commands`, `code`, `smart`, `period`, `packs` (use `packs=medical+legal`, or `packs=off`). Anything a profile does not set uses your normal setting.

**Second language key.** Settings, Speech, **Second language key (Pro)**. Hold this key instead of the main one to dictate in your second language, with no trip to Settings.

---

## 24. Code dictation and smart formatting (Pro)

Settings, Pro, **Code and smart formatting**.

- **Code dictation:** say the symbols and casing of code ("snake case user name" becomes `user_name`, "open paren x close paren" becomes `(x)`).
- **Smart formatting:** spoken emails, web addresses and numbers are typed the way they are written: "john dot smith at gmail dot com" becomes john.smith@gmail.com, "example dot com slash pricing" becomes example.com/pricing, "one hundred and five dollars" becomes $105. A lone small number is left as a word.

---

## 25. Command line

The same engine runs from scripts. From a source checkout:

```
venv\Scripts\python.exe cli.py meeting.mp3
venv\Scripts\python.exe cli.py talk.mp4 --format srt --output captions
venv\Scripts\python.exe cli.py interview.m4a --language auto --translate
```

Text goes to stdout or into the `--output` folder (an existing file is never replaced). `--raw` gives text exactly as heard. `.vtt`, `.md` and the three most accurate models need Pro. `cli.py --help` lists every option.

---

## 26. Privacy, offline mode and disabled apps

Settings, Privacy.

- After each dictation the status line shows how many outside connections were made. Normally zero.
- **Offline mode: no internet at all (Pro)** shuts every connection. Downloads, update checks and pings stop until you turn it off.
- **See every connection it made (Pro)**, **View log**, lists every connection the app tried.
- **Send anonymous usage information** sends when you start the app and the days you dictate, the features you try, setup steps and choices, basic microphone and graphics card status, error codes, and your app and Windows version, with a random ID. Never your voice, your text or your name. Untick it to stop.
- **Apps where VoxScribe stays off:** list programs where VoxScribe must do nothing, for example `keepass.exe`.

---

## 27. Startup, look, history, Insights, Settings tips and updates

- **Start VoxScribe automatically when Windows starts:** Settings, General, **Startup**.
- Settings, General, **Appearance**: Light, Dark or Same as Windows.
- **Today** list in the main window keeps your recent dictations.
- **Insights** (left-hand side) shows your own statistics, such as words per day and the time saved against typing. Settings, About, **So far**, has the totals too.
- **Features** (bottom of the left-hand side) lists everything VoxScribe does, free or Pro, with a button to try or set up each one. While the transcript is empty, the Dictation page shows six of them.
- **Check for updates** is in Settings, About and the tray menu. Settings and Pro license are kept when you update.

Getting around Settings

- **Search.** Press Ctrl+F in Settings and type what you want ("microphone", "offline"). Press Enter or click a result and VoxScribe jumps to the setting and flashes it.
- **One line per setting.** Click the **?** next to a setting to see what it does. Less used settings sit in groups with a small arrow; click the heading to open it.
- **Unsaved changes.** A chip shows "Unsaved changes" and Close becomes **Discard**. If you leave with changes, VoxScribe asks whether to save, discard or keep editing.
- **Save changes** saves and keeps you on the same page, with a green "Saved" note.

---

## 28. Pro license

Pro is a one-time $39 payment and covers two PCs and two phones. Everything else stays free, with no account.

What Pro adds: hands-free mode, the Ask key, the Translate key, form fill, the rewrite assistant and link import (each with 3 free tries), the bigger term packs, Snippets, fill-in templates, per-app profiles (including per-app term packs), dictation modes that switch by app, Code mode and code dictation, smart formatting, a second language key, Kits, offline mode with the connection log, learning words from a folder, the Medium, Large turbo and Large Whisper models (also used by Try harder), folders of files beyond 2 free runs, .vtt, .md and .docx export, and speaker labels.

1. Settings, Pro, **Get Pro**.
2. Paste the license key and click **Unlock**.
3. To move it to a new PC, click **Remove license** on the old one first.

---

## 29. Kits (Pro)

A kit sets VoxScribe up for one kind of work in one tap: word packs, mode, spoken formats and the other settings that fit. Open **Kits** in the left-hand list.

1. Pick one of the five built-in kits: Medical, Legal, Accessibility, Code, or Writer and student. The welcome screen marks the one that matches what you write.
2. Read the list of changes. Each kit shows every setting it will change, from your value to the new one.
3. Click **Use this kit**. One click on **Undo** puts your own settings back and removes the words it added; words you added yourself stay.

**Share a setup.** **Save my setup as a kit** turns your current settings and words into a kit, and **Save as file** makes a `.voxkit` file a clinic or team can hand around. **Add a kit file** (or double-clicking the file) adds one. A kit holds settings and words, never recordings, and only changes settings you can also change by hand. Ready-made kit files are on the [kits page](https://voxscribe.dev/dictation-kits).

Adding a kit file and seeing what it would change is free. Using, saving and sharing kits is Pro.

---

## 30. Troubleshooting

| Problem | Try |
|---|---|
| Nothing is typed | Click into a text box first. Check the app is not in Settings, Privacy, **Apps where VoxScribe stays off**. Password boxes are skipped on purpose. |
| Silent or very quiet | Use **Test my microphone**. Pick your headset or mic by name instead of Auto-detect. |
| First word missing | Tick **Keep the microphone ready** (Settings, Audio). |
| Wrong words | Add them to **My names and special words**, use a word pack, use **Fix a word**, run **Teach VoxScribe your voice**, or press F8 to try harder. |
| Poor accuracy outside English | Use a bigger Whisper model, or Parakeet, Nemotron or Cohere for supported languages. |
| Slow | Pick Fast, switch on GPU, or use Parakeet for English. |
| Meeting has no "Others" | Tick **Also record what this PC plays**. Play audio on the default output device. |
| Import Link says download failed | Check the address opens in a browser and the video is public, then try again. |
| Form fill typed nothing | Start with the box label and name at least 2 boxes. Password boxes are skipped on purpose. |
| Rewrite did nothing | Download the assistant model first (the Assistant page). Say the command right after a dictation. |
| Hands-free did not start | Connect the microphone chosen in Settings, Audio, or pick another one there. |
| Hands-free typed something I did not say | Check the session log (tray menu, logs) to see what was heard. Use a headset in a noisy room. |
| Ask key did nothing | Download the assistant model first (the Assistant page). Select the text before you hold the key. |
| SmartScreen warning | More info, Run anyway. The installer is unsigned. |

Still stuck? Open an issue: https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/issues
