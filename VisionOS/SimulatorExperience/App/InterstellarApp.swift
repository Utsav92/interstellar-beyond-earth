import RealityKit
import SwiftUI

@main
struct InterstellarApp: App {
    @State private var style: ImmersionStyle = .full

    var body: some SwiftUI.Scene {
        WindowGroup(id: "launcher") { LauncherView() }
            .windowResizability(.contentSize)
        ImmersiveSpace(id: "game") { GameSpace() }
            .immersionStyle(selection: $style, in: .full)
    }
}

/// 2D window: entry point and the way back in after leaving the immersive space.
struct LauncherView: View {
    @Environment(\.openImmersiveSpace) private var openSpace
    @Environment(\.dismissWindow) private var dismissWindow
    var model = GameModel.shared
    @State private var failed = false

    var body: some View {
        VStack(spacing: 16) {
            Text("INTERSTELLAR").font(.system(size: 40, weight: .heavy)).tracking(6)
            Text("BEYOND EARTH").tracking(8).foregroundStyle(.secondary)
            Button("Board Odyssey-X1") { Task { await enter() } }.controlSize(.large)
            if failed { Text("The immersive space could not be opened.").foregroundStyle(.red) }
        }
        .padding(40)
        .task {
            let args = ProcessInfo.processInfo.arguments
            if args.contains("-demo") || args.contains("-autoplay") || args.contains("-tour") { await enter() }
        }
    }

    private func enter() async {
        if case .opened = await openSpace(id: "game") { dismissWindow(id: "launcher") }
        else { failed = true }
    }
}

struct GameSpace: View {
    @Environment(\.dismissImmersiveSpace) private var dismissSpace
    @Environment(\.openWindow) private var openWindow
    @Environment(\.scenePhase) private var phase
    var model = GameModel.shared
    @State private var scene = SpaceScene()
    @State private var subscription: EventSubscription?

    var body: some View {
        RealityView { content, attachments in
            await scene.build()
            content.add(scene.root)
            subscription = content.subscribe(to: SceneEvents.Update.self) { event in
                scene.update(event.deltaTime)
                place(attachments)
            }
            for id in ids {
                if let e = attachments.entity(for: id) { scene.root.addChild(e) }
            }
            model.audio.start()
            model.immersiveOpen = true
            applyLaunchArguments()
        } update: { _, attachments in
            place(attachments)
        } attachments: {
            Attachment(id: "title") { TitlePanel(onExit: exit) }
            Attachment(id: "mission") { MissionPanel() }
            Attachment(id: "systems") { SystemsPanel() }
            Attachment(id: "docking") { DockingPanel() }
            Attachment(id: "controls") { ControlPanel() }
            Attachment(id: "nova") { NovaPanel() }
            Attachment(id: "pause") { PausePanel(recentre: { scene.recentre() }, onExit: exit) }
            Attachment(id: "result") { ResultPanel() }
            Attachment(id: "side") { SideMenu(zoom: { scene.zoomSolar($0) }, rotate: { scene.rotateSolar($0) }) }
            Attachment(id: "pauseButton") {
                Button { model.paused.toggle() } label: { Label("Pause", systemImage: "pause.fill") }
                    .padding(8).glassBackgroundEffect()
            }
        }
        .gesture(SpatialTapGesture().targetedToAnyEntity().onEnded { tap($0.entity) })
        .upperLimbVisibility(.visible)
        .onChange(of: phase) { _, new in
            if new != .active && model.screen == .mission { model.paused = true; model.saveCheckpoint() }
        }
        .onDisappear {
            subscription?.cancel()
            model.immersiveOpen = false
            model.held = []
        }
    }

    private let ids = ["title", "mission", "systems", "docking", "controls", "nova", "pause", "result", "side", "pauseButton"]

    /// Panels sit around the window, never in the centre of the view while flying.
    private func place(_ attachments: RealityViewAttachments) {
        let eye = scene.root.children.first?.position ?? [0, 1.35, 0]
        func put(_ id: String, _ show: Bool, _ offset: SIMD3<Float>, yaw: Float = 0, pitch: Float = 0, scale: Float = 1) {
            guard let e = attachments.entity(for: id) else { return }
            if e.isEnabled != show { e.isEnabled = show }
            e.position = eye + offset
            e.orientation = simd_quatf(angle: yaw, axis: [0, 1, 0]) * simd_quatf(angle: pitch, axis: [1, 0, 0])
            e.scale = .init(repeating: scale)
        }
        let playing = model.screen == .mission
        let over = playing && model.ui.status != 0
        let menu = playing && model.paused
        let hud = playing && !menu && !over
        let crew = model.ui.location != 0
        put("title", model.screen == .title, [0, 0.02, -1.15], scale: 0.9)
        put("mission", hud, [-0.6, 0.13, -0.92], yaw: 0.55, scale: 0.9)
        put("systems", hud, [0.6, 0.16, -0.92], yaw: -0.55, scale: 0.9)
        put("nova", hud, [0.6, -0.17, -0.86], yaw: -0.58, pitch: -0.12, scale: 0.72)
        put("docking", hud && !crew, [-0.58, -0.17, -0.86], yaw: 0.55, pitch: -0.12, scale: 0.8)
        put("controls", hud, crew ? [0, -0.31, -0.88] : [0, -0.225, -0.86], pitch: -0.25, scale: 0.52)
        put("pauseButton", hud, [0.0, 0.42, -0.92])
        put("pause", menu, [0, -0.03, -0.95], scale: 0.85)
        put("result", over && !menu, [0, 0.02, -1.0])
        put("side", model.screen == .solar || model.screen == .hangar || model.screen == .lab,
            model.screen == .lab ? [0, 0, -1.15] : [0.74, -0.02, -0.95], yaw: model.screen == .lab ? 0 : -0.55, scale: 0.85)
    }

    private func tap(_ entity: Entity) {
        if entity.name.hasPrefix("planet:") {
            model.destination = String(entity.name.dropFirst(7))
            model.audio.play(.click)
            return
        }
        guard model.screen == .mission, !model.paused else { return }
        let commands: [String: IbeCommand] = [
            "power": IBE_CMD_TOGGLE_POWER, "nav": IBE_CMD_TOGGLE_NAV, "target": IBE_CMD_LOCK_TARGET,
            "engine": IBE_CMD_ARM_ENGINE, "autopilot": IBE_CMD_TOGGLE_AUTOPILOT, "autodock": IBE_CMD_TOGGLE_AI_PILOT,
            "mode": IBE_CMD_CYCLE_MODE, "stabilise": IBE_CMD_TOGGLE_STABILISE, "hatch": IBE_CMD_ENTER_STATION]
        if let c = commands[entity.name] { model.command(c) }
    }

    private func exit() {
        model.saveProfile()
        Task {
            openWindow(id: "launcher")
            await dismissSpace()
        }
    }

    /// `-tour` walks through every screen and the whole mission for the recorded demo.
    /// Each `TOUR <time> <section> <sim speed>` line lets the editor cut and caption the recording.
    private func runTour() {
        Task { @MainActor in
            let m = model
            var section = ""
            @MainActor func mark(_ id: String, _ speed: Double = 1) {
                section = id; m.timeScale = speed
                print("TOUR \(Date().timeIntervalSince1970) \(id) \(speed)")
            }
            @MainActor func wait(_ s: Double) async { try? await Task.sleep(for: .seconds(s)) }
            @MainActor func until(_ done: () -> Bool) async {
                for _ in 0..<6000 where !done() { await wait(0.05) }
                if !done() { print("TOUR timeout in \(section)") }
            }
            m.profile.speech = false
            m.profile.paint = 0
            m.screen = .title
            await wait(3)
            mark("title"); await wait(5)
            mark("intro"); m.playIntro()
            for _ in m.introText.indices { await wait(1.9); m.advanceIntro() }
            m.screen = .hangar; mark("hangar")
            for paint in [0, 1, 2, 0] { m.profile.paint = paint; await wait(2) }
            m.screen = .solar; mark("solar")
            for body in ["earth", "mars", "jupiter", "saturn"] { m.destination = body; await wait(2.1) }
            m.screen = .lab; mark("lab"); await wait(8)

            m.autoplay = false; m.start(.mission); mark("startup"); await wait(2)
            for c in [IBE_CMD_TOGGLE_POWER, IBE_CMD_TOGGLE_NAV, IBE_CMD_LOCK_TARGET] { m.command(c); await wait(1.5) }
            m.ask("What is our next objective?"); await wait(2.5)
            for _ in 0..<3 { m.command(IBE_CMD_CYCLE_MODE); await wait(0.9) }

            m.autoplay = true; mark("approach", 6)
            await until { m.sim.aiPilot != 0 || m.sim.docked != 0 }
            mark("autodock", 2); m.ask("How do I dock?")
            await until { m.sim.docked != 0 }
            mark("docked", 0); await wait(2)
            m.paused = true; mark("pause", 0); await wait(5); m.paused = false
            mark("station", 3)
            await until { m.sim.location == 2 }
            mark("eva", 4)
            await until { m.sim.location != 2 }
            mark("return", 3)
            await until { m.sim.status != 0 }
            mark("complete"); await wait(8)

            m.autoplay = true; m.start(.training); mark("training", 3); await wait(8)
            m.autoplay = false; m.start(.free); mark("free"); await wait(1)
            for c in [IBE_CMD_TOGGLE_POWER, IBE_CMD_TOGGLE_NAV] { m.command(c) }
            m.ask("Explain what I see outside"); await wait(4)
            m.screen = .title; mark("end"); await wait(5)
            mark("done")
        }
    }

    /// `-demo <scene>` jumps to a state by running the real simulation; `-autoplay` lets the bot fly.
    private func applyLaunchArguments() {
        let args = ProcessInfo.processInfo.arguments
        func value(_ flag: String) -> String? {
            args.firstIndex(of: flag).flatMap { $0 + 1 < args.count ? args[$0 + 1] : nil }
        }
        if args.contains("-tour") { runTour(); return }
        if args.contains("-autoplay") {
            model.autoplay = true
            model.profile.speech = false
            model.timeScale = value("-speed").flatMap(Double.init) ?? 1
            model.start(.mission)
            return
        }
        guard let demo = value("-demo") else {
            if !model.profile.introSeen { model.playIntro() }
            return
        }
        model.profile.speech = false
        switch demo {
        case "solar": model.screen = .solar; model.destination = "saturn"
        case "hangar": model.screen = .hangar
        case "lab": model.screen = .lab
        case "title": model.screen = .title
        case "intro": model.playIntro()
        default:
            model.start(.mission)
            model.autoplay = true
            switch demo {
            case "approach": model.fastForward { s in ibe_docking(&s).range < 28 }
                model.command(IBE_CMD_TOGGLE_AI_PILOT)
            case "dock": model.fastForward { s in ibe_docking(&s).range < 7 }
            case "station": model.fastForward { s in s.location == 1 && s.crewPos.z < -8 }
            case "eva": model.fastForward { s in s.location == 2 && s.tasks & UInt32(IBE_TASK_COLLAR) != 0 }
            case "complete": model.fastForward { s in s.status != 0 }
            case "pause": model.paused = true
            default: break
            }
            model.autoplay = demo == "complete"
            model.ui = model.sim
            if demo != "cockpit" && demo != "complete" && demo != "approach" && demo != "pause" { model.paused = false }
            if demo == "cockpit" { model.message = model.mission.dialogue[0] }
            // hold the pose for a still picture
            if ["dock", "station", "eva"].contains(demo) { model.timeScale = 0 }
        }
    }
}
