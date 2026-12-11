using UnrealBuildTool;
public class InterstellarBeyondEarthTarget : TargetRules
{
	public InterstellarBeyondEarthTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.V7;
		ExtraModuleNames.Add("InterstellarBeyondEarth");
	}
}
