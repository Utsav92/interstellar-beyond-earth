#include "Misc/AutomationTest.h"
#include "SpaceTypes.h"

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FIbeUnitsTest, "Interstellar.Units",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FIbeUnitsTest::RunTest(const FString&)
{
	// Rotating in the core and then converting must equal converting and then rotating in Unreal.
	FRandomStream Random(7);
	for (int32 i = 0; i < 200; ++i)
	{
		FQuat R = FQuat(Random.VRand(), Random.FRandRange(-3.0f, 3.0f));
		const IbeQuat Q = {R.X, R.Y, R.Z, R.W};
		const IbeVec3 V = {Random.FRandRange(-50.f, 50.f), Random.FRandRange(-50.f, 50.f), Random.FRandRange(-50.f, 50.f)};
		const FVector A = IbeUnits::ToUE(ibe_rotate(Q, V));
		const FVector B = IbeUnits::ToUE(Q).RotateVector(IbeUnits::ToUE(V));
		if (!A.Equals(B, 0.5)) { AddError(FString::Printf(TEXT("mismatch %s vs %s"), *A.ToString(), *B.ToString())); return false; }
	}
	const IbeVec3 Forward = {0, 0, -1};
	TestTrue(TEXT("core forward is Unreal +X, in centimetres"), IbeUnits::ToUE(Forward).Equals(FVector(100, 0, 0)));
	return true;
}
#endif
