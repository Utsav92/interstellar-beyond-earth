// Compiles the shared simulation core into this module (single source of truth).
#include "CoreMinimal.h"
#include "Modules/ModuleManager.h"
THIRD_PARTY_INCLUDES_START
#include "../../../Core/src/ibe_core.cpp"
THIRD_PARTY_INCLUDES_END

IMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, InterstellarBeyondEarth, "InterstellarBeyondEarth");
