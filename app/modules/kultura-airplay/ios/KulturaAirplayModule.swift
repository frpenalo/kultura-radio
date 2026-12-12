import AVFoundation
import AVKit
import ExpoModulesCore

// AirPlay en iPhone: el equivalente de Chromecast. Apple solo abre su
// selector cuando el oyente toca su boton nativo, asi que la vista va
// invisible encima de la fila de Mas.
// Ademas anota la ultima causa de una pausa del reproductor (motor-expo.js):
// en iOS un corte de red llega como pausa limpia, igual que la del oyente.
public class KulturaAirplayModule: Module {
  private let detector = AVRouteDetector()
  private var avisos: [NSObjectProtocol] = []
  private var vigias: [NSObjectProtocol] = []
  private let candado = NSLock()
  private var causa = ""
  private var causaEn: TimeInterval = 0

  public func definition() -> ModuleDefinition {
    Name("KulturaAirplay")

    Events("cambio")

    OnCreate {
      self.vigilarCausas()
    }

    OnDestroy {
      self.vigias.forEach { NotificationCenter.default.removeObserver($0) }
      self.vigias = []
    }

    Function("ultimaCausa") { () -> [String: Any] in
      self.candado.lock()
      defer { self.candado.unlock() }
      let hace = self.causaEn > 0 ? Int((ProcessInfo.processInfo.systemUptime - self.causaEn) * 1000) : -1
      return ["tipo": self.causa, "hace": hace]
    }

    // La deteccion de rutas gasta bateria: solo mientras JS escucha (Mas abierta).
    OnStartObserving {
      self.detector.isRouteDetectionEnabled = true
      let centro = NotificationCenter.default
      self.avisos = [
        centro.addObserver(forName: .AVRouteDetectorMultipleRoutesDetectedDidChange, object: self.detector, queue: .main) { [weak self] _ in
          self?.avisar()
        },
        centro.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil, queue: .main) { [weak self] _ in
          self?.avisar()
        },
      ]
    }

    OnStopObserving {
      self.detector.isRouteDetectionEnabled = false
      self.avisos.forEach { NotificationCenter.default.removeObserver($0) }
      self.avisos = []
    }

    Function("estado") { () -> [String: Any] in
      return self.estado()
    }

    View(KulturaAirplayView.self) {}
  }

  private func estado() -> [String: Any] {
    let salida = AVAudioSession.sharedInstance().currentRoute.outputs.first { $0.portType == .airPlay }
    return [
      "hay": detector.multipleRoutesDetected || salida != nil,
      "nombre": salida?.portName ?? "",
    ]
  }

  private func avisar() {
    sendEvent("cambio", estado().mapValues { $0 as Any? })
  }

  private func marcar(_ tipo: String) {
    candado.lock()
    causa = tipo
    causaEn = ProcessInfo.processInfo.systemUptime
    candado.unlock()
  }

  private func vigilarCausas() {
    let centro = NotificationCenter.default
    vigias = [
      centro.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: nil) { [weak self] n in
        if (n.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt) == AVAudioSession.InterruptionType.began.rawValue {
          self?.marcar("interrupcion")
        }
      },
      centro.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil, queue: nil) { [weak self] n in
        if (n.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt) == AVAudioSession.RouteChangeReason.oldDeviceUnavailable.rawValue {
          self?.marcar("ruta")
        }
      },
      centro.addObserver(forName: .AVPlayerItemFailedToPlayToEndTime, object: nil, queue: nil) { [weak self] _ in
        self?.marcar("falla")
      },
      centro.addObserver(forName: .AVPlayerItemPlaybackStalled, object: nil, queue: nil) { [weak self] _ in
        self?.marcar("atasco")
      },
    ]
  }
}

// El boton de Apple ocupa solo el icono: se estira a toda la fila para que
// cualquier toque abra el selector.
final class SelectorCompleto: AVRoutePickerView {
  override func layoutSubviews() {
    super.layoutSubviews()
    subviews.forEach { if $0 is UIButton { $0.frame = bounds } }
  }
}

final class KulturaAirplayView: ExpoView {
  private let selector = SelectorCompleto()

  required init(appContext: AppContext? = nil) {
    super.init(appContext: appContext)
    selector.tintColor = .clear
    selector.activeTintColor = .clear
    selector.prioritizesVideoDevices = false
    selector.frame = bounds
    selector.autoresizingMask = [.flexibleWidth, .flexibleHeight]
    addSubview(selector)
  }
}
