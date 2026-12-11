import SwiftUI

private let ink = Color(red: 0.62, green: 0.84, blue: 1)
private let warm = Color(red: 1, green: 0.74, blue: 0.4)

extension View {
    func glass(_ width: CGFloat) -> some View {
        padding(18).frame(width: width).glassBackgroundEffect()
    }
}

/// Press-and-hold control that feeds the simulation while pressed.
struct HoldButton: View {
    let title: String
    let key: String
    var width: CGFloat = 92
    @State private var down = false
    var body: some View {
        Text(title)
            .font(.system(size: 17, weight: .semibold))
            .frame(width: width, height: 56)
            .background(down ? ink.opacity(0.55) : Color.white.opacity(0.12), in: .rect(cornerRadius: 12))
            .contentShape(.hoverEffect, .rect(cornerRadius: 12))
            .hoverEffect()
            .gesture(DragGesture(minimumDistance: 0)
                .onChanged { _ in down = true; GameModel.shared.held.insert(key) }
                .onEnded { _ in down = false; GameModel.shared.held.remove(key) })
            .onDisappear { GameModel.shared.held.remove(key) }
            .accessibilityLabel(title)
    }
}

struct Gauge2: View {
    let label: String
    let value: Double
    let text: String
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack { Text(label).foregroundStyle(.secondary); Spacer(); Text(text).monospacedDigit() }
                .font(.system(size: 14))
            ProgressView(value: min(1, max(0, value))).tint(value < 0.25 ? .red : ink)
        }
    }
}

// MARK: - mission / HUD

struct MissionPanel: View {
    var model = GameModel.shared
    var body: some View {
        var s = model.ui
        let index = Int(ibe_current_objective(&s))
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(model.activity == .training ? "DOCKING ACADEMY" : model.activity == .free ? "FREE EXPLORATION" : "MISSION 01")
                    .font(.system(size: 13, weight: .bold)).foregroundStyle(warm)
                Spacer()
                Text(String(format: "T+ %02d:%02d", Int(s.time) / 60, Int(s.time) % 60)).monospacedDigit()
            }
            if model.autoplay { Text("AUTOPLAY - scripted pilot, no rewards").font(.system(size: 12)).foregroundStyle(.orange) }
            if model.activity == .mission {
                ForEach(max(0, min(index - 1, 6))..<min(10, max(4, index + 3)), id: \.self) { i in
                    let done = s.objectives & (1 << i) != 0
                    Label(String(cString: ibe_objective_title(Int32(i))),
                          systemImage: done ? "checkmark.circle.fill" : i == index ? "arrow.right.circle.fill" : "circle")
                        .foregroundStyle(done ? Color.green : i == index ? Color.white : .secondary)
                        .font(.system(size: 15, weight: i == index ? .semibold : .regular))
                }
            }
            Divider()
            Text(model.message).font(.system(size: model.profile.largeText ? 19 : 15))
                .fixedSize(horizontal: false, vertical: true)
        }
        .glass(330)
    }
}

struct SystemsPanel: View {
    var model = GameModel.shared
    var body: some View {
        let s = model.ui
        VStack(spacing: 9) {
            Text("SHIP / SUIT").font(.system(size: 13, weight: .bold)).foregroundStyle(warm)
            Gauge2(label: "Propellant", value: s.fuel / s.params.fuelStart, text: String(format: "%.0f kg", s.fuel))
            Gauge2(label: "Battery", value: s.battery, text: "\(Int(s.battery * 100))%")
            Gauge2(label: "Hull", value: s.hull, text: "\(Int(s.hull * 100))%")
            Gauge2(label: "Ship O2", value: s.oxygen / s.params.oxygenStartSec, text: "\(Int(s.oxygen / 60)) min")
            if s.location != 0 {
                Gauge2(label: "Suit O2", value: s.suitOxygen / 900, text: "\(Int(s.suitOxygen / 60)) min")
                Gauge2(label: "Suit battery", value: s.suitBattery, text: "\(Int(s.suitBattery * 100))%")
            }
            HStack {
                Text(["Arcade", "Assisted", "Simulation"][Int(s.mode)])
                Spacer()
                Label(s.nav != 0 ? "COMMS LINK" : "NAV OFF", systemImage: "antenna.radiowaves.left.and.right")
            }
            .font(.system(size: 13)).foregroundStyle(ink)
        }
        .glass(270)
    }
}

/// Docking camera, attitude reference and approach radar, drawn from the simulation state.
struct DockingPanel: View {
    var model = GameModel.shared
    var body: some View {
        var s = model.ui
        let d = ibe_docking(&s)
        let forward = ibe_rotate(s.att, IbeVec3(x: 0, y: 0, z: -1))
        let up = ibe_rotate(s.att, IbeVec3(x: 0, y: 1, z: 0))
        let right = ibe_rotate(s.att, IbeVec3(x: 1, y: 0, z: 0))
        let pitch = asin(max(-1, min(1, forward.y)))
        let roll = atan2(right.y, up.y)
        VStack(spacing: 8) {
            Text("DOCKING DISPLAY").font(.system(size: 13, weight: .bold)).foregroundStyle(warm)
            if s.nav == 0 {
                Text("Navigation offline").foregroundStyle(.secondary).frame(height: 150)
            } else {
                HStack(spacing: 10) {
                    Canvas { ctx, size in
                        let c = CGPoint(x: size.width / 2, y: size.height / 2)
                        // artificial horizon (blue towards Earth)
                        var earth = ctx
                        earth.translateBy(x: c.x, y: c.y)
                        earth.rotate(by: .radians(roll))
                        earth.fill(Path(CGRect(x: -200, y: pitch * 120, width: 400, height: 200)), with: .color(.blue.opacity(0.28)))
                        for r in [20.0, 45, 70] {
                            ctx.stroke(Path(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r)),
                                       with: .color(.white.opacity(0.35)), lineWidth: 1)
                        }
                        // ship port offset from the docking axis, 2 m full scale
                        let scale = 70.0 / 2
                        let p = CGPoint(x: c.x + max(-2, min(2, d.offsetX)) * scale, y: c.y - max(-2, min(2, d.offsetY)) * scale)
                        var cross = Path()
                        cross.move(to: CGPoint(x: p.x - 9, y: p.y)); cross.addLine(to: CGPoint(x: p.x + 9, y: p.y))
                        cross.move(to: CGPoint(x: p.x, y: p.y - 9)); cross.addLine(to: CGPoint(x: p.x, y: p.y + 9))
                        ctx.stroke(cross, with: .color(d.withinLimits != 0 ? .green : .orange), lineWidth: 2.5)
                    }
                    .frame(width: 150, height: 150).background(.black.opacity(0.5), in: .rect(cornerRadius: 10)).clipped()
                    Canvas { ctx, size in   // top-down radar: station at top, 160 m range
                        let scale = (size.height - 24) / 170
                        func point(_ x: Double, _ z: Double) -> CGPoint { CGPoint(x: size.width / 2 + x * scale, y: 14 + z * scale) }
                        ctx.fill(Path(CGRect(x: size.width / 2 - 16, y: 7, width: 32, height: 7)), with: .color(.white))
                        for i in 0..<ibe_debris_count() {
                            var c = IbeVec3(); var r = 0.0
                            ibe_debris(i, &c, &r)
                            let p = point(c.x, c.z)
                            ctx.fill(Path(ellipseIn: CGRect(x: p.x - 3, y: p.y - 3, width: 6, height: 6)), with: .color(.orange))
                        }
                        let p = point(s.pos.x, s.pos.z)
                        ctx.fill(Path(ellipseIn: CGRect(x: p.x - 4, y: p.y - 4, width: 8, height: 8)), with: .color(.cyan))
                    }
                    .frame(width: 100, height: 150).background(.black.opacity(0.5), in: .rect(cornerRadius: 10))
                }
                Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 3) {
                    row("Range", String(format: "%.2f m", d.range), true, "Offset", String(format: "%.2f m", hypot(d.offsetX, d.offsetY)), hypot(d.offsetX, d.offsetY) <= s.params.dockMaxOffset)
                    row("Closing", String(format: "%+.2f m/s", d.axialSpeed), d.axialSpeed <= s.params.dockMaxAxialSpeed, "Angle", String(format: "%.1f°", d.angleDeg), d.angleDeg <= s.params.dockMaxAngleDeg)
                    row("Drift", String(format: "%.2f m/s", d.lateralSpeed), d.lateralSpeed <= s.params.dockMaxLateralSpeed, "Rate", String(format: "%.1f°/s", d.rateDeg), d.rateDeg <= s.params.dockMaxRateDeg)
                }
                .font(.system(size: 14).monospacedDigit())
                Text(s.docked != 0 ? "DOCKED - HARD CAPTURE" : d.withinLimits != 0 ? "WITHIN CAPTURE LIMITS" : "OUTSIDE CAPTURE LIMITS")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(s.docked != 0 || d.withinLimits != 0 ? .green : .orange)
                if s.aiPilot != 0 {
                    Text("AutoDock command  " + model.aiCommand.map { String(format: "%+.1f", $0) }.joined(separator: " ")
                         + String(format: "\nCore ML %.2f ms. Cyan dots: policy rolled forward.", model.aiLatencyMs))
                        .font(.system(size: 12).monospaced()).foregroundStyle(.purple)
                        .multilineTextAlignment(.center)
                }
            }
        }
        .glass(300)
    }

    private func row(_ a: String, _ av: String, _ aok: Bool, _ b: String, _ bv: String, _ bok: Bool) -> some View {
        GridRow {
            Text(a).foregroundStyle(.secondary); Text(av).foregroundStyle(aok ? .white : .orange)
            Text(b).foregroundStyle(.secondary); Text(bv).foregroundStyle(bok ? .white : .orange)
        }
    }
}

struct ControlPanel: View {
    @Bindable var model = GameModel.shared
    var body: some View {
        let s = model.ui
        VStack(spacing: 8) {
            if s.location == 0 { cockpit(s) }
            else { crew(s) }
        }
        .glass(660)
    }

    @ViewBuilder private func cockpit(_ s: IbeSim) -> some View {
        HStack(spacing: 22) {
            VStack(spacing: 6) {
                Text("TRANSLATE").font(.system(size: 12)).foregroundStyle(.secondary)
                HStack(spacing: 6) { HoldButton(title: "Up", key: "up"); HoldButton(title: "Forward", key: "forward"); HoldButton(title: "Down", key: "down") }
                HStack(spacing: 6) { HoldButton(title: "Left", key: "left"); HoldButton(title: "Back", key: "back"); HoldButton(title: "Right", key: "right") }
            }
            VStack(spacing: 6) {
                Text("ROTATE").font(.system(size: 12)).foregroundStyle(.secondary)
                HStack(spacing: 6) { HoldButton(title: "Roll L", key: "rollLeft"); HoldButton(title: "Nose up", key: "pitchUp"); HoldButton(title: "Roll R", key: "rollRight") }
                HStack(spacing: 6) { HoldButton(title: "Yaw L", key: "yawLeft"); HoldButton(title: "Nose dn", key: "pitchDown"); HoldButton(title: "Yaw R", key: "yawRight") }
            }
        }
        HStack {
            Text("Main engine").font(.system(size: 14))
            Slider(value: $model.throttle, in: 0...1).disabled(s.engineArmed == 0)
            Text(s.engineArmed == 0 ? "SAFE" : "\(Int(model.throttle * 100))%").monospacedDigit().frame(width: 52)
            if s.docked != 0 { Button("Undock") { model.command(IBE_CMD_UNDOCK) } }
        }
        Text("Keys: WASD / R F move · arrows, Q E rotate · 1-5 switches · P pause. The cockpit switches below the window also work.")
            .font(.system(size: 12)).foregroundStyle(.secondary)
    }

    @ViewBuilder private func crew(_ s: IbeSim) -> some View {
        HStack(spacing: 6) {
            HoldButton(title: "Forward", key: "forward"); HoldButton(title: "Back", key: "back")
            HoldButton(title: "Left", key: "left"); HoldButton(title: "Right", key: "right")
            HoldButton(title: "Up", key: "up"); HoldButton(title: "Down", key: "down")
        }
        HStack(spacing: 6) {
            if model.profile.snapTurn {
                Button("Turn left 15°") { model.snapTurn(1) }
                Button("Turn right 15°") { model.snapTurn(-1) }
            } else {
                HoldButton(title: "Turn L", key: "yawLeft"); HoldButton(title: "Turn R", key: "yawRight")
            }
            HoldButton(title: "Hold: use", key: "interact", width: 150)
        }
        HStack {
            if s.location == 1 {
                Button("Go: data core") { model.teleport("data") }
                Button("Go: airlock") { model.teleport("airlock") }
                Button("Go: hatch") { model.teleport("hatch") }
                Button("Exit airlock") { model.command(IBE_CMD_EXIT_AIRLOCK) }.tint(.orange)
                Button("Board ship") { model.command(IBE_CMD_BOARD_SHIP) }.tint(.green)
            } else {
                Button("Enter airlock") { model.command(IBE_CMD_ENTER_AIRLOCK) }.tint(.green)
                Button("Emergency return") { model.command(IBE_CMD_EMERGENCY_RETURN) }.tint(.red)
                Button(s.stabilise != 0 ? "Stabiliser on" : "Stabiliser off") { model.command(IBE_CMD_TOGGLE_STABILISE) }
            }
        }
        if s.taskActive != 0 { ProgressView(value: s.taskProgress).tint(.green) }
        Text(hint(s)).font(.system(size: 14)).foregroundStyle(ink)
    }

    private func hint(_ s: IbeSim) -> String {
        func distance(_ p: IbeVec3) -> Double { hypot(hypot(p.x - s.crewPos.x, p.y - s.crewPos.y), p.z - s.crewPos.z) }
        if s.location == 1 {
            if s.tasks & UInt32(IBE_TASK_DATA) == 0 {
                return String(format: "Data core %.1f m. Within 2 m, hold Use.", distance(ibe_task_position(UInt32(IBE_TASK_DATA))))
            }
            return "Dr. Okafor: \"That recording is not noise. Fix our antenna and we may hear the rest.\""
        }
        let tasks: [(Int, String)] = [(Int(IBE_TASK_PART), "spare antenna module"), (Int(IBE_TASK_COLLAR), "docking collar"),
                                      (Int(IBE_TASK_ANTENNA), "antenna socket"), (Int(IBE_TASK_ARRAY), "solar array connector")]
        for (bit, name) in tasks where s.tasks & UInt32(bit) == 0 {
            let p = ibe_task_position(UInt32(bit))
            let dx = p.x - s.crewPos.x, dz = p.z - s.crewPos.z
            let right = dx * cos(s.crewYaw) - dz * sin(s.crewYaw)
            let ahead = -dx * sin(s.crewYaw) - dz * cos(s.crewYaw)
            return String(format: "Next: %@ - %.1f m ahead, %.1f m %@, %.1f m %@", name, ahead,
                          abs(right), right >= 0 ? "right" : "left", abs(p.y - s.crewPos.y), p.y >= s.crewPos.y ? "up" : "down")
        }
        return String(format: "All external tasks done. Airlock %.1f m.", distance(ibe_airlock_outside()))
    }
}

struct NovaPanel: View {
    var model = GameModel.shared
    @State private var question = ""
    private let presets = ["Where are we?", "What is our next objective?", "How do I dock?", "Fuel status", "Explain what I see outside", "Activate the autopilot"]
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("NOVA  (scripted, answers from live ship state)").font(.system(size: 13, weight: .bold)).foregroundStyle(warm)
            Text(model.novaReply).font(.system(size: model.profile.largeText ? 18 : 15))
                .fixedSize(horizontal: false, vertical: true).frame(minHeight: 60, alignment: .top)
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 6) {
                ForEach(presets, id: \.self) { p in
                    Button(p) { model.ask(p) }.font(.system(size: 12))
                }
            }
            TextField("Ask NOVA…", text: $question).textFieldStyle(.roundedBorder)
                .onSubmit { model.ask(question); question = "" }
        }
        .glass(330)
    }
}

// MARK: - menus

struct TitlePanel: View {
    var model = GameModel.shared
    var onExit: () -> Void
    var body: some View {
        VStack(spacing: 10) {
            Text("INTERSTELLAR").font(.system(size: 46, weight: .heavy)).tracking(8)
            Text("BEYOND EARTH").font(.system(size: 18, weight: .semibold)).tracking(10).foregroundStyle(ink)
            if let i = model.introLine {
                Text(model.introText[i]).font(.system(size: 20)).multilineTextAlignment(.center).frame(height: 120)
                HStack {
                    Button("Continue") { model.advanceIntro() }
                    Button("Skip") { model.skipIntro() }
                }
            } else {
                Text("A new frontier awaits.").foregroundStyle(.secondary)
                Button("New Game - Mission 01") { model.start(.mission) }.tint(.blue)
                Button("Continue Mission") { model.continueMission() }.disabled(!model.hasSave)
                HStack {
                    Button("Free Exploration") { model.start(.free) }
                    Button("Training Academy") { model.start(.training) }
                }
                HStack {
                    Button("Solar System") { model.screen = .solar }
                    Button("Spacecraft Hangar") { model.screen = .hangar }
                    Button("AI Laboratory") { model.screen = .lab }
                }
                HStack {
                    Button("Replay intro") { model.playIntro() }
                    Button("Exit immersive") { onExit() }.tint(.red)
                }
                Text("\(model.profile.sciencePoints) science points · \(model.profile.completed) missions · best \(model.profile.bestScore)")
                    .font(.system(size: 13)).foregroundStyle(.secondary)
            }
        }
        .glass(520)
    }
}

struct PausePanel: View {
    @Bindable var model = GameModel.shared
    var recentre: () -> Void
    var onExit: () -> Void
    var body: some View {
        VStack(spacing: 8) {
            Text("PAUSED - COMFORT AND SETTINGS").font(.system(size: 16, weight: .bold))
            Button("Resume") { model.paused = false }.tint(.blue)
            HStack {
                Button("Recentre") { recentre() }
                Button("Seat lower") { model.profile.eyeHeight -= 0.08 }
                Button("Seat higher") { model.profile.eyeHeight += 0.08 }
            }
            Toggle("Snap turning (15°)", isOn: $model.profile.snapTurn)
            labelled("Turn speed", $model.profile.turnSpeed, 0.3...1.5)
            labelled("Move speed", $model.profile.moveSpeed, 0.3...1)
            Toggle("Larger text", isOn: $model.profile.largeText)
            Toggle("Spoken radio and NOVA", isOn: $model.profile.speech)
            Toggle("Cinematic audio (not vacuum-accurate)", isOn: $model.profile.cinematicAudio)
            Toggle("Exploration difficulty (next start)", isOn: $model.profile.exploration)
            HStack {
                Button("Flight mode") { model.command(IBE_CMD_CYCLE_MODE) }
                Button("Save") { model.saveCheckpoint(manual: true) }
                Button("Restart") { model.start(model.activity) }
            }
            HStack {
                Button("Main menu") { model.saveCheckpoint(); model.screen = .title; model.paused = false }
                Button("Exit immersive") { model.saveCheckpoint(); onExit() }.tint(.red)
            }
        }
        .glass(440)
        .onDisappear { model.saveProfile() }
    }
    private func labelled(_ name: String, _ value: Binding<Double>, _ range: ClosedRange<Double>) -> some View {
        HStack { Text(name).frame(width: 110, alignment: .leading); Slider(value: value, in: range) }
    }
}

struct ResultPanel: View {
    var model = GameModel.shared
    var body: some View {
        var s = model.ui
        let success = s.status == 1
        VStack(spacing: 10) {
            Text(success ? "MISSION COMPLETE" : "MISSION FAILED")
                .font(.system(size: 30, weight: .heavy)).foregroundStyle(success ? .green : .red)
            if success {
                Text("Score \(s.score)").font(.system(size: 24).monospacedDigit())
                Text(String(format: "Time %02d:%02d · propellant left %.0f kg · hull %d%%", Int(s.time) / 60, Int(s.time) % 60, s.fuel, Int(s.hull * 100)))
                Text(model.autoplay ? "Autoplay run: no science points awarded." : "+\(model.rewardGranted) science points")
                    .foregroundStyle(warm)
            } else {
                Text(String(cString: ibe_failure_text(s.failure)))
                Text("Objectives completed: \(ibe_current_objective(&s)) of 10")
            }
            HStack {
                Button("Restart") { model.start(model.activity) }.tint(.blue)
                Button("Main menu") { model.screen = .title }
            }
        }
        .glass(460)
    }
}

struct SideMenu: View {
    var model = GameModel.shared
    var zoom: (Float) -> Void
    var rotate: (Float) -> Void
    var body: some View {
        VStack(spacing: 10) {
            switch model.screen {
            case .solar: solar
            case .hangar: hangar
            default: LabContent()
            }
            Button("Back to menu") { model.screen = .title }
        }
        .glass(model.screen == .lab ? 640 : 400)
    }

    @ViewBuilder private var solar: some View {
        let p = model.planets.first { $0.id == model.destination } ?? model.planets[3]
        Text("SOLAR SYSTEM").font(.system(size: 20, weight: .bold))
        Text("Select a body. Distances and sizes are compressed; positions are approximate.")
            .font(.system(size: 12)).foregroundStyle(.secondary)
        Text(p.name).font(.system(size: 26, weight: .semibold)).foregroundStyle(ink)
        Text(p.fact).multilineTextAlignment(.center)
        Text(p.au > 0 ? String(format: "Radius %.0f km · %.2f AU · year %.0f days", p.radiusKm, p.au, p.periodDays)
                      : String(format: "Radius %.0f km", p.radiusKm))
            .font(.system(size: 14).monospacedDigit())
        HStack {
            Button("Rotate ◀") { rotate(-0.4) }; Button("Rotate ▶") { rotate(0.4) }
            Button("Zoom +") { zoom(1.25) }; Button("Zoom −") { zoom(0.8) }
        }
        if p.playable == true { Button("Fly Mission 01 here") { model.start(.mission) }.tint(.blue) }
        else { Text("No playable flight to \(p.name) in this build.").font(.system(size: 13)).foregroundStyle(.orange) }
    }

    @ViewBuilder private var hangar: some View {
        Text("ODYSSEY-X1 HANGAR").font(.system(size: 20, weight: .bold))
        Text("Original fictional spacecraft. 7.6 t dry, 1.6 kN thrusters, 12 kN main engine.")
            .font(.system(size: 13)).multilineTextAlignment(.center)
        HStack {
            Text("Paint")
            ForEach(Array(["White", "Blue", "Rust"].enumerated()), id: \.offset) { i, n in
                Button(n) { model.profile.paint = i; model.saveProfile() }.tint(model.profile.paint == i ? .blue : nil)
            }
        }
        HStack {
            Text("Cabin light")
            ForEach(Array(["Warm", "Cool", "Red"].enumerated()), id: \.offset) { i, n in
                Button(n) { model.profile.cabinLight = i; model.saveProfile() }.tint(model.profile.cabinLight == i ? .blue : nil)
            }
        }
        Button(model.profile.extendedTanks ? "Extended tanks fitted (+40 kg)" : "Extended tanks: 200 points") {
            model.buyExtendedTanks()
        }
        .disabled(model.profile.extendedTanks)
        Text("\(model.profile.sciencePoints) science points. \(model.message)").font(.system(size: 13)).foregroundStyle(.secondary)
    }
}

/// Saved experiment results from the training run, bundled with the app.
struct LabContent: View {
    private func json(_ name: String) -> Any? {
        Bundle.main.url(forResource: name, withExtension: "json")
            .flatMap { try? Data(contentsOf: $0) }
            .flatMap { try? JSONSerialization.jsonObject(with: $0) }
    }
    var body: some View {
        let evaluation = json("evaluation") as? [String: Any] ?? [:]
        let log = json("ppo_log") as? [[String: Any]] ?? []
        Text("AI LABORATORY - AutoDock").font(.system(size: 20, weight: .bold))
        Text("PPO and SAC policies (2 × 128 MLP) against the PD guidance autopilot, 500 held-out starts. Simulation only.")
            .font(.system(size: 13)).multilineTextAlignment(.center)
        Grid(horizontalSpacing: 20, verticalSpacing: 6) {
            GridRow { Text("Controller"); Text("Docked"); Text("Crash"); Text("Fuel kg"); Text("Time s") }
                .foregroundStyle(.secondary)
            ForEach(["pd_guidance", "ppo", "sac"], id: \.self) { key in
                if let r = evaluation[key] as? [String: Any] {
                    GridRow {
                        Text(key == "pd_guidance" ? "PD guidance" : key.uppercased())
                        Text(percent(r["success"])); Text(percent(r["crash_or_reject"]))
                        Text(number(r["fuel_kg"])); Text(number(r["seconds_to_dock"]))
                    }
                }
            }
        }
        .monospacedDigit()
        if !log.isEmpty {
            Text("PPO success at full difficulty during training").font(.system(size: 13)).foregroundStyle(.secondary)
            Canvas { ctx, size in
                var p = Path()
                for (i, row) in log.enumerated() {
                    let y = (row["success_full"] as? Double) ?? 0
                    let pt = CGPoint(x: size.width * Double(i) / Double(max(1, log.count - 1)), y: (size.height - 4) * (1 - y) + 2)
                    if i == 0 { p.move(to: pt) } else { p.addLine(to: pt) }
                }
                ctx.stroke(p, with: .color(.cyan), lineWidth: 2)
            }
            .frame(height: 100).background(.black.opacity(0.35), in: .rect(cornerRadius: 8))
        }
        Text("The other nine planned models are not built yet.").font(.system(size: 12)).foregroundStyle(.orange)
    }
    private func percent(_ v: Any?) -> String { (v as? Double).map { String(format: "%.1f%%", $0 * 100) } ?? "–" }
    private func number(_ v: Any?) -> String { (v as? Double).map { String(format: "%.1f", $0) } ?? "–" }
}
