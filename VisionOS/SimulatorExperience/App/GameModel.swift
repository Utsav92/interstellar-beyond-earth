import CoreML
import Foundation
import GameController
import Observation
import QuartzCore

enum Screen: String { case title, mission, solar, hangar, lab }
enum Activity: String, Codable { case mission, free, training }

struct MissionData: Decodable {
    struct Reward: Decodable { let sciencePoints: Int }
    let title: String
    let description: String
    let reward: Reward
    let parameters: [String: Double]
    let dialogue: [String]
}

struct Planet: Decodable, Identifiable {
    let id, name, fact: String
    let radiusKm, au, periodDays, meanLongitudeDeg: Double
    let color: [Double]
    let playable: Bool?
    let rings: Bool?
}

struct Profile: Codable {
    var sciencePoints = 0
    var completed = 0
    var bestScore = 0
    var extendedTanks = false
    var paint = 0
    var cabinLight = 0
    var eyeHeight = 0.0          // metres, added to the recentred height
    var largeText = false
    var snapTurn = true
    var turnSpeed = 1.0
    var moveSpeed = 1.0
    var cinematicAudio = false
    var speech = true
    var exploration = false      // difficulty: no resource depletion
    var introSeen = false
}

@MainActor @Observable
final class GameModel {
    static let shared = GameModel()

    @ObservationIgnored var sim = IbeSim()
    /// Throttled copy of `sim` for SwiftUI.
    var ui = IbeSim()
    var screen: Screen = .title
    var activity: Activity = .mission
    var paused = false
    var message = "Welcome aboard Odyssey-X1."
    var novaReply = "NOVA online. Ask me about the ship or the mission."
    var autoplay = false
    var timeScale = 1.0
    var introLine: Int? = nil
    var destination = "earth"
    var profile = Profile()
    var hasSave = false
    var immersiveOpen = false
    var aiCommand: [Float] = [0, 0, 0, 0, 0, 0]
    var aiAvailable = false
    var aiLatencyMs = 0.0
    var rewardGranted = 0

    // Hold-to-act controls from panels.
    @ObservationIgnored var held: Set<String> = []
    var throttle = 0.0

    let mission: MissionData
    let planets: [Planet]
    let audio = SpaceAudio()
    @ObservationIgnored private let autodock = AutoDockPilot()
    @ObservationIgnored private var accumulator = 0.0
    @ObservationIgnored private var uiClock = 0.0
    @ObservationIgnored private var aiSteps = 0
    @ObservationIgnored private var keyLatch: Set<Int> = []
    @ObservationIgnored private var loggedPad = false

    private static func decode<T: Decodable>(_ name: String, as type: T.Type) -> T {
        let url = Bundle.main.url(forResource: name, withExtension: "json")!
        return try! JSONDecoder().decode(type, from: Data(contentsOf: url))
    }
    private var documents: URL { FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0] }
    private var saveURL: URL { documents.appendingPathComponent("checkpoint.bin") }
    private var profileURL: URL { documents.appendingPathComponent("profile.json") }

    private init() {
        mission = Self.decode("mission01", as: MissionData.self)
        struct System: Decodable { let bodies: [Planet] }
        planets = Self.decode("solar_system", as: System.self).bodies
        if let d = try? Data(contentsOf: profileURL), let p = try? JSONDecoder().decode(Profile.self, from: d) { profile = p }
        hasSave = FileManager.default.fileExists(atPath: saveURL.path)
        aiAvailable = autodock.available
        reset(.mission)
    }

    // MARK: - lifecycle

    private func parameters(for activity: Activity) -> IbeParams {
        var p = IbeParams()
        ibe_default_params(&p)
        for (key, value) in mission.parameters { _ = ibe_set_param(&p, key, value) }
        if profile.extendedTanks { p.fuelStart += 40 }
        if activity == .free || profile.exploration { p.resourceDrain = 0 }
        if activity != .mission { p.timeLimitSec = 36000 }
        if activity == .training { p.startX = 2.5; p.startY = -1.5; p.startZ = 32 }
        return p
    }

    func reset(_ activity: Activity) {
        self.activity = activity
        var p = parameters(for: activity)
        ibe_reset(&sim, &p)
        if activity == .training {
            for c in [IBE_CMD_TOGGLE_POWER, IBE_CMD_TOGGLE_NAV, IBE_CMD_LOCK_TARGET] { _ = ibe_command(&sim, c, nil, 0) }
            var none = IbeInput()
            ibe_step(&sim, &none, 1.0 / 60)
        }
        ui = sim
        paused = false
        held = []
        throttle = 0
        rewardGranted = 0
        aiCommand = [0, 0, 0, 0, 0, 0]
    }

    func start(_ activity: Activity) {
        reset(activity)
        screen = .mission
        switch activity {
        case .mission: say(mission.dialogue[0])
        case .free: say("Free exploration. Resources will not run down.")
        case .training: say("Docking academy. Hold your closing speed under thirty centimetres per second.")
        }
    }

    func playIntro() {
        screen = .title
        introLine = 0
        say(introText[0])
    }
    let introText = [
        "Eleven days ago a repeating signal reached Meridian station from beyond the solar system.",
        "Then Meridian's antenna failed, and the recording is still aboard.",
        "You are flying Odyssey-X1. Dock, recover the data and bring the station back online.",
        "INTERSTELLAR: BEYOND EARTH. A new frontier awaits."
    ]
    func advanceIntro() {
        guard let i = introLine else { return }
        if i + 1 < introText.count { introLine = i + 1; say(introText[i + 1]) }
        else { introLine = nil; profile.introSeen = true; saveProfile() }
    }
    func skipIntro() { introLine = nil; audio.stopSpeech(); profile.introSeen = true; saveProfile() }

    // MARK: - persistence

    func saveCheckpoint(manual: Bool = false) {
        guard activity == .mission, sim.status == 0 else {
            if manual { message = "Only an active Mission 01 can be saved." }
            return
        }
        var data = Data(count: Int(ibe_save_size()))
        data.withUnsafeMutableBytes { ibe_save(&sim, $0.baseAddress!) }
        do { try data.write(to: saveURL, options: .atomic); hasSave = true; if manual { message = "Progress saved." } }
        catch { message = "Save failed: \(error.localizedDescription)" }
    }

    func continueMission() {
        guard let data = try? Data(contentsOf: saveURL) else { message = "No saved mission."; return }
        var loaded = IbeSim()
        let ok = data.withUnsafeBytes { ibe_load(&loaded, $0.baseAddress!, Int32(data.count)) }
        guard ok else { message = "The save file is damaged or from another version."; return }
        sim = loaded; ui = loaded; activity = .mission; screen = .mission; paused = false
        message = "Mission restored."
    }

    func saveProfile() {
        if let d = try? JSONEncoder().encode(profile) { try? d.write(to: profileURL, options: .atomic) }
    }

    func buyExtendedTanks() {
        guard !profile.extendedTanks, profile.sciencePoints >= 200 else { message = "Needs 200 science points."; return }
        profile.sciencePoints -= 200
        profile.extendedTanks = true
        saveProfile()
        message = "Extended tanks fitted: +40 kg propellant from the next mission."
    }

    // MARK: - commands

    func say(_ text: String) {
        message = text
        if profile.speech { audio.speak(text) }
    }

    func command(_ c: IbeCommand) {
        var buffer = [CChar](repeating: 0, count: 200)
        let ok = ibe_command(&sim, c, &buffer, 200)
        message = String(cString: buffer)
        audio.play(ok ? .click : .warning)
        print("IBE command \(c.rawValue) accepted=\(ok) range=\(String(format: "%.1f", ibe_docking(&sim).range)) \(message)")
        var none = IbeInput()
        if ok, sim.status == 0 {            // let objective logic see the change at once
            let events = sim.events
            ibe_step(&sim, &none, 1.0 / 600)
            handle(sim.events | events)
        }
        ui = sim
    }

    func ask(_ question: String) {
        var buffer = [CChar](repeating: 0, count: 420)
        ibe_nova(&sim, question, &buffer, 420)
        novaReply = String(cString: buffer)
        if profile.speech { audio.speak(novaReply) }
        ui = sim
    }

    /// Station "teleport" locomotion between the three work points.
    func teleport(_ target: String) {
        guard sim.location == Int32(IBE_LOC_STATION.rawValue) else { return }
        var p = target == "hatch" ? ibe_hatch_position() : target == "airlock" ? ibe_airlock_inside() : ibe_task_position(UInt32(IBE_TASK_DATA))
        if target == "data" { p.z += 1 }
        sim.crewPos = p
        sim.crewVel = IbeVec3()
        sim.crewYaw = 0
        ui = sim
    }

    func snapTurn(_ direction: Double) {
        guard sim.location != Int32(IBE_LOC_COCKPIT.rawValue) else { return }
        sim.crewYaw += direction * .pi / 12
        ui = sim
    }

    // MARK: - input

    private func gatherInput() -> IbeInput {
        func axis(_ plus: String, _ minus: String) -> Double {
            (held.contains(plus) ? 1 : 0) - (held.contains(minus) ? 1 : 0)
        }
        var tx = axis("right", "left"), ty = axis("up", "down"), tz = axis("back", "forward")
        var pitch = axis("pitchUp", "pitchDown"), yaw = axis("yawLeft", "yawRight"), roll = axis("rollLeft", "rollRight")
        var interact = held.contains("interact")
        var thr = throttle

        if let k = GCKeyboard.coalesced?.keyboardInput {
            func down(_ c: GCKeyCode) -> Double { k.button(forKeyCode: c)?.isPressed == true ? 1 : 0 }
            tx += down(.keyD) - down(.keyA)
            ty += down(.keyR) - down(.keyF)
            tz += down(.keyS) - down(.keyW)
            pitch += down(.upArrow) - down(.downArrow)
            yaw += down(.leftArrow) - down(.rightArrow)
            roll += down(.keyQ) - down(.keyE)
            if down(.spacebar) > 0 { interact = true }
            if down(.leftShift) > 0 { thr = 1 }
            let toggles: [(GCKeyCode, IbeCommand)] = [(.one, IBE_CMD_TOGGLE_POWER), (.two, IBE_CMD_TOGGLE_NAV),
                (.three, IBE_CMD_LOCK_TARGET), (.four, IBE_CMD_TOGGLE_AUTOPILOT), (.five, IBE_CMD_TOGGLE_AI_PILOT)]
            for (code, cmd) in toggles { edge(Int(code.rawValue), down(code) > 0) { command(cmd) } }
            edge(Int(GCKeyCode.keyP.rawValue), down(.keyP) > 0) { paused.toggle() }
        }
        if let pad = GCController.current?.extendedGamepad {
            // dead zone: resting sticks must not move the ship or cancel AutoDock
            func stick(_ v: Float) -> Double { abs(v) < 0.18 ? 0 : Double(v) }
            if !loggedPad { loggedPad = true; print("IBE controller \(GCController.current?.vendorName ?? "?") \(GCController.current?.productCategory ?? "?")") }
            tx += stick(pad.leftThumbstick.xAxis.value)
            tz -= stick(pad.leftThumbstick.yAxis.value)
            ty += Double(pad.rightShoulder.value - pad.leftShoulder.value)
            yaw -= stick(pad.rightThumbstick.xAxis.value)
            pitch += stick(pad.rightThumbstick.yAxis.value)
            roll += (pad.buttonX.isPressed ? 1 : 0) - (pad.buttonB.isPressed ? 1 : 0)
            thr = max(thr, Double(pad.rightTrigger.value))
            if pad.buttonA.isPressed { interact = true }
            edge(-1, pad.buttonMenu.isPressed) { paused.toggle() }
        }

        var out = IbeInput()
        let crew = sim.location != Int32(IBE_LOC_COCKPIT.rawValue)
        let move = crew ? profile.moveSpeed : 1
        out.translate = IbeVec3(x: tx * move, y: ty * move, z: tz * move)
        out.rotate = IbeVec3(x: pitch, y: yaw * (crew ? profile.turnSpeed : 1), z: roll)
        if crew && profile.snapTurn { out.rotate.y = 0 }
        out.throttle = thr
        out.interact = interact ? 1 : 0
        return out
    }

    private func edge(_ key: Int, _ pressed: Bool, _ action: () -> Void) {
        if pressed, !keyLatch.contains(key) { keyLatch.insert(key); action() }
        if !pressed { keyLatch.remove(key) }
    }

    // MARK: - simulation loop

    func update(_ dt: Double) {
        var input = gatherInput()
        if screen == .mission && !paused && sim.status == 0 {
            accumulator += min(dt, 0.1) * timeScale
            var events: UInt32 = 0
            while accumulator >= 1.0 / 60 && sim.status == 0 {
                accumulator -= 1.0 / 60
                // each step gets its own copy: a pilot's command must not look like manual input to the next step
                var step = input
                if autoplay { botInput(&step) }
                if sim.aiPilot != 0 {
                    let manual = !autoplay && (abs(input.translate.x) + abs(input.translate.y) + abs(input.translate.z)
                                               + abs(input.rotate.x) + abs(input.rotate.y) + abs(input.rotate.z)) > 0.2
                    if manual { print("IBE manual override \(input.translate) \(input.rotate)"); command(IBE_CMD_TOGGLE_AI_PILOT) }
                    else { neuralInput(&step) }
                }
                ibe_step(&sim, &step, 1.0 / 60)
                events |= sim.events
            }
            handle(events)
        }
        uiClock += dt
        if uiClock > 0.1 { uiClock = 0; ui = sim }
        audio.update(thrust: sim.thrustLevel, rcs: sim.rcsLevel, powered: sim.power != 0,
                     location: Int(sim.location), cinematic: profile.cinematicAudio,
                     active: screen == .mission && !paused && sim.status == 0)
    }

    /// Autoplay: the scripted bot, handing the last 40 m to the neural pilot.
    private func botInput(_ input: inout IbeInput) {
        let wantsNeural = autodock.available && sim.docked == 0 && sim.location == 0
            && sim.targetLocked != 0 && ibe_docking(&sim).range < 40
        if wantsNeural {
            if sim.aiPilot == 0 { command(IBE_CMD_TOGGLE_AI_PILOT) }
            if sim.aiPilot != 0 { return }
        }
        ibe_bot(&sim, &input)
    }

    /// AutoDock decides every IBE_RL_SUBSTEPS physics steps, as in training.
    private func neuralInput(_ input: inout IbeInput) {
        if aiSteps % Int(IBE_RL_SUBSTEPS) == 0 {
            let t0 = CACurrentMediaTime()
            guard let a = autodock.action(for: &sim) else {
                print("IBE autodock inference failed")
                command(IBE_CMD_TOGGLE_AI_PILOT)
                message = "AutoDock model is unavailable."
                return
            }
            aiLatencyMs = (CACurrentMediaTime() - t0) * 1000
            aiCommand = a
        }
        aiSteps += 1
        input = IbeInput()
        input.translate = IbeVec3(x: Double(aiCommand[0]), y: Double(aiCommand[1]), z: Double(aiCommand[2]))
        input.rotate = IbeVec3(x: Double(aiCommand[3]), y: Double(aiCommand[4]), z: Double(aiCommand[5]))
    }

    /// Where the policy would take the ship, by rolling it forward in the same physics.
    func predictedPath() -> [IbeVec3] {
        guard sim.aiPilot != 0 else { return [] }
        var ghost = sim
        var points: [IbeVec3] = []
        for _ in 0..<60 where ghost.docked == 0 && ghost.status == 0 {
            guard let a = autodock.action(for: &ghost) else { break }
            var i = IbeInput()
            i.translate = IbeVec3(x: Double(a[0]), y: Double(a[1]), z: Double(a[2]))
            i.rotate = IbeVec3(x: Double(a[3]), y: Double(a[4]), z: Double(a[5]))
            for _ in 0..<(Int(IBE_RL_SUBSTEPS) * 4) where ghost.docked == 0 { ibe_step(&ghost, &i, 1.0 / 60) }
            var p = ghost.pos
            let nose = ibe_rotate(ghost.att, IbeVec3(x: 0, y: 0, z: -4))
            p.x += nose.x; p.y += nose.y; p.z += nose.z
            points.append(p)
        }
        return points
    }

    private func handle(_ events: UInt32) {
        guard events != 0 else { return }
        if events & ~UInt32(IBE_EVT_SWITCH) != 0 {
            print("IBE events=\(events) t=\(String(format: "%.1f", sim.time)) objective=\(ibe_current_objective(&sim)) ai=\(sim.aiPilot) status=\(sim.status) score=\(sim.score) hull=\(String(format: "%.2f", sim.hull)) fuel=\(String(format: "%.1f", sim.fuel)) latencyMs=\(String(format: "%.2f", aiLatencyMs))")
        }
        func has(_ bit: Int) -> Bool { events & UInt32(bit) != 0 }
        if has(Int(IBE_EVT_COLLISION)) { audio.play(.impact); message = "Collision! Hull \(Int(sim.hull * 100))%." }
        if has(Int(IBE_EVT_CONTACT_REJECTED)) {
            audio.play(.warning)
            message = "Docking rejected: \(String(cString: ibe_contact_text(sim.contactReason))). Back off and retry."
        }
        if has(Int(IBE_EVT_DOCKED)) { audio.play(.dock) }
        if has(Int(IBE_EVT_ITEM)) { audio.play(.success) }
        if has(Int(IBE_EVT_OBJECTIVE)) && activity == .mission {
            audio.play(.success)
            let i = Int(ibe_current_objective(&sim))
            if i < mission.dialogue.count { say(mission.dialogue[i]) }
            saveCheckpoint()
        }
        if has(Int(IBE_EVT_FAILED)) {
            audio.play(.warning)
            say("Mission failed: \(String(cString: ibe_failure_text(sim.failure))). Restart when ready.")
        }
        if has(Int(IBE_EVT_SUCCESS)) && activity == .mission {
            if !autoplay {                      // scripted runs earn nothing
                rewardGranted = mission.reward.sciencePoints
                profile.sciencePoints += rewardGranted
                profile.completed += 1
                profile.bestScore = max(profile.bestScore, Int(sim.score))
                saveProfile()
                try? FileManager.default.removeItem(at: saveURL)
                hasSave = false
            }
        }
        ui = sim
    }

    /// Demo helper: run the real simulation with the bot until a condition holds.
    func fastForward(until condition: (inout IbeSim) -> Bool) {
        for _ in 0..<(60 * 900) {
            if condition(&sim) || sim.status != 0 { break }
            var input = IbeInput()
            ibe_bot(&sim, &input)
            ibe_step(&sim, &input, 1.0 / 60)
        }
        ui = sim
    }
}

/// AutoDock PPO policy, run through Core ML.
final class AutoDockPilot {
    private let model: MLModel?
    var available: Bool { model != nil }

    init() {
        let config = MLModelConfiguration()
        config.computeUnits = .cpuOnly      // 20 k parameters: CPU is fastest
        model = Bundle.main.url(forResource: "AutoDockPolicy", withExtension: "mlmodelc")
            .flatMap { try? MLModel(contentsOf: $0, configuration: config) }
    }

    func action(for sim: inout IbeSim) -> [Float]? {
        var obs = [Float](repeating: 0, count: Int(IBE_RL_OBS))
        ibe_rl_observe(&sim, &obs)
        guard let model,
              let array = try? MLMultiArray(shape: [1, NSNumber(value: IBE_RL_OBS)], dataType: .float32) else { return nil }
        for (i, v) in obs.enumerated() { array[i] = NSNumber(value: v) }
        guard let input = try? MLDictionaryFeatureProvider(dictionary: ["obs": array]),
              let out = try? model.prediction(from: input),
              let a = out.featureValue(for: "action")?.multiArrayValue, a.count == Int(IBE_RL_ACT) else { return nil }
        let values = (0..<a.count).map { a[$0].floatValue }
        // never forward a non-finite or out-of-range command to the thrusters
        guard values.allSatisfy({ $0.isFinite }) else { return nil }
        return values.map { min(1, max(-1, $0)) }
    }
}
