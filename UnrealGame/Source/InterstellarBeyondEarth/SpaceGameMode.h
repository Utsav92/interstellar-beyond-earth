#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "GameFramework/HUD.h"
#include "SpaceGameMode.generated.h"

/** Builds the Earth-orbit scene at runtime on an empty map. */
UCLASS()
class ASpaceGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	ASpaceGameMode();
	virtual void StartPlay() override;
	virtual void Tick(float DeltaSeconds) override;

private:
	UPROPERTY() TObjectPtr<AActor> Part;
	AActor* Spawn(class UStaticMesh* Mesh, const FVector& Location, const FVector& Scale,
		const FRotator& Rotation = FRotator::ZeroRotator, class UMaterialInterface* Material = nullptr);
};

/** Canvas HUD: objectives, resources and the docking readout. */
UCLASS()
class ASpaceHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void DrawHUD() override;
};
