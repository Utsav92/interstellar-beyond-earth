"""Editor-Python: import the joined Blender meshes, the sky dome, the Earth cap and their textures.
UnrealEditor-Cmd <uproject> -run=pythonscript -script=<this file>
"""
import os
import unreal

root = os.path.abspath(os.path.join(unreal.Paths.project_dir(), ".."))
tools = unreal.AssetToolsHelpers.get_asset_tools()


def bring(path, destination, name=None):
    task = unreal.AssetImportTask()
    task.filename = os.path.join(root, "SharedAssets", path)
    task.destination_path = destination
    if name:
        task.destination_name = name
    task.automated = True
    task.replace_existing = True
    task.save = True
    tools.import_asset_tasks([task])
    unreal.log(f"IBE_IMPORT {path}: {len(task.imported_object_paths)} objects")


# re-import keeps existing materials, so these generated folders are cleared first by Scripts/unreal.sh import
for name, folder in (("OdysseyX1", "Spacecraft"), ("MeridianStation", "SpaceStations"), ("AntennaModule", "Spacecraft")):
    bring(f"Spacecraft/{name}_joined.glb", f"/Game/{folder}/{name}")
for name in ("SkyDome", "EarthCap"):
    bring(f"Planets/{name}_joined.glb", f"/Game/Planets/{name}")
bring("Planets/earth_view.jpg", "/Game/Planets", "T_EarthView")
bring("Planets/sky_view.jpg", "/Game/Planets", "T_SkyView")

# Nanite's simplified fallback mesh facets the horizon and warps UVs on the Mac renderer
for path in unreal.EditorAssetLibrary.list_assets("/Game", recursive=True):
    asset = unreal.load_asset(path)
    if isinstance(asset, unreal.StaticMesh):
        nanite = asset.get_editor_property("nanite_settings")
        if nanite.enabled:
            nanite.enabled = False
            asset.modify()
            asset.set_editor_property("nanite_settings", nanite)
            saved = unreal.EditorAssetLibrary.save_asset(path, only_if_is_dirty=False)
            unreal.log(f"IBE_IMPORT nanite off: {asset.get_name()} now={asset.get_editor_property('nanite_settings').enabled} saved={saved}")

mel = unreal.MaterialEditingLibrary
for material, texture in (("M_Earth", "T_EarthView"), ("M_Sky", "T_SkyView")):
    path = f"/Game/Materials/{material}"
    mat = unreal.load_asset(path) if unreal.EditorAssetLibrary.does_asset_exist(path) \
        else tools.create_asset(material, "/Game/Materials", unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    sample = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -400, 0)
    sample.texture = unreal.load_asset(f"/Game/Planets/{texture}")
    # the textures are final pictures: hold them below the tone mapper's shoulder
    scale = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -150, 0)
    scale.set_editor_property("const_b", 0.72)
    mel.connect_material_expressions(sample, "RGB", scale, "A")
    mel.connect_material_property(scale, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
unreal.EditorAssetLibrary.save_directory("/Game", only_if_is_dirty=True, recursive=True)
unreal.log("IBE_IMPORT done")
