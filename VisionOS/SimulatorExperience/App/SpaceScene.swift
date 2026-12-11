import ARKit
import RealityKit
import SwiftUI
import UIKit

/// Builds and animates the RealityKit scene from the simulation state.
@MainActor
final class SpaceScene {
    let root = Entity()
    private let anchor = Entity()      // placed at the player's eye
    private let sky = Entity()         // rotates with attitude only (stars, Earth, Sun)
    private let world = Entity()       // station frame: station, debris, ship exterior
    private let cockpit = Entity()
    private let interior = Entity()
    private let station = Entity()
    private let shipExterior = Entity()
    private let solar = Entity()
    private let hangar = Entity()
    private let solarSystem = Entity()
    private var lamps: [String: ModelEntity] = [:]
    private var markers: [UInt32: Entity] = [:]
    private var antennaModule: Entity?
    private var stick: Entity?
    private var throttle: Entity?
    private var puffs: [Entity] = []
    private var beacons: [(entity: Entity, period: Double, phase: Double)] = []
    private var airlockMarker = Entity()
    private var path: [ModelEntity] = []
    private var crew = Entity()
    private var cabinLights: [Entity] = []
    private var paintedWith = -1
    private var lit = -1
    private var pathClock = 0.0
    private var clock = 0.0

    private let session = ARKitSession()
    private let tracking = WorldTrackingProvider()
    private var eye = SIMD3<Float>(0, 1.35, 0)
    private var needsRecentre = true
    private let model = GameModel.shared
    /// Ship-body position of the pilot's eye.
    private let eyeBody = SIMD3<Float>(0, 0.5, -2.2)
    /// Visual only: raises the horizon about 12 degrees so Earth is seen through the window
    /// (true geometry at 420 km puts it 19.6 degrees below level flight).
    private let skyTilt = simd_quatf(angle: 0.21, axis: [1, 0, 0])

    func recentre() { needsRecentre = true }

    // MARK: - materials

    private func pbr(_ color: UIColor, metal: Float = 0.3, rough: Float = 0.5) -> PhysicallyBasedMaterial {
        var m = PhysicallyBasedMaterial()
        m.baseColor = .init(tint: color)
        m.metallic = .init(floatLiteral: metal)
        m.roughness = .init(floatLiteral: rough)
        return m
    }
    private func glow(_ color: UIColor) -> UnlitMaterial { UnlitMaterial(color: color) }

    private func box(_ size: SIMD3<Float>, _ material: any RealityKit.Material, at p: SIMD3<Float>, in parent: Entity,
                     radius: Float = 0.008) -> ModelEntity {
        let e = ModelEntity(mesh: .generateBox(size: size, cornerRadius: min(radius, size.min() * 0.45)), materials: [material])
        e.position = p
        parent.addChild(e)
        return e
    }
    private func text(_ string: String, size: CGFloat, color: UIColor, at p: SIMD3<Float>, in parent: Entity) {
        let mesh = MeshResource.generateText(string, extrusionDepth: 0.001, font: .systemFont(ofSize: size, weight: .semibold))
        let e = ModelEntity(mesh: mesh, materials: [glow(color)])
        e.position = p - SIMD3(mesh.bounds.center.x, mesh.bounds.center.y, 0)
        parent.addChild(e)
    }

    // MARK: - build

    func build() async {
        root.addChild(anchor)
        anchor.position = eye
        for e in [sky, world, cockpit, interior, hangar, solarSystem] { anchor.addChild(e) }
        await buildSky()
        await buildWorld()
        await buildCockpit()
        await buildInterior()
        await buildHangar()
        await buildSolarSystem()
        await buildLighting()
        Task {
            try? await session.run([tracking])
        }
    }

    private func texture(_ name: String, _ ext: String) async -> TextureResource? {
        guard let url = Bundle.main.url(forResource: name, withExtension: ext) else { return nil }
        return try? await TextureResource(contentsOf: url)
    }

    private func load(_ name: String) async -> Entity {
        if let url = Bundle.main.url(forResource: name, withExtension: "usdz"),
           let e = try? await Entity(contentsOf: url) { return e }
        // missing asset: show a clearly wrong placeholder instead of failing
        print("IBE missing asset \(name)")
        return ModelEntity(mesh: .generateBox(size: 2), materials: [UnlitMaterial(color: .magenta)])
    }

    private func repaint(_ e: Entity, _ material: any RealityKit.Material) {
        if var m = e.components[ModelComponent.self] {
            m.materials = m.materials.map { _ in material }
            e.components.set(m)
        }
        for c in e.children { repaint(c, material) }
    }

    /// Earth and sky are pre-rendered (Scripts/make_textures.py) and shown unlit.
    private func buildSky() async {
        for (model, image) in [("SkyDome", "sky_view"), ("EarthCap", "earth_view")] {
            let e = await load(model)
            var m = UnlitMaterial(applyPostProcessToneMap: false)
            if let t = await texture(image, "jpg") { m.color = .init(tint: .white, texture: .init(t)) }
            repaint(e, m)
            sky.addChild(e)
        }
        let sun = DirectionalLight()
        sun.light.intensity = 6500
        sun.light.color = UIColor(red: 1, green: 0.95, blue: 0.88, alpha: 1)
        sun.look(at: .zero, from: simd_normalize([0.55, 0.5, 0.35]) * 100, relativeTo: nil)
        sky.addChild(sun)
    }

    private func image(_ name: String, _ ext: String) -> CGImage? {
        Bundle.main.url(forResource: name, withExtension: ext).flatMap { UIImage(contentsOfFile: $0.path)?.cgImage }
    }

    /// Reflections: the real sky and Earth outside, a soft white room inside the station.
    private func buildLighting() async {
        if let img = image("environment", "png"), let env = try? await EnvironmentResource(equirectangular: img) {
            let ibl = Entity()
            ibl.components.set(ImageBasedLightComponent(source: .single(env), intensityExponent: 0.5))
            sky.addChild(ibl)
            for e in [world, cockpit, hangar, solarSystem] {
                e.components.set(ImageBasedLightReceiverComponent(imageBasedLight: ibl))
            }
        }
        let w = 128, h = 64
        let space = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: space,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return }
        let colors = [CGColor(red: 0.16, green: 0.15, blue: 0.15, alpha: 1), CGColor(red: 0.45, green: 0.45, blue: 0.47, alpha: 1),
                      CGColor(red: 0.85, green: 0.83, blue: 0.78, alpha: 1)] as CFArray
        if let g = CGGradient(colorsSpace: space, colors: colors, locations: [0, 0.55, 1]) {
            ctx.drawLinearGradient(g, start: .zero, end: CGPoint(x: 0, y: h), options: [])
        }
        guard let room = ctx.makeImage(), let env = try? await EnvironmentResource(equirectangular: room) else { return }
        let ibl = Entity()
        ibl.components.set(ImageBasedLightComponent(source: .single(env), intensityExponent: 0.2))
        root.addChild(ibl)
        interior.components.set(ImageBasedLightReceiverComponent(imageBasedLight: ibl))
    }

    /// Crumpled sheet-metal chunk with flat-shaded facets (same bounding radius as the collider).
    private func wreck(radius: Float, seed: Int) -> MeshResource? {
        var rng = UInt64(seed &* 7919 &+ 31)
        func random() -> Float {
            rng = rng &* 6364136223846793005 &+ 1442695040888963407
            return Float(rng >> 40) / Float(1 << 24)
        }
        var tips: [SIMD3<Float>] = []
        for axis: SIMD3<Float> in [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]] {
            tips.append(axis * radius * (0.45 + 0.55 * random()))
        }
        var positions: [SIMD3<Float>] = [], normals: [SIMD3<Float>] = []
        for x in [0, 1] { for y in [2, 3] { for z in [4, 5] {
            let corner = simd_normalize(tips[x] + tips[y] + tips[z]) * radius * (0.35 + 0.55 * random())
            for (a, b) in [(tips[x], tips[y]), (tips[y], tips[z]), (tips[z], tips[x])] {
                var tri = [a, b, corner]
                var n = simd_normalize(simd_cross(b - a, corner - a))
                if simd_dot(n, a + b + corner) < 0 { tri = [b, a, corner]; n = -n }
                positions += tri
                normals += [n, n, n]
            }
        } } }
        var d = MeshDescriptor()
        d.positions = MeshBuffers.Positions(positions)
        d.normals = MeshBuffers.Normals(normals)
        d.primitives = .triangles(positions.indices.map { UInt32($0) })
        return try? MeshResource.generate(from: [d])
    }

    private func beacon(_ color: UIColor, at p: SIMD3<Float>, size: Float, period: Double, phase: Double, in parent: Entity) {
        let e = ModelEntity(mesh: .generateSphere(radius: size), materials: [glow(color)])
        e.position = p
        parent.addChild(e)
        beacons.append((e, period, phase))
    }

    private func buildWorld() async {
        station.addChild(await load("MeridianStation"))
        world.addChild(station)
        shipExterior.addChild(await load("OdysseyX1"))
        world.addChild(shipExterior)

        for i in 0..<ibe_debris_count() {
            var c = IbeVec3(); var r = 0.0
            ibe_debris(i, &c, &r)
            let d = Entity()
            d.position = c.f
            let s = Float(r)
            if let mesh = wreck(radius: s, seed: Int(i) + 1) {
                d.addChild(ModelEntity(mesh: mesh, materials: [pbr(UIColor(white: 0.5, alpha: 1), metal: 0.85, rough: 0.45)]))
            }
            let foil = box([s * 1.5, s * 0.03, s * 0.9], pbr(UIColor(red: 0.8, green: 0.58, blue: 0.2, alpha: 1), metal: 1, rough: 0.3),
                           at: [s * 0.2, s * 0.25, 0], in: d, radius: 0.01)
            foil.orientation = simd_quatf(angle: Float(i) * 1.3, axis: simd_normalize([1, 0.3, 0.6]))
            d.name = "debris"
            world.addChild(d)
        }

        // blinking navigation lights
        for (side, color) in [(Float(-1), UIColor.red), (1, .green)] {
            beacon(color, at: [side * 22.1, 0, -14], size: 0.22, period: 1.6, phase: 0, in: station)
            beacon(.white, at: [side * 16, 10.1, -14], size: 0.16, period: 2.2, phase: 0.5, in: station)
            beacon(.white, at: [side * 16, -10.1, -14], size: 0.16, period: 2.2, phase: 0.5, in: station)
        }
        beacon(.white, at: [0, 5.35, -12.35], size: 0.14, period: 1.1, phase: 0, in: station)
        beacon(.red, at: [-1.8, 0, -1.95], size: 0.07, period: 1.4, phase: 0, in: shipExterior)
        beacon(.green, at: [1.8, 0.5, -1.95], size: 0.07, period: 1.4, phase: 0.5, in: shipExterior)

        let part = await load("AntennaModule")
        part.position = ibe_task_position(UInt32(IBE_TASK_PART)).f
        antennaModule = part
        world.addChild(part)
        for task in [IBE_TASK_COLLAR, IBE_TASK_ANTENNA, IBE_TASK_ARRAY, IBE_TASK_PART] {
            let m = marker(UIColor.orange)
            m.position = ibe_task_position(UInt32(task)).f
            markers[UInt32(task)] = m
            world.addChild(m)
        }
        airlockMarker = marker(.green)
        airlockMarker.position = ibe_airlock_outside().f
        world.addChild(airlockMarker)

        for _ in 0..<30 {
            let dot = ModelEntity(mesh: .generateSphere(radius: 0.12), materials: [glow(.cyan)])
            dot.isEnabled = false
            path.append(dot)
            world.addChild(dot)
        }
    }

    /// Wireframe-like ring that marks an interaction point.
    private func marker(_ color: UIColor) -> Entity {
        let e = Entity()
        let m = glow(color)
        for i in 0..<12 {
            let a = Float(i) / 12 * 2 * .pi
            _ = box([0.12, 0.035, 0.035], m, at: [cos(a) * 0.55, sin(a) * 0.55, 0], in: e)
                .orientation = simd_quatf(angle: a + .pi / 2, axis: [0, 0, 1])
        }
        return e
    }

    private func button(_ name: String, _ label: String, at p: SIMD3<Float>) {
        let holder = Entity()
        holder.position = p
        holder.orientation = simd_quatf(angle: -0.75, axis: [1, 0, 0])
        cockpit.addChild(holder)
        _ = box([0.095, 0.062, 0.02], pbr(UIColor(white: 0.16, alpha: 1), metal: 0.8, rough: 0.35), at: .zero, in: holder)
        let lamp = box([0.07, 0.014, 0.006], glow(.darkGray), at: [0, 0.014, 0.012], in: holder)
        lamps[name] = lamp
        text(label, size: 0.012, color: .white, at: [0, -0.012, 0.0115], in: holder)
        holder.name = name
        holder.components.set(CollisionComponent(shapes: [.generateBox(size: [0.1, 0.07, 0.05])]))
        holder.components.set(InputTargetComponent())
        holder.components.set(HoverEffectComponent())
    }

    private func buildCockpit() async {
        let shell = await load("Cockpit")
        cockpit.addChild(shell)
        stick = shell.findEntity(named: "Stick_rubber")?.parent
        throttle = shell.findEntity(named: "Throttle_orange")?.parent
        // thruster puffs seen past the window corners
        for s: Float in [-1, 1] {
            var p = ParticleEmitterComponent()
            p.emitterShape = .point
            p.birthLocation = .surface
            p.emissionDirection = [s * 0.8, 0.25, -0.5]
            p.speed = 1.6
            p.speedVariation = 0.5
            p.mainEmitter.birthRate = 500
            p.mainEmitter.lifeSpan = 0.35
            p.mainEmitter.size = 0.035
            p.mainEmitter.sizeMultiplierAtEndOfLifespan = 5
            p.mainEmitter.spreadingAngle = 0.25
            p.mainEmitter.color = .constant(.single(UIColor(white: 0.9, alpha: 0.22)))
            p.mainEmitter.opacityCurve = .linearFadeOut
            p.isEmitting = false
            let e = Entity()
            e.position = [s * 1.35, -0.4, -2.1]
            e.components.set(p)
            cockpit.addChild(e)
            puffs.append(e)
        }

        let row = ["power", "nav", "target", "engine", "autopilot", "autodock", "mode", "stabilise", "hatch"]
        let labels = ["POWER", "NAV", "TARGET", "ENGINE", "AUTOPILOT", "AUTODOCK", "MODE", "STAB", "HATCH"]
        for (i, name) in row.enumerated() {
            let x = (Float(i) - 4) * 0.108
            button(name, labels[i], at: [x * 0.92, -0.36, -0.84])
        }
        let light = Entity()
        light.position = [0, 0.55, -0.35]
        cockpit.addChild(light)
        cabinLights.append(light)
    }

    private func buildInterior() async {
        // interior is drawn in the station frame, offset like `world`
        interior.addChild(await load("StationInterior"))
        // crew member: Dr. Imani Okafor (fictional)
        crew.addChild(await load("Crew"))
        text("Dr. Okafor", size: 0.075, color: .white, at: [0, 0.78, 0], in: crew)
        crew.position = [-1.15, -0.1, -11]
        crew.orientation = simd_quatf(angle: 0.7, axis: [0, 1, 0])
        interior.addChild(crew)
        for z: Float in [-2, -7, -12] {
            let l = Entity()
            l.position = [0, 1.2, z]
            l.components.set(PointLightComponent(color: UIColor(red: 1, green: 0.95, blue: 0.88, alpha: 1),
                                                 intensity: 4500, attenuationRadius: 8))
            interior.addChild(l)
        }
    }

    private func buildHangar() async {
        let ship = await load("OdysseyX1")
        ship.name = "hangarShip"
        ship.scale = .init(repeating: 0.14)
        hangar.addChild(ship)
        for (radius, y, material) in [(Float(0.75), Float(-0.42), pbr(UIColor(white: 0.1, alpha: 1), metal: 0.8, rough: 0.3) as any RealityKit.Material),
                                      (0.62, -0.404, glow(UIColor(red: 0.12, green: 0.55, blue: 0.9, alpha: 1))),
                                      (0.6, -0.402, pbr(UIColor(white: 0.14, alpha: 1), metal: 0.7, rough: 0.25))] {
            let disc = ModelEntity(mesh: .generateCylinder(height: 0.03, radius: radius), materials: [material])
            disc.position = [0, y, 0]
            hangar.addChild(disc)
        }
        hangar.position = [0, -0.15, -1.6]
    }

    private func buildSolarSystem() async {
        solarSystem.position = [0, -0.4, -1.5]
        let days = Date().timeIntervalSince(Date(timeIntervalSince1970: 946_728_000)) / 86400   // since J2000
        for p in model.planets {
            let orbit = p.au > 0 ? Float(0.13 + 0.155 * p.au.squareRoot()) : 0
            let radius = p.id == "sun" ? Float(0.085) : Float(0.011 + 0.0042 * log(p.radiusKm / 2000))
            let color = UIColor(red: p.color[0], green: p.color[1], blue: p.color[2], alpha: 1)
            let file = p.id == "earth" ? "earth_bmng_2004_01" : "map_\(p.id)"
            let map = await texture(file, "jpg")
            let material: any RealityKit.Material
            if p.id == "sun" {
                var m = UnlitMaterial(color: color)
                if let map { m.color = .init(tint: .white, texture: .init(map)) }
                material = m
            } else {
                var m = pbr(color, metal: 0, rough: 0.75)
                if let map {
                    m.baseColor = .init(tint: .white, texture: .init(map))
                    m.emissiveColor = .init(texture: .init(map))   // readable on the night side
                    m.emissiveIntensity = 0.25
                }
                material = m
            }
            let body = ModelEntity(mesh: .generateSphere(radius: radius), materials: [material])
            if p.id == "sun" {
                for (scale, opacity) in [(Float(1.12), Float(0.28)), (1.3, 0.12), (1.6, 0.05)] {
                    var m = UnlitMaterial(color: UIColor(red: 1, green: 0.6, blue: 0.15, alpha: 1))
                    m.blending = .transparent(opacity: .init(floatLiteral: opacity))
                    body.addChild(ModelEntity(mesh: .generateSphere(radius: radius * scale), materials: [m]))
                }
            }
            let angle = p.periodDays > 0 ? Float((p.meanLongitudeDeg + 360 * days / p.periodDays) * .pi / 180) : 0
            body.position = [orbit * cos(angle), 0, -orbit * sin(angle)]
            body.name = "planet:\(p.id)"
            body.components.set(CollisionComponent(shapes: [.generateSphere(radius: max(radius, 0.03))]))
            body.components.set(InputTargetComponent())
            body.components.set(HoverEffectComponent())
            solarSystem.addChild(body)
            if p.rings == true {
                for (inner, outer, white) in [(Float(1.35), Float(1.62), 0.42), (1.66, 2.0, 0.78), (2.06, 2.28, 0.58)] {
                    if let mesh = annulus(radius * inner, radius * outer) {
                        var m = UnlitMaterial(color: UIColor(red: white, green: white * 0.92, blue: white * 0.74, alpha: 1))
                        m.faceCulling = .none
                        body.addChild(ModelEntity(mesh: mesh, materials: [m]))
                    }
                }
                body.orientation = simd_quatf(angle: 0.35, axis: [1, 0, 0.3] / simd_length(SIMD3<Float>(1, 0, 0.3)))
            }
            if orbit > 0 {
                for i in 0..<96 {
                    let a = Float(i) / 96 * 2 * .pi
                    let d = box([0.004, 0.001, 0.001], glow(UIColor(white: 0.35, alpha: 1)),
                                at: [orbit * cos(a), 0, orbit * sin(a)], in: solarSystem, radius: 0)
                    d.orientation = simd_quatf(angle: .pi / 2 - a, axis: [0, 1, 0])
                }
            }
            text(p.name, size: 0.018, color: .white, at: [0, radius + 0.025, 0], in: body)
        }
        // asteroid belt (representative, not to scale)
        var g = SystemRandomNumberGenerator()
        let rock = glow(UIColor(white: 0.45, alpha: 1))
        let mesh = MeshResource.generateBox(size: 0.004)
        for _ in 0..<220 {
            let r = Float(0.13 + 0.155 * Double.random(in: 2.2...3.2, using: &g).squareRoot())
            let a = Float.random(in: 0..<(2 * .pi), using: &g)
            let e = ModelEntity(mesh: mesh, materials: [rock])
            e.position = [r * cos(a), Float.random(in: -0.008...0.008, using: &g), r * sin(a)]
            solarSystem.addChild(e)
        }
    }

    private func annulus(_ inner: Float, _ outer: Float) -> MeshResource? {
        var positions: [SIMD3<Float>] = [], index: [UInt32] = []
        for i in 0...96 {
            let a = Float(i) / 96 * 2 * .pi
            positions += [[cos(a) * inner, 0, sin(a) * inner], [cos(a) * outer, 0, sin(a) * outer]]
        }
        for i in 0..<96 {
            let q = UInt32(i * 2)
            index += [q, q + 2, q + 1, q + 1, q + 2, q + 3]
        }
        var d = MeshDescriptor()
        d.positions = MeshBuffers.Positions(positions)
        d.primitives = .triangles(index)
        return try? MeshResource.generate(from: [d])
    }

    func zoomSolar(_ factor: Float) { solarSystem.scale = simd_clamp(solarSystem.scale * factor, [0.6, 0.6, 0.6], [2.5, 2.5, 2.5]) }
    func rotateSolar(_ angle: Float) { solarSystem.orientation = simd_quatf(angle: angle, axis: [0, 1, 0]) * solarSystem.orientation }

    // MARK: - per frame

    private func head() -> SIMD3<Float>? {
        guard tracking.state == .running,
              let d = tracking.queryDeviceAnchor(atTimestamp: CACurrentMediaTime()) else { return nil }
        let t = d.originFromAnchorTransform.columns.3
        return t.y > 0.5 ? [t.x, t.y, t.z] : nil     // pose is zero until tracking settles
    }

    private func setLamp(_ name: String, _ on: Bool, _ color: UIColor = .systemGreen) {
        lamps[name]?.model?.materials = [glow(on ? color : UIColor(white: 0.22, alpha: 1))]
    }

    func update(_ dt: Double) {
        clock += dt
        // the game is played from one seat: if the head ends up well away from it (late tracking,
        // or the Simulator camera being moved) bring the cabin back around the player
        if let h = head(), needsRecentre || simd_distance(h, eye) > 1.2 {
            if !needsRecentre { print("IBE recentred, head had moved \(simd_distance(h, eye)) m") }
            eye = h
            needsRecentre = false
        }
        anchor.position = eye + [0, Float(model.profile.eyeHeight), 0]
        model.update(dt)

        let s = model.sim
        let screen = model.screen
        let inGame = screen == .mission
        let location = inGame ? Int(s.location) : 0

        cockpit.isEnabled = location == 0 && screen != .solar
        interior.isEnabled = location == 1
        sky.isEnabled = location != 1
        world.isEnabled = location != 1 && screen != .hangar && screen != .solar
        hangar.isEnabled = screen == .hangar
        solarSystem.isEnabled = screen == .solar

        let q = inGame ? s.att.f : simd_quatf(angle: 0, axis: [0, 1, 0])
        if location == 0 {
            // the player never moves: the universe turns around the seat
            let inverse = q.inverse
            let pos = inGame ? s.pos.f : SIMD3<Float>(0, 0, 60)
            world.orientation = inverse
            world.position = -inverse.act(pos) - eyeBody
            // on the solar map the planet is tipped out of the way so the orbits read against stars
            sky.orientation = screen == .solar ? simd_quatf(angle: -0.75, axis: [1, 0, 0])
                : (inGame ? inverse : simd_quatf(angle: 0, axis: [0, 1, 0])) * skyTilt
        } else {
            // astronaut: yaw only, the horizon stays level
            let inverse = simd_quatf(angle: Float(-s.crewYaw), axis: [0, 1, 0])
            let pos = inverse.act(-s.crewPos.f)
            world.orientation = inverse; world.position = pos
            interior.orientation = inverse; interior.position = pos
            sky.orientation = inverse * skyTilt
        }
        shipExterior.isEnabled = location == 2
        shipExterior.position = s.pos.f
        shipExterior.orientation = s.att.f

        for b in beacons {
            b.entity.isEnabled = (clock / b.period + b.phase).truncatingRemainder(dividingBy: 1) < 0.18
        }
        let flying = inGame && location == 0 && !model.paused && s.status == 0
        for p in puffs {
            guard var c = p.components[ParticleEmitterComponent.self] else { continue }
            let on = flying && (s.rcsLevel > 0.15 || s.thrustLevel > 0.15)
            if c.isEmitting != on { c.isEmitting = on; p.components.set(c) }
        }
        stick?.position = flying ? [0, 0, -0.012 * Float(min(1, s.thrustLevel))] : .zero
        throttle?.position = [0, 0, flying ? -0.06 * Float(min(1, s.thrustLevel)) : 0]
        for (i, d) in world.children.filter({ $0.name == "debris" }).enumerated() {
            d.orientation = simd_quatf(angle: Float(clock) * 0.15 * Float(i + 1) * 0.4, axis: simd_normalize([1, 0.4, 0.2]))
        }
        crew.position.y = -0.1 + 0.06 * sin(Float(clock) * 0.9)     // idle float
        if location == 1 {                                          // she turns to face you
            let to = s.crewPos.f - crew.position
            if simd_length(to) < 5 { crew.orientation = simd_slerp(crew.orientation, simd_quatf(angle: atan2(to.x, to.z), axis: [0, 1, 0]), Float(min(1, dt * 2))) }
        }

        let has = { (bit: Int) in s.tasks & UInt32(bit) != 0 }
        antennaModule?.isEnabled = !has(Int(IBE_TASK_PART))
        antennaModule?.orientation = simd_quatf(angle: Float(clock) * 0.3, axis: simd_normalize([0.3, 1, 0]))
        for (task, m) in markers {
            m.isEnabled = location == 2 && s.tasks & task == 0
            m.orientation = simd_quatf(angle: Float(clock), axis: [0, 1, 0])
        }
        airlockMarker.isEnabled = location == 2
        airlockMarker.orientation = simd_quatf(angle: .pi / 2, axis: [0, 1, 0])

        pathClock += dt
        if pathClock > 0.5 {
            pathClock = 0
            let points = location == 0 && inGame ? model.predictedPath() : []
            for (i, dot) in path.enumerated() {
                let j = i * 2
                dot.isEnabled = j < points.count
                if j < points.count { dot.position = points[j].f }
            }
        }

        setLamp("power", s.power != 0)
        setLamp("nav", s.nav != 0)
        setLamp("target", s.targetLocked != 0, .cyan)
        setLamp("engine", s.engineArmed != 0, .systemRed)
        setLamp("autopilot", s.autopilot != 0, .cyan)
        setLamp("autodock", s.aiPilot != 0, .systemPurple)
        setLamp("mode", true, s.mode == 0 ? .systemGreen : s.mode == 1 ? .cyan : .systemOrange)
        setLamp("stabilise", s.stabilise != 0)
        setLamp("hatch", s.docked != 0)

        let lightKey = model.profile.cabinLight * 2 + (s.power != 0 || !inGame ? 1 : 0)
        if lightKey != lit {
            lit = lightKey
            let colors: [UIColor] = [UIColor(red: 1, green: 0.78, blue: 0.52, alpha: 1),
                                     UIColor(red: 0.6, green: 0.78, blue: 1, alpha: 1),
                                     UIColor(red: 1, green: 0.3, blue: 0.25, alpha: 1)]
            for l in cabinLights {
                l.components.set(PointLightComponent(color: colors[model.profile.cabinLight % 3],
                                                     intensity: lightKey % 2 == 1 ? 2200 : 200, attenuationRadius: 3))
            }
        }
        if paintedWith != model.profile.paint {
            paintedWith = model.profile.paint
            let paints: [UIColor] = [UIColor.white, UIColor(red: 0.18, green: 0.32, blue: 0.6, alpha: 1),
                                     UIColor(red: 0.7, green: 0.22, blue: 0.1, alpha: 1)]
            for e in [shipExterior, hangar] { paint(e, paints[paintedWith % 3]) }
        }
        if screen == .hangar, let ship = hangar.children.first {
            ship.orientation = simd_quatf(angle: Float(clock) * 0.25, axis: [0, 1, 0])
        }
    }

    /// Tint the painted hull (the `paint` material group in the exported model), keeping its panel texture.
    private func paint(_ e: Entity, _ color: UIColor, hull: Bool = false) {
        let isHull = hull || e.name.hasPrefix("Hull_paint")
        if isHull, let m = e as? ModelEntity {
            m.model?.materials = m.model?.materials.map { material in
                guard var p = material as? PhysicallyBasedMaterial else { return material }
                p.baseColor = .init(tint: color, texture: p.baseColor.texture)
                return p
            } ?? []
        }
        for c in e.children { paint(c, color, hull: isHull) }
    }
}

extension IbeVec3 {
    var f: SIMD3<Float> { SIMD3(Float(x), Float(y), Float(z)) }
}
extension IbeQuat {
    var f: simd_quatf { simd_quatf(ix: Float(x), iy: Float(y), iz: Float(z), r: Float(w)) }
}
