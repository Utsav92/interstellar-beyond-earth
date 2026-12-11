import AVFoundation
import os

/// Original synthesised audio. In "vacuum" mode only cabin, suit and structure-borne
/// sounds are produced; cinematic mode adds an exterior pad outside the ship.
final class SpaceAudio {
    enum Cue { case click, success, warning, impact, dock }

    private struct Voice { var freq: Double; var time = 0.0; var length: Double; var gain: Double; var noise: Bool }
    private struct State {
        var hum = 0.0, rumble = 0.0, hiss = 0.0, breath = 0.0, pad = 0.0
        var voices: [Voice] = []
    }

    private let engine = AVAudioEngine()
    private let synth = AVSpeechSynthesizer()
    private let state = OSAllocatedUnfairLock(initialState: State())
    private var started = false

    func start() {
        guard !started else { return }
        started = true
        let rate = 44100.0
        let format = AVAudioFormat(standardFormatWithSampleRate: rate, channels: 2)!
        var phase = 0.0, low = 0.0, low2 = 0.0, seed: UInt32 = 12345
        let lock = state
        let source = AVAudioSourceNode(format: format) { _, _, frames, list -> OSStatus in
            let buffers = UnsafeMutableAudioBufferListPointer(list)
            lock.withLockUnchecked { s in
                for i in 0..<Int(frames) {
                    seed = seed &* 1664525 &+ 1013904223
                    let white = Double(seed) / Double(UInt32.max) * 2 - 1
                    low += (white - low) * 0.012
                    low2 += (white - low2) * 0.2
                    phase += 1 / rate
                    var v = (sin(phase * 2 * .pi * 55) * 0.5 + sin(phase * 2 * .pi * 110.4) * 0.25) * s.hum * 0.09
                    v += low * s.rumble * 1.6                       // main engine through the structure
                    v += (white - low2) * s.hiss * 0.05             // thruster valves
                    let cycle = sin(phase * 2 * .pi / 4.2)          // suit breathing
                    v += low2 * s.breath * max(0, abs(cycle) - 0.25) * 0.22
                    v += (sin(phase * 2 * .pi * 98) + sin(phase * 2 * .pi * 146.8) + sin(phase * 2 * .pi * 220.5))
                        * s.pad * 0.02 * (0.7 + 0.3 * sin(phase * 0.3))
                    var k = 0
                    while k < s.voices.count {
                        var c = s.voices[k]
                        let env = max(0, 1 - c.time / c.length)
                        v += (c.noise ? low2 * 2 : sin(c.time * 2 * .pi * c.freq)) * env * env * c.gain
                        c.time += 1 / rate
                        if c.time >= c.length { s.voices.remove(at: k) } else { s.voices[k] = c; k += 1 }
                    }
                    let out = Float(max(-0.8, min(0.8, v)))
                    for b in buffers { b.mData!.assumingMemoryBound(to: Float.self)[i] = out }
                }
            }
            return noErr
        }
        engine.attach(source)
        engine.connect(source, to: engine.mainMixerNode, format: format)
        try? AVAudioSession.sharedInstance().setCategory(.playback, options: .mixWithOthers)
        try? AVAudioSession.sharedInstance().setActive(true)
        try? engine.start()
    }

    func update(thrust: Double, rcs: Double, powered: Bool, location: Int, cinematic: Bool, active: Bool) {
        state.withLockUnchecked { s in
            s.hum = active ? (location == 2 ? 0 : powered || location == 1 ? 1 : 0.35) : 0.35
            s.rumble = active && location == 0 ? thrust : 0
            s.hiss = active && location == 0 ? rcs : 0
            s.breath = active && location == 2 ? 1 : 0
            s.pad = cinematic && location != 1 ? 1 : 0
        }
    }

    func play(_ cue: Cue) {
        let voices: [Voice]
        switch cue {
        case .click: voices = [Voice(freq: 1400, length: 0.06, gain: 0.2, noise: false)]
        case .success: voices = [Voice(freq: 660, length: 0.35, gain: 0.16, noise: false),
                                 Voice(freq: 990, length: 0.55, gain: 0.12, noise: false)]
        case .warning: voices = [Voice(freq: 220, length: 0.5, gain: 0.3, noise: false),
                                 Voice(freq: 233, length: 0.5, gain: 0.25, noise: false)]
        case .impact: voices = [Voice(freq: 60, length: 0.7, gain: 0.5, noise: false),
                                Voice(freq: 0, length: 0.4, gain: 0.5, noise: true)]
        case .dock: voices = [Voice(freq: 82, length: 1.2, gain: 0.45, noise: false),
                              Voice(freq: 0, length: 0.25, gain: 0.35, noise: true)]
        }
        state.withLockUnchecked { $0.voices.append(contentsOf: voices) }
    }

    func speak(_ text: String) {
        synth.stopSpeaking(at: .immediate)
        let u = AVSpeechUtterance(string: text)
        u.voice = AVSpeechSynthesisVoice(language: "en-US")
        u.rate = 0.5
        u.volume = 0.8
        synth.speak(u)
    }

    func stopSpeech() { synth.stopSpeaking(at: .immediate) }
}
