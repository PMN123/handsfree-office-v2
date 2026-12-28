package dev.handsfree.controller

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Android requires all SpeechRecognizer calls on the main thread. */
internal class VoiceReader(
    private val context: Context,
    private val scope: CoroutineScope,
    private val command: (String) -> Unit,
    private val error: (String) -> Unit
) {
    private var current: SpeechRecognizer? = null
    private var utterance: Utterance? = null
    private var timeout: Job? = null

    fun start() {
        stop()
        try {
            val recognizer = when {
                Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context) ->
                    SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
                SpeechRecognizer.isRecognitionAvailable(context) ->
                    SpeechRecognizer.createSpeechRecognizer(context)
                else -> return fail("No speech service. Enable Android speech recognition in Settings.")
            }
            current = recognizer
            recognizer.setRecognitionListener(Listener(recognizer))
            recognizer.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US")
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            })
            timeout = scope.launch {
                delay(15_000)
                if (current === recognizer) fail("Listening timed out. Try a short command.")
            }
        } catch (_: SecurityException) {
            fail("Allow microphone access in Android Settings to use Voice.")
        } catch (_: RuntimeException) {
            fail("Speech recognition could not start. Try again.")
        }
    }

    fun stop() {
        val previous = current
        current = null
        utterance?.cancel()
        utterance = null
        timeout?.cancel()
        previous?.cancel()
        previous?.destroy()
    }

    private fun fail(message: String) {
        stop()
        error(message)
    }

    private inner class Listener(private val owner: SpeechRecognizer) : RecognitionListener {
        init {
            utterance = Utterance(scope) { if (current === owner) complete(it) }
        }

        private fun first(bundle: Bundle?): String =
            bundle?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()

        override fun onPartialResults(partialResults: Bundle?) {
            if (current === owner) utterance?.update(first(partialResults))
        }

        override fun onResults(results: Bundle?) {
            if (current === owner) utterance?.finish(first(results))
        }

        private fun complete(text: String?) {
            if (text == null) return fail("No speech detected. Try again.")
            stop()
            command(text)
        }

        override fun onError(code: Int) {
            if (current !== owner) return
            fail(when (code) {
                SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Allow microphone access in Android Settings."
                SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "No command heard. Try again."
                SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED, SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE ->
                    "Install English (US) in your Android speech settings."
                else -> "Speech recognition unavailable. Check your Android speech settings."
            })
        }

        override fun onReadyForSpeech(params: Bundle?) = Unit
        override fun onBeginningOfSpeech() = Unit
        override fun onRmsChanged(rmsdB: Float) = Unit
        override fun onBufferReceived(buffer: ByteArray?) = Unit
        override fun onEndOfSpeech() = Unit
        override fun onEvent(eventType: Int, params: Bundle?) = Unit
    }
}
