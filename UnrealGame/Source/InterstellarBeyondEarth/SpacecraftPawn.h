#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "SpaceTypes.h"
#include "SpacecraftPawn.generated.h"

class UCameraComponent;
class UStaticMeshComponent;
class UInputAction;
class UInputMappingContext;
struct FInputActionValue;

/** Player pawn: reads Enhanced Input, steps the shared simulation and drives the view. */
UCLASS()
class ASpacecraftPawn : public APawn
{
	GENERATED_BODY()

public:
	ASpacecraftPawn();
	virtual void Tick(float DeltaSeconds) override;
	virtual void BeginPlay() override;
	virtual void SetupPlayerInputComponent(UInputComponent* Input) override;

	IbeSim Sim;
	FString Message;
	bool bAutoplay = false;
	bool bChaseCamera = false;

	void RunCommand(IbeCommand Command);
	void Restart_();
	void Save();
	void Load();

private:
	UPROPERTY() TObjectPtr<UCameraComponent> Camera;
	UPROPERTY() TObjectPtr<UStaticMeshComponent> ShipMesh;
	UPROPERTY() TObjectPtr<UInputMappingContext> Mapping;
	UPROPERTY() TMap<FName, TObjectPtr<UInputAction>> Actions;

	IbeInput Held = {};
	double Accumulator = 0;
	float TimeScale = 1;
	int32 LastObjective = 0;
	bool bLoggedEnd = false;
	FString ShotPath;
	double ShotClock = 0;
	bool bShotTaken = false;

	UInputAction* MakeAction(FName Name, bool bAxis);
	void ApplyView();
	FString SavePath() const;
};
