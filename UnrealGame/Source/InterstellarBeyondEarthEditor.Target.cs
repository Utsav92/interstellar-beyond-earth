using UnrealBuildTool;
public class InterstellarBeyondEarthEditorTarget : TargetRules
{
	public InterstellarBeyondEarthEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.V7;
		ExtraModuleNames.Add("InterstellarBeyondEarth");
	}
}
