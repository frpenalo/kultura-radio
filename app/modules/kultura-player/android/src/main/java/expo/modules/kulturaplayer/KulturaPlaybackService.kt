package expo.modules.kulturaplayer

import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.ForwardingPlayer
import androidx.media3.common.Player
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService

// Servicio de reproduccion de Kultura: ExoPlayer dentro de una MediaSession.
// Android le entrega aqui el foco de audio (llamadas, otras apps), la
// desconexion de Bluetooth/audifonos y los botones del carro y de la pantalla
// de bloqueo; la notificacion con controles la publica Media3.
class KulturaPlaybackService : MediaSessionService() {
  private var sesion: MediaSession? = null
  private var contador: OyenteContador? = null

  companion object {
    // Paquete del ultimo control que pidio play/pausa por la sesion (el carro
    // por Bluetooth, la pantalla de bloqueo o la propia app). Lo lee el modulo.
    @Volatile var ultimoOrigen: String = ""
  }

  override fun onCreate() {
    super.onCreate()
    val atributos = AudioAttributes.Builder()
      .setUsage(C.USAGE_MEDIA)
      .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
      .build()
    // Live365 responde 403 al User-Agent de fabrica de Android ("Dalvik/...").
    val version = try {
      packageManager.getPackageInfo(packageName, 0).versionName ?: ""
    } catch (e: Exception) { "" }
    val http = DefaultHttpDataSource.Factory()
      .setUserAgent("KulturaRadio/$version (Android ${Build.VERSION.RELEASE})")
      .setAllowCrossProtocolRedirects(true)
    val exo = ExoPlayer.Builder(this)
      .setMediaSourceFactory(DefaultMediaSourceFactory(DefaultDataSource.Factory(this, http)))
      .setAudioAttributes(atributos, true)
      .setHandleAudioBecomingNoisy(true)
      .setWakeMode(C.WAKE_MODE_NETWORK)
      .build()
    val cuenta = OyenteContador(this)
    contador = cuenta
    exo.addListener(object : Player.Listener {
      override fun onIsPlayingChanged(isPlaying: Boolean) {
        if (isPlaying) cuenta.suena() else cuenta.calla()
      }
    })
    val jugador = object : ForwardingPlayer(exo) {
      override fun play() {
        anotarOrigen()
        super.play()
      }

      override fun pause() {
        anotarOrigen()
        super.pause()
      }

      override fun setPlayWhenReady(playWhenReady: Boolean) {
        anotarOrigen()
        super.setPlayWhenReady(playWhenReady)
      }
    }
    val builder = MediaSession.Builder(this, jugador)
    packageManager.getLaunchIntentForPackage(packageName)?.let { abrir ->
      builder.setSessionActivity(
        PendingIntent.getActivity(
          this, 0, abrir, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
      )
    }
    sesion = builder.build()
  }

  private fun anotarOrigen() {
    ultimoOrigen = sesion?.controllerForCurrentRequest?.packageName ?: "interno"
  }

  override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = sesion

  // Si el oyente cierra la app desde recientes con la radio sonando, sigue
  // sonando (como cualquier radio); si estaba parada, el servicio se apaga.
  override fun onTaskRemoved(rootIntent: Intent?) {
    val p = sesion?.player
    if (p == null || !p.playWhenReady || p.mediaItemCount == 0) {
      stopSelf()
    }
  }

  override fun onDestroy() {
    contador?.cerrar()
    contador = null
    sesion?.run {
      player.release()
      release()
    }
    sesion = null
    super.onDestroy()
  }
}
