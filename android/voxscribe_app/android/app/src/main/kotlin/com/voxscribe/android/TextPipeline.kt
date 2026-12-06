package com.voxscribe.android

import android.content.Context

/** What a finished utterance turned into. */
sealed interface Spoken {
    /** Text to type. May be empty when nothing was recognized. */
    data class Text(val text: String, val thenSend: VoiceCommands.SendKind? = null) : Spoken

    /**
     * A spoken editing command: remove some of what was typed last, then type [thenText]
     * when there is any ("scratch that, four o'clock" said in one go).
     */
    data class Edit(val edit: VoiceCommands.Edit, val thenText: String? = null) : Spoken

    /** Everything in this dictation was taken back with "scratch that": nothing to type. */
    data object Scratched : Spoken

    /** A spoken command that changes the text typed last: capitalize it, or make it upper or lower case. */
    data class Transform(val transform: VoiceCommands.Transform) : Spoken

    /** "replace X with Y", with the raw words in case X is not in the last dictation and it was just speech. */
    data class Replace(val from: String, val to: String, val raw: String) : Spoken

    /** "send it": press the Enter or Send key. */
    data class Send(val kind: VoiceCommands.SendKind) : Spoken

    /** A template is waiting for the answer to [slot]. */
    data class TemplatePrompt(val name: String, val slot: String) : Spoken

    /** A template was cancelled by voice. */
    data object TemplateCancelled : Spoken
}

/** Everything the text pipeline needs to know, apart from the audio. */
data class TextOptions(
    val pro: Boolean,
    val cleanup: Boolean,
    val voiceCommands: Boolean,
    val smartFormat: Boolean,
    val codeDictation: Boolean,
    val replacements: List<Pair<String, String>> = emptyList(),
    val snippets: List<Snippet> = emptyList(),
    val templates: List<Template> = emptyList(),
    /** Opt in: "send it" presses Enter. Separate from voice commands, because it can send a message. */
    val sendIt: Boolean = false,
    /** False in Chat mode: a one-sentence message gets no full stop at the end. */
    val endPeriod: Boolean = true,
    /** The dictation mode in use (see [Modes]). */
    val mode: String = Modes.DEFAULT,
    /** The words of the term packs that are on, for the correction pass (see [TermPacks]). */
    val packTerms: List<String> = emptyList(),
    /** The rare pack words that may also be repaired when misspelled. */
    val packFuzzyTerms: List<String> = emptyList(),
    /** The pack ids whose spoken formats apply; empty when spoken formats are off. */
    val spokenFormatPacks: List<String> = emptyList(),
    /** The names on screen when this was said, for [ScreenWords]; empty when that is off. */
    val screenTerms: List<String> = emptyList(),
    /** The everyday words that are never taken for a name, nor changed by the term packs. */
    val commonWords: Set<String> = emptySet(),
    /** True with Nemotron, which leaves the last full stop out. Granite writes its own. */
    val closeEnd: Boolean = false,
    /** The language spoken. English filler words are only removed from English. */
    val language: String = "en",
)

/**
 * Turns a raw transcript into the text to type, in the same order as the
 * Windows app: editing commands, then templates, then either code dictation
 * or (cleanup, voice commands, smart formatting), then word replacements, the
 * term pack corrections, spoken formats and snippets. Code dictation, smart
 * formatting, templates and profiles are Pro.
 */
object TextPipeline {

    /** How long a half filled template waits for the next answer before it is dropped. */
    private const val TEMPLATE_TIMEOUT_MS = 120_000L

    /** The template being filled by voice, if any. Shared, since one person dictates at a time. */
    class TemplateState {
        var session: Templates.Session? = null
        var lastTurnAtMs: Long = 0
    }

    val templateState = TemplateState()

    fun process(
        raw: String,
        options: TextOptions,
        interactive: Boolean = false,
        state: TemplateState = templateState,
        nowMs: Long = System.currentTimeMillis(),
        allowReplace: Boolean = true,
    ): Spoken {
        var text = raw
        if (interactive && text.isNotEmpty() && options.voiceCommands) {
            VoiceCommands.editingCommand(text)?.let { return Spoken.Edit(it) }
            // "move it to Friday, scratch that" or "at three, scratch that, at four": the
            // sentence before "scratch that" is dropped inside this one dictation.
            VoiceCommands.inlineScratch(text)?.let { scratch ->
                if (scratch.text.isEmpty()) {
                    return if (scratch.undoPrevious) Spoken.Edit(VoiceCommands.Edit.ALL) else Spoken.Scratched
                }
                if (scratch.undoPrevious) {
                    val rest = process(scratch.text, options, interactive, state, nowMs, allowReplace)
                    return Spoken.Edit(VoiceCommands.Edit.ALL, (rest as? Spoken.Text)?.text?.takeIf { it.isNotBlank() })
                }
                text = scratch.text
            }
        }
        if (interactive && text.isNotEmpty()) {
            if (options.voiceCommands) {
                VoiceCommands.transformCommand(text)?.let { return Spoken.Transform(it) }
                if (allowReplace) {
                    VoiceCommands.replaceCommand(text)?.let { (from, to) -> return Spoken.Replace(from, to, text) }
                }
            }
            if (options.sendIt) VoiceCommands.sendCommand(text)?.let { return Spoken.Send(it) }
        }
        // "how are you? send it": type the sentence, then send it.
        var thenSend: VoiceCommands.SendKind? = null
        if (interactive && options.sendIt && text.isNotEmpty()) {
            val split = VoiceCommands.splitTrailingSend(text)
            if (split != null) {
                text = split.first
                thenSend = split.second
            }
        }
        // "meet me at noon, replace noon with one": a replace at the end of the same sentence.
        if (text.isNotEmpty() && options.voiceCommands) {
            VoiceCommands.applyTrailingReplace(text)?.let { text = it }
        }
        // "bring the notes, all caps": a command at the end of the same sentence.
        var trailing: VoiceCommands.Transform? = null
        if (text.isNotEmpty() && options.voiceCommands) {
            val split = VoiceCommands.splitTrailingTransform(text)
            if (split != null) {
                text = split.first
                trailing = split.second
            }
        }
        if (interactive && text.isNotEmpty() && options.pro) {
            templateTurn(text, options, state, nowMs)?.let { return it }
        }

        if (text.isNotEmpty() && options.pro && options.codeDictation) {
            // Code is not prose: no capitals, no full stops, no filler cleanup.
            text = CodeDictation.toCode(text)
        } else {
            if (text.isNotEmpty() && options.cleanup) text = TranscriptCleanup.clean(text, english = options.language == "en")
            if (text.isNotEmpty() && options.voiceCommands) text = VoiceCommands.apply(text)
            if (text.isNotEmpty() && options.pro && options.smartFormat) text = SmartFormat.format(text)
            if (text.isNotEmpty() && options.cleanup) {
                text = SentenceFix.fix(text, closeEnd = options.closeEnd, fullStop = SpeechEngine.fullStop(options.language))
            }
            if (text.isNotEmpty()) text = SpeechEngine.cjkPunctuation(text, options.language)
            if (text.isNotEmpty() && !options.endPeriod) text = Modes.dropFinalPeriod(text)
        }
        if (text.isNotEmpty()) text = Replacements.apply(text, options.replacements)
        if (text.isNotEmpty()) text = TermPacks.correct(text, options.packTerms, options.packFuzzyTerms, options.commonWords)
        if (text.isNotEmpty()) text = ScreenWords.correct(text, options.screenTerms, options.commonWords)
        if (text.isNotEmpty()) text = SpokenFormats.apply(text, options.spokenFormatPacks)
        if (text.isNotEmpty() && options.pro) text = SnippetExpander.expand(text, options.snippets)
        val transform = trailing
        if (transform != null && text.isNotEmpty()) text = VoiceCommands.applyTransform(text, transform)
        return Spoken.Text(text, thenSend)
    }

    /** Starts a spoken template or takes the next answer for one. Null when the utterance is not for a template. */
    private fun templateTurn(text: String, options: TextOptions, state: TemplateState, nowMs: Long): Spoken? {
        var session = state.session
        if (session != null && nowMs - state.lastTurnAtMs > TEMPLATE_TIMEOUT_MS) {
            session = null
            state.session = null
        }

        if (session == null) {
            val template = Templates.find(text, options.templates) ?: return null
            session = Templates.Session(template)
            if (session.finished) return Spoken.Text(session.result())
            state.session = session
        } else if (session.feed(text) == "cancel") {
            state.session = null
            return Spoken.TemplateCancelled
        }

        state.lastTurnAtMs = nowMs
        if (session.finished) {
            state.session = null
            return Spoken.Text(session.result())
        }
        return Spoken.TemplatePrompt(session.name, session.prompt.orEmpty())
    }

    /** The options for dictating right now, with the focused app's profile applied and the names on screen. */
    fun optionsFor(context: Context, packageName: String?, screenTerms: List<String> = emptyList()): TextOptions {
        val pro = LicenseStore.isPro(context)
        val saved = TextToolsStore.snapshot(context)
        val profile = if (pro) {
            AppProfiles.optionsFor(AppProfiles.parseLines(saved.profiles), packageName)
        } else {
            emptyMap()
        }
        val profileMode = packageName?.let { AppProfiles.parseModes(saved.profiles)[it.lowercase()] }
        val mode = Modes.modeFor(packageName, profileMode, saved.mode, saved.autoModes, pro)
        // A profile's own option wins, then the mode, then the normal setting.
        val chosen = (Modes.options[mode] ?: emptyMap()) + profile
        val packIds = TermPackStore.enabled(saved)
        val packs = TermPackStore.packs(context, packIds)
        return TextOptions(
            pro = pro,
            cleanup = chosen["cleanup"] ?: SettingsStore.cleanupEnabled(context),
            voiceCommands = chosen["voice_commands"] ?: saved.voiceCommands,
            sendIt = saved.sendIt,
            smartFormat = chosen["smart"] ?: saved.smartFormat,
            codeDictation = chosen["code"] ?: saved.codeDictation,
            endPeriod = chosen["period"] ?: true,
            mode = mode,
            // Your own replacements first, then the fixes learned from you.
            replacements = Replacements.parse(saved.replacements) +
                if (saved.learnFixes) LearnedWords.all(context).map { it.heard to it.fixed } else emptyList(),
            snippets = if (pro) SnippetStore.all(context) else emptyList(),
            templates = if (pro) Templates.parseLines(saved.templates) else emptyList(),
            packTerms = TermPacks.combinedTerms(packs),
            packFuzzyTerms = TermPacks.combinedFuzzy(packs),
            spokenFormatPacks = if (saved.spokenFormats) packIds else emptyList(),
            screenTerms = screenTerms,
            // Screen spelling and the term packs both leave everyday words alone.
            commonWords = if (screenTerms.isEmpty() && packs.isEmpty()) emptySet() else ScreenWords.common(context),
            closeEnd = SpeechEngine.neededModel(context) == SpeechEngine.Model.NEMOTRON,
            language = SettingsStore.language(context),
        )
    }
}
