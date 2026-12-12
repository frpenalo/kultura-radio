package expo.modules.kulturaplayer

import android.content.ComponentName
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.core.os.bundleOf
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.google.android.play.core.appupdate.AppUpdateManagerFactory
import com.google.android.play.core.appupdate.AppUpdateOptions
import com.google.android.play.core.install.model.AppUpdateType
import com.google.android.play.core.install.model.UpdateAvailability
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.MoreExecutors
import expo.modules.kotlin.functions.Queues
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

// Puente entre JavaScript y el servicio Media3. JS manda reproducir, detener y
// metadatos; recibe el evento "estado" con QUE paso y POR QUE (foco de audio,
// Bluetooth desconectado, pausa del carro o del usuario) y un "latido" cada 5 s
// mientras suena, para refrescar el now-playing con la app en segundo plano.
class KulturaPlayerModule : Module() {
  private var futuro: ListenableFuture<MediaController>? = null
  private var mando: MediaController? = null
  private val pendientes = mutableListOf<(MediaController) -> Unit>()
  private var ultimaRazon = Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST
  private val manija = Handler(Looper.getMainLooper())

  private val latido = object : Runnable {
    override fun run() {
      if (mando?.isPlaying == true) {
        sendEvent("estado", bundleOf("tipo" to "latido"))
      }
      manija.postDelayed(this, 5000)
    }
  }

  private val oyente = object : Player.Listener {
    override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
      ultimaRazon = reason
    }

    override fun onEvents(player: Player, events: Player.Events) {
      if (events.containsAny(
          Player.EVENT_PLAYBACK_STATE_CHANGED,
          Player.EVENT_IS_PLAYING_CHANGED,
          Player.EVENT_PLAY_WHEN_READY_CHANGED,
          Player.EVENT_PLAYBACK_SUPPRESSION_REASON_CHANGED
        )
      ) {
        emitir(player, null)
      }
    }

    override fun onPlayerError(error: PlaybackException) {
      mando?.let { emitir(it, error.errorCodeName) }
    }
  }

  private fun emitir(p: Player, error: String?) {
    val estado = when (p.playbackState) {
      Player.STATE_IDLE -> "idle"
      Player.STATE_BUFFERING -> "buffering"
      Player.STATE_READY -> "ready"
      Player.STATE_ENDED -> "ended"
      else -> "otro"
    }
    val razon = when (ultimaRazon) {
      Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST -> "usuario"
      Player.PLAY_WHEN_READY_CHANGE_REASON_AUDIO_FOCUS_LOSS -> "foco"
      Player.PLAY_WHEN_READY_CHANGE_REASON_AUDIO_BECOMING_NOISY -> "ruido"
      Player.PLAY_WHEN_READY_CHANGE_REASON_REMOTE -> "remoto"
      Player.PLAY_WHEN_READY_CHANGE_REASON_END_OF_MEDIA_ITEM -> "fin"
      else -> "otro"
    }
    sendEvent(
      "estado",
      bundleOf(
        "tipo" to (if (error != null) "error" else "estado"),
        "estado" to estado,
        "sonando" to p.isPlaying,
        "quiere" to p.playWhenReady,
        "razon" to razon,
        "suprimido" to (p.playbackSuppressionReason != Player.PLAYBACK_SUPPRESSION_REASON_NONE),
        "origen" to KulturaPlaybackService.ultimoOrigen,
        "error" to (error ?: "")
      )
    )
  }

  // MediaController se conecta al servicio en forma asincrona; las ordenes que
  // llegan antes esperan en la fila. Todo corre en el hilo principal.
  private fun conMando(accion: (MediaController) -> Unit) {
    mando?.let {
      accion(it)
      return
    }
    pendientes.add(accion)
    if (futuro != null) return
    val ctx = appContext.reactContext ?: return
    val token = SessionToken(ctx, ComponentName(ctx, KulturaPlaybackService::class.java))
    val f = MediaController.Builder(ctx, token).buildAsync()
    futuro = f
    f.addListener({
      try {
        val c = f.get()
        mando = c
        c.addListener(oyente)
        manija.removeCallbacks(latido)
        manija.postDelayed(latido, 5000)
        val lista = pendientes.toList()
        pendientes.clear()
        lista.forEach { it(c) }
      } catch (e: Exception) {
        futuro = null
        pendientes.clear()
        sendEvent("estado", bundleOf("tipo" to "error", "estado" to "idle", "error" to (e.message ?: "conexion")))
      }
    }, MoreExecutors.directExecutor())
  }

  private fun metadatos(titulo: String, artista: String, arte: String?): MediaMetadata {
    val b = MediaMetadata.Builder()
      .setTitle(titulo)
      .setArtist(artista)
      .setAlbumTitle("Kultura Radio")
    if (!arte.isNullOrEmpty()) b.setArtworkUri(Uri.parse(arte))
    return b.build()
  }

  override fun definition() = ModuleDefinition {
    Name("KulturaPlayer")

    Events("estado")

    AsyncFunction("reproducir") { url: String, titulo: String, artista: String, arte: String? ->
      conMando { c ->
        val item = MediaItem.Builder()
          .setUri(url)
          .setMediaMetadata(metadatos(titulo, artista, arte))
          .build()
        c.setMediaItem(item)
        c.prepare()
        c.play()
      }
    }.runOnQueue(Queues.MAIN)

    AsyncFunction("detener") {
      conMando { c ->
        c.stop()
        c.clearMediaItems()
      }
    }.runOnQueue(Queues.MAIN)

    // Si Google Play tiene una version mas nueva para este oyente, muestra su
    // pantalla de actualizacion. Resuelve "abierta", "al-dia" o "no-disponible"
    // (sin Play, instalada fuera de la tienda o sin red).
    AsyncFunction("buscarActualizacion") { promesa: expo.modules.kotlin.Promise ->
      val actividad = appContext.currentActivity
      if (actividad == null) {
        promesa.resolve("no-disponible")
        return@AsyncFunction
      }
      val gestor = AppUpdateManagerFactory.create(actividad)
      gestor.appUpdateInfo
        .addOnSuccessListener { info ->
          val hay = info.updateAvailability() == UpdateAvailability.UPDATE_AVAILABLE ||
            info.updateAvailability() == UpdateAvailability.DEVELOPER_TRIGGERED_UPDATE_IN_PROGRESS
          if (hay && info.isUpdateTypeAllowed(AppUpdateType.IMMEDIATE)) {
            gestor.startUpdateFlow(info, actividad, AppUpdateOptions.defaultOptions(AppUpdateType.IMMEDIATE))
            promesa.resolve("abierta")
          } else {
            promesa.resolve("al-dia")
          }
        }
        .addOnFailureListener { promesa.resolve("no-disponible") }
    }.runOnQueue(Queues.MAIN)

    // Cambia lo que muestran la pantalla de bloqueo y el carro sin cortar el
    // audio: misma URI, solo metadatos nuevos.
    AsyncFunction("metadatos") { titulo: String, artista: String, arte: String? ->
      val c = mando
      val actual = c?.currentMediaItem
      if (c != null && actual != null) {
        c.replaceMediaItem(0, actual.buildUpon().setMediaMetadata(metadatos(titulo, artista, arte)).build())
      }
    }.runOnQueue(Queues.MAIN)

    OnDestroy {
      manija.removeCallbacks(latido)
      mando?.removeListener(oyente)
      futuro?.let { MediaController.releaseFuture(it) }
      mando = null
      futuro = null
    }
  }
}
