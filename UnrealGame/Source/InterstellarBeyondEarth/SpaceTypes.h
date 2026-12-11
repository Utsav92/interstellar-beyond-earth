#pragma once

#include "CoreMinimal.h"
#include "../../../Core/include/ibe_core.h"

// Core frame (right-handed, metres, Y up, -Z forward) <-> Unreal (left-handed, cm, Z up, X forward).
namespace IbeUnits
{
	inline FVector ToUE(const IbeVec3& V) { return FVector(-V.z, V.x, V.y) * 100.0; }
	inline FQuat ToUE(const IbeQuat& Q) { return FQuat(Q.z, -Q.x, -Q.y, Q.w); }
}
