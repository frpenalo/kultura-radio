Pod::Spec.new do |s|
  s.name           = 'KulturaAirplay'
  s.version        = '1.0.0'
  s.summary        = 'AirPlay para Kultura Radio'
  s.description    = 'Selector de AirPlay y deteccion de bocinas y TVs AirPlay'
  s.license        = 'MIT'
  s.author         = 'Softmedia, LLC'
  s.homepage       = 'https://kulturaradio.com'
  s.platforms      = { :ios => '16.4' }
  s.swift_version  = '5.9'
  s.source         = { git: '' }
  s.static_framework = true

  s.dependency 'ExpoModulesCore'

  s.source_files = "**/*.{h,m,swift}"
  s.pod_target_xcconfig = {
    'DEFINES_MODULE' => 'YES',
    'SWIFT_COMPILATION_MODE' => 'wholemodule'
  }
end
