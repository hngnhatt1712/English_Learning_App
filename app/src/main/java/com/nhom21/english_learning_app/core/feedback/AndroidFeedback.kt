package com.nhom21.english_learning_app.core.feedback

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.SoundPool
import android.os.SystemClock
import android.os.Vibrator
import android.provider.Settings
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.datastore.AppearancePreferences
import dagger.hilt.android.qualifiers.ApplicationContext
import java.util.concurrent.atomic.AtomicInteger
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.*

/** Speech has priority. This object never retains a screen, URL or account data. */
object PronunciationActivity {
    private val count = AtomicInteger()
    @Volatile internal var stopSfx: (() -> Unit)? = null
    val active: Boolean get() = count.get() > 0
    fun begin() { count.incrementAndGet(); stopSfx?.invoke() }
    fun end() { count.updateAndGet { (it - 1).coerceAtLeast(0) } }
}

@Singleton
class AndroidSoundPlayer @Inject constructor(@ApplicationContext private val context: Context) : SoundPlayer {
    private var pool: SoundPool? = null
    private val samples = mutableMapOf<Sfx, Int>()
    private val loaded = mutableSetOf<Int>()
    private val streams = ArrayDeque<Int>()

    init { PronunciationActivity.stopSfx = ::stopAll }

    @Synchronized
    fun preload() {
        if (pool != null) return
        val created = SoundPool.Builder().setMaxStreams(3).setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
        ).build()
        pool = created
        created.setOnLoadCompleteListener { source, id, status ->
            synchronized(this) { if (pool === source && status == 0) loaded.add(id) }
        }
        resources.forEach { (sound, resource) ->
            samples[sound] = created.load(context, resource, 1)
        }
    }

    @Synchronized
    override fun play(sound: Sfx, rate: Float): Boolean {
        if (PronunciationActivity.active) return false
        val current = pool ?: return false
        val sample = samples[sound]?.takeIf { it in loaded } ?: return false
        val stream = current.play(sample, 0.24f, 0.24f, 1, 0, rate.coerceIn(0.5f, 2f))
        if (stream == 0) return false
        if (streams.size >= 16) streams.removeFirst()
        streams.addLast(stream)
        return true
    }

    @Synchronized
    override fun stopAll() {
        streams.forEach { pool?.stop(it) }
        streams.clear()
    }

    @Synchronized
    fun release() {
        stopAll()
        pool?.release()
        pool = null
        samples.clear()
        loaded.clear()
    }

    @Synchronized
    internal fun loadedCount(): Int = loaded.size

    internal companion object {
        val resources = mapOf(
            Sfx.TAP to R.raw.sfx_tap, Sfx.CORRECT to R.raw.sfx_correct,
            Sfx.WRONG_SOFT to R.raw.sfx_wrong_soft, Sfx.STAR_POP to R.raw.sfx_star_pop,
            Sfx.PASS to R.raw.sfx_pass, Sfx.FAIL_SOFT to R.raw.sfx_fail_soft,
            Sfx.FLIP to R.raw.sfx_flip, Sfx.UNLOCK to R.raw.sfx_unlock,
        )
    }
}

@Singleton
class AndroidFeedback @Inject constructor(
    @ApplicationContext private val context: Context,
    preferences: AppearancePreferences,
    private val player: AndroidSoundPlayer,
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var cached = FeedbackSettings(false, false) // No cue until preferences have loaded.
    private var foreground = false
    private val audio = context.getSystemService(AudioManager::class.java)
    @Suppress("DEPRECATION")
    private val vibrator = context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
    private val hasVibrator = vibrator?.hasVibrator() == true

    val manager = FeedbackManager(
        player, Haptics { kind, target -> target?.perform(kind) }, { cached },
        {
            FeedbackEnvironment(
                normalRinger = audio?.ringerMode == AudioManager.RINGER_MODE_NORMAL,
                systemHaptics = Settings.System.getInt(context.contentResolver, Settings.System.HAPTIC_FEEDBACK_ENABLED, 1) != 0,
                hasVibrator = hasVibrator,
                speechPlaying = PronunciationActivity.active,
                foreground = foreground,
            )
        }, SystemClock::uptimeMillis,
    )

    init {
        scope.launch {
            preferences.settings.collect {
                cached = FeedbackSettings(it.soundEnabled, it.hapticEnabled)
                if (!it.soundEnabled) player.stopAll()
            }
        }
    }

    fun start() { foreground = true; player.preload() }
    fun stop() { foreground = false; player.release() }
}
