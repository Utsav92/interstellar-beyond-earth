"""Writes VisionOS/SimulatorExperience/Interstellar.xcodeproj (no third-party generator needed)."""
import hashlib, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = ROOT / "VisionOS" / "SimulatorExperience"
sources = ["App/InterstellarApp.swift", "App/GameModel.swift", "App/SpaceScene.swift", "App/Panels.swift",
           "App/SpaceAudio.swift", "App/CoreBridge.cpp",
           "../../AICompanion/autodock/results/AutoDockPolicy.mlpackage"]
resources = [f"../../SharedAssets/USDZ/{n}.usdz" for n in
             ("OdysseyX1", "MeridianStation", "StationInterior", "Cockpit", "Crew", "AntennaModule", "SkyDome", "EarthCap")]
resources += [f"../../SharedAssets/Planets/{n}" for n in
              ("earth_view.jpg", "sky_view.jpg", "environment.png", "earth_bmng_2004_01.jpg")]
resources += [f"../../SharedAssets/Planets/map_{n}.jpg" for n in
              ("sun", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune")]
resources += ["../../SharedGameplayData/Missions/mission01.json", "../../SharedGameplayData/PlanetData/solar_system.json",
              "../../AICompanion/autodock/results/evaluation.json", "../../AICompanion/autodock/results/ppo_log.json"]
others = ["App/Bridging-Header.h", "App/Info.plist"]
kinds = {".swift": "sourcecode.swift", ".cpp": "sourcecode.cpp.cpp", ".h": "sourcecode.c.h", ".plist": "text.plist.xml",
         ".json": "text.json", ".usdz": "file.usdz", ".jpg": "image.jpeg", ".png": "image.png",
         ".mlpackage": "folder.mlpackage"}
missing = [p for p in sources + resources + others if not (APP / p).exists()]
if missing:
    raise SystemExit(f"missing inputs: {missing}")


def uid(key):
    return hashlib.md5(key.encode()).hexdigest()[:24].upper()


objects = {}


def obj(key, body):
    objects[uid(key)] = body
    return uid(key)


def arr(items):
    return "(" + " ".join(f"{i}," for i in items) + ")"


refs = {p: obj("ref" + p, f'{{isa = PBXFileReference; lastKnownFileType = {kinds[pathlib.Path(p).suffix]}; '
                          f'path = "{p}"; name = "{pathlib.Path(p).name}"; sourceTree = SOURCE_ROOT; }}')
        for p in sources + resources + others}
src_build = [obj("build" + p, f"{{isa = PBXBuildFile; fileRef = {refs[p]}; }}") for p in sources]
res_build = [obj("build" + p, f"{{isa = PBXBuildFile; fileRef = {refs[p]}; }}") for p in resources]
product = obj("product", '{isa = PBXFileReference; explicitFileType = wrapper.application; path = Interstellar.app; sourceTree = BUILT_PRODUCTS_DIR; }')
products = obj("products", f'{{isa = PBXGroup; children = ({product},); name = Products; sourceTree = "<group>"; }}')
main = obj("main", f'{{isa = PBXGroup; children = {arr(list(refs.values()) + [products])}; sourceTree = "<group>"; }}')
sp = obj("sources", f"{{isa = PBXSourcesBuildPhase; files = {arr(src_build)}; }}")
rp = obj("resources", f"{{isa = PBXResourcesBuildPhase; files = {arr(res_build)}; }}")


def configs(name, settings):
    ids = []
    for cfg in ("Debug", "Release"):
        s = dict(settings)
        if name == "project":
            s["SWIFT_OPTIMIZATION_LEVEL"] = '"-Onone"' if cfg == "Debug" else '"-O"'
        body = " ".join(f"{k} = {v};" for k, v in s.items())
        ids.append(obj(name + cfg, f"{{isa = XCBuildConfiguration; buildSettings = {{{body}}}; name = {cfg}; }}"))
    return obj(name + "list", f"{{isa = XCConfigurationList; buildConfigurations = {arr(ids)}; defaultConfigurationName = Debug; }}")


plist = {
    "SDKROOT": "xros", "XROS_DEPLOYMENT_TARGET": "2.0", "SUPPORTED_PLATFORMS": '"xros xrsimulator"',
    "SWIFT_VERSION": "5.0", "CLANG_CXX_LANGUAGE_STANDARD": '"c++17"', "GCC_OPTIMIZATION_LEVEL": "2",
    "ALWAYS_SEARCH_USER_PATHS": "NO",
}
target_settings = {
    "PRODUCT_BUNDLE_IDENTIFIER": "research.interstellar.beyondearth", "PRODUCT_NAME": "Interstellar",
    "INFOPLIST_FILE": "App/Info.plist", "GENERATE_INFOPLIST_FILE": "NO", "TARGETED_DEVICE_FAMILY": "7",
    "SWIFT_OBJC_BRIDGING_HEADER": "App/Bridging-Header.h", "CODE_SIGN_STYLE": "Automatic",
    "COREML_CODEGEN_LANGUAGE": "None",
}
tcl = configs("target", target_settings)
pcl = configs("project", plist)
target = obj("target", f'{{isa = PBXNativeTarget; buildConfigurationList = {tcl}; buildPhases = ({sp}, {rp},); '
                       f'buildRules = (); dependencies = (); name = Interstellar; productName = Interstellar; '
                       f'productReference = {product}; productType = "com.apple.product-type.application"; }}')
project = obj("project", f'{{isa = PBXProject; buildConfigurationList = {pcl}; compatibilityVersion = "Xcode 14.0"; '
                         f'mainGroup = {main}; productRefGroup = {products}; projectDirPath = ""; projectRoot = ""; targets = ({target},); }}')
text = "// !$*UTF8*$!\n{ archiveVersion = 1; classes = {}; objectVersion = 56; objects = {\n"
text += "".join(f"{k} = {v};\n" for k, v in objects.items())
text += f"}}; rootObject = {project}; }}\n"
out = APP / "Interstellar.xcodeproj"
(out / "xcshareddata" / "xcschemes").mkdir(parents=True, exist_ok=True)
(out / "project.pbxproj").write_text(text)
ref = f'<BuildableReference BuildableIdentifier="primary" BlueprintIdentifier="{target}" BuildableName="Interstellar.app" BlueprintName="Interstellar" ReferencedContainer="container:Interstellar.xcodeproj"/>'
(out / "xcshareddata" / "xcschemes" / "Interstellar.xcscheme").write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<Scheme version="1.7">
 <BuildAction><BuildActionEntries><BuildActionEntry buildForRunning="YES">{ref}</BuildActionEntry></BuildActionEntries></BuildAction>
 <LaunchAction buildConfiguration="Debug"><BuildableProductRunnable>{ref}</BuildableProductRunnable></LaunchAction>
</Scheme>
''')
print("wrote", out)
