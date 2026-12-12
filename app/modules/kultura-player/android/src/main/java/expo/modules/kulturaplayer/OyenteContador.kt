package expo.modules.kulturaplayer

import android.content.Context
import android.os.Handler
import android.os.Looper
import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom
import java.util.concurrent.Executors

// Conteo de personas que escuchan (anonimo): un id al azar guardado en el telefono.
// Avisa al servidor al empezar a sonar, cada 5 min mientras suena y al parar. Una
// pausa de menos de 20 s (rebuffer, cambio de fuente) no corta la escucha.
class OyenteContador(context: Context) {
  private val principal = Handler(Looper.getMainLooper())
  private val red = Executors.newSingleThreadExecutor()
  private val id: String
  private var sonando = false

  init {
    val prefs = context.getSharedPreferences("kultura_oyente", Context.MODE_PRIVATE)
    val guardado = prefs.getString("id", null)
    id = if (guardado != null && ID_VALIDO.matches(guardado)) guardado else {
      val r = SecureRandom()
      val nuevo = (1..24).map { LETRAS[r.nextInt(LETRAS.length)] }.joinToString("")
      prefs.edit().putString("id", nuevo).apply()
      nuevo
    }
  }

  private val sigue = object : Runnable {
    override fun run() {
      avisar("sigue")
      principal.postDelayed(this, CADA_MS)
    }
  }

  private val fin = Runnable {
    sonando = false
    principal.removeCallbacks(sigue)
    avisar("fin")
  }

  fun suena() {
    principal.removeCallbacks(fin)
    if (sonando) return
    sonando = true
    avisar("inicio")
    principal.postDelayed(sigue, CADA_MS)
  }

  fun calla() {
    if (!sonando) return
    principal.removeCallbacks(fin)
    principal.postDelayed(fin, GRACIA_MS)
  }

  fun cerrar() {
    principal.removeCallbacks(fin)
    if (sonando) fin.run()
    red.shutdown()
  }

  private fun avisar(ev: String) {
    val cuerpo = "{\"id\":\"$id\",\"p\":\"android\",\"ev\":\"$ev\"}".toByteArray()
    try {
      red.execute {
        try {
          val c = URL(URL_AVISO).openConnection() as HttpURLConnection
          c.requestMethod = "POST"
          c.connectTimeout = 10_000
          c.readTimeout = 10_000
          c.doOutput = true
          c.setRequestProperty("Content-Type", "application/json")
          c.outputStream.use { it.write(cuerpo) }
          c.responseCode
          c.disconnect()
        } catch (e: Exception) {
        }
      }
    } catch (e: Exception) {
    }
  }

  companion object {
    private const val URL_AVISO = "https://kulturaradio.com/api/oyente"
    private const val CADA_MS = 5 * 60 * 1000L
    private const val GRACIA_MS = 20 * 1000L
    private const val LETRAS = "abcdefghijklmnopqrstuvwxyz0123456789"
    private val ID_VALIDO = Regex("^[a-z0-9]{16,40}$")
  }
}
