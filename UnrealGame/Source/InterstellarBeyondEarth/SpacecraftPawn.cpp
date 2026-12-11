#include "SpacecraftPawn.h"

#include "Camera/CameraComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "EnhancedInputComponent.h"
#include "EnhancedInputSubsystems.h"
#include "InputAction.h"
#include "InputMappingContext.h"
#include "InputModifiers.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "UnrealClient.h"

DEFINE_LOG_CATEGORY_STATIC(LogIbe, Log, All);

namespace
{
	const IbeVec3 EyeBody = {0, 0.5, -2.2};
}

ASpacecraftPawn::ASpacecraftPawn()
{
	PrimaryActorTick.bCanEverTick = true;
	AutoPossessPlayer = EAutoReceiveInput::Player0;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	ShipMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Ship"));
	ShipMesh->SetupAttachment(RootComponent);
	ShipMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision); // the core owns collision
	Camera = CreateDefaultSubobject<UCameraComponent>(TEXT("Camera"));
	Camera->SetupAttachment(RootComponent);
	Camera->SetFieldOfView(80);
	ibe_reset(&Sim, nullptr);
}

void ASpacecraftPawn::BeginPlay()
{
	Super::BeginPlay();
	const TCHAR* Cmd = FCommandLine::Get();
	bAutoplay = FParse::Param(Cmd, TEXT("IbeAutoplay"));
	bChaseCamera = FParse::Param(Cmd, TEXT("IbeChase"));
	FParse::Value(Cmd, TEXT("IbeSpeed="), TimeScale);

	if (UStaticMesh* Mesh = LoadObject<UStaticMesh>(nullptr, TEXT("/Game/Spacecraft/OdysseyX1/OdysseyX1_joined/StaticMeshes/OdysseyX1_joined.OdysseyX1_joined")))
	{
		ShipMesh->SetStaticMesh(Mesh);
		ShipMesh->SetRelativeRotation(FRotator(0, 90, 0));
	}
	else
	{
		UE_LOG(LogIbe, Warning, TEXT("IBE_ASSET missing Odyssey mesh (run Scripts/import_assets.py)"));
	}
	FParse::Value(Cmd, TEXT("IbeShot="), ShotPath);
	// -IbeStart=dock|eva fast-forwards the real simulation with the bot
	FString Start;
	if (FParse::Value(Cmd, TEXT("IbeStart="), Start))
	{
		for (int32 i = 0; i < 60 * 900 && Sim.status == IBE_STATUS_ACTIVE; ++i)
		{
			if (Start == TEXT("dock") && ibe_docking(&Sim).range < 12) break;
			if (Start == TEXT("eva") && Sim.location == IBE_LOC_EVA && (Sim.tasks & IBE_TASK_COLLAR)) break;
			IbeInput In;
			ibe_bot(&Sim, &In);
			ibe_step(&Sim, &In, 1.0 / 60);
		}
		LastObjective = ibe_current_objective(&Sim);
	}
	Message = Sim.time > 0 ? TEXT("Fast-forwarded by the scripted pilot.") : TEXT("Mission Control: power up your systems (key 1).");
	ApplyView();
}

UInputAction* ASpacecraftPawn::MakeAction(FName Name, bool bAxis)
{
	UInputAction* Action = NewObject<UInputAction>(this, Name);
	Action->ValueType = bAxis ? EInputActionValueType::Axis1D : EInputActionValueType::Boolean;
	Actions.Add(Name, Action);
	return Action;
}

void ASpacecraftPawn::SetupPlayerInputComponent(UInputComponent* InputComponent)
{
	Super::SetupPlayerInputComponent(InputComponent);
	UEnhancedInputComponent* Enhanced = Cast<UEnhancedInputComponent>(InputComponent);
	if (!Enhanced) return;
	Mapping = NewObject<UInputMappingContext>(this);

	// Held axes: positive and negative keys, plus a gamepad axis where it fits.
	struct FAxis { const TCHAR* Name; FKey Plus; FKey Minus; FKey Pad; double* Target; };
	const FAxis Axes[] = {
		{TEXT("TX"), EKeys::D, EKeys::A, EKeys::Gamepad_LeftX, &Held.translate.x},
		{TEXT("TY"), EKeys::R, EKeys::F, EKeys::Invalid, &Held.translate.y},
		{TEXT("TZ"), EKeys::S, EKeys::W, EKeys::Invalid, &Held.translate.z},
		{TEXT("Pitch"), EKeys::Up, EKeys::Down, EKeys::Gamepad_RightY, &Held.rotate.x},
		{TEXT("Yaw"), EKeys::Left, EKeys::Right, EKeys::Invalid, &Held.rotate.y},
		{TEXT("Roll"), EKeys::Q, EKeys::E, EKeys::Invalid, &Held.rotate.z},
		{TEXT("Throttle"), EKeys::LeftShift, EKeys::Invalid, EKeys::Gamepad_RightTriggerAxis, &Held.throttle},
	};
	for (const FAxis& A : Axes)
	{
		UInputAction* Action = MakeAction(A.Name, true);
		Mapping->MapKey(Action, A.Plus);
		if (A.Minus.IsValid()) Mapping->MapKey(Action, A.Minus).Modifiers.Add(NewObject<UInputModifierNegate>(this));
		if (A.Pad.IsValid()) Mapping->MapKey(Action, A.Pad);
		double* Target = A.Target;
		Enhanced->BindActionValueLambda(Action, ETriggerEvent::Triggered, [Target](const FInputActionValue& V) { *Target = V.Get<float>(); });
		Enhanced->BindActionValueLambda(Action, ETriggerEvent::Completed, [Target](const FInputActionValue&) { *Target = 0; });
	}
	UInputAction* Interact = MakeAction(TEXT("Interact"), false);
	Mapping->MapKey(Interact, EKeys::SpaceBar);
	Mapping->MapKey(Interact, EKeys::Gamepad_FaceButton_Bottom);
	Enhanced->BindActionValueLambda(Interact, ETriggerEvent::Triggered, [this](const FInputActionValue&) { Held.interact = 1; });
	Enhanced->BindActionValueLambda(Interact, ETriggerEvent::Completed, [this](const FInputActionValue&) { Held.interact = 0; });

	auto Press = [&](const TCHAR* Name, FKey Key, TFunction<void()> Fn)
	{
		UInputAction* Action = MakeAction(Name, false);
		Mapping->MapKey(Action, Key);
		Enhanced->BindActionValueLambda(Action, ETriggerEvent::Started, [Fn](const FInputActionValue&) { Fn(); });
	};
	const TPair<FKey, IbeCommand> Commands[] = {
		{EKeys::One, IBE_CMD_TOGGLE_POWER}, {EKeys::Two, IBE_CMD_TOGGLE_NAV}, {EKeys::Three, IBE_CMD_LOCK_TARGET},
		{EKeys::Four, IBE_CMD_TOGGLE_AUTOPILOT}, {EKeys::Six, IBE_CMD_CYCLE_MODE}, {EKeys::Seven, IBE_CMD_ARM_ENGINE},
		{EKeys::H, IBE_CMD_ENTER_STATION}, {EKeys::X, IBE_CMD_EXIT_AIRLOCK}, {EKeys::C, IBE_CMD_ENTER_AIRLOCK},
		{EKeys::B, IBE_CMD_BOARD_SHIP}, {EKeys::G, IBE_CMD_EMERGENCY_RETURN}, {EKeys::U, IBE_CMD_UNDOCK}};
	for (const TPair<FKey, IbeCommand>& C : Commands)
	{
		const IbeCommand Command = C.Value;
		Press(*FString::Printf(TEXT("Cmd%d"), int32(Command)), C.Key, [this, Command]() { RunCommand(Command); });
	}
	Press(TEXT("Chase"), EKeys::V, [this]() { bChaseCamera = !bChaseCamera; });
	Press(TEXT("RestartMission"), EKeys::BackSpace, [this]() { Restart_(); });
	Press(TEXT("SaveGame"), EKeys::F5, [this]() { Save(); });
	Press(TEXT("LoadGame"), EKeys::F9, [this]() { Load(); });

	if (APlayerController* PC = Cast<APlayerController>(GetController()))
	{
		if (auto* Subsystem = ULocalPlayer::GetSubsystem<UEnhancedInputLocalPlayerSubsystem>(PC->GetLocalPlayer()))
		{
			Subsystem->AddMappingContext(Mapping, 0);
		}
	}
}

void ASpacecraftPawn::RunCommand(IbeCommand Command)
{
	char Why[200] = {0};
	ibe_command(&Sim, Command, Why, sizeof(Why));
	Message = UTF8_TO_TCHAR(Why);
}

void ASpacecraftPawn::Restart_()
{
	ibe_reset(&Sim, nullptr);
	LastObjective = 0;
	bLoggedEnd = false;
	Message = TEXT("Mission restarted.");
}

FString ASpacecraftPawn::SavePath() const { return FPaths::ProjectSavedDir() / TEXT("ibe_checkpoint.bin"); }

void ASpacecraftPawn::Save()
{
	TArray<uint8> Data;
	Data.SetNumUninitialized(ibe_save_size());
	ibe_save(&Sim, Data.GetData());
	Message = FFileHelper::SaveArrayToFile(Data, *SavePath()) ? TEXT("Progress saved.") : TEXT("Save failed.");
}

void ASpacecraftPawn::Load()
{
	TArray<uint8> Data;
	if (FFileHelper::LoadFileToArray(Data, *SavePath()) && ibe_load(&Sim, Data.GetData(), Data.Num()))
	{
		LastObjective = ibe_current_objective(&Sim);
		bLoggedEnd = false;
		Message = TEXT("Mission restored.");
	}
	else
	{
		Message = TEXT("No valid save.");
	}
}

void ASpacecraftPawn::ApplyView()
{
	using namespace IbeUnits;
	if (Sim.location == IBE_LOC_COCKPIT)
	{
		SetActorLocationAndRotation(ToUE(Sim.pos), ToUE(Sim.att));
		Camera->SetRelativeLocation(bChaseCamera ? FVector(-1600, 0, 550) : ToUE(EyeBody));
		Camera->SetRelativeRotation(bChaseCamera ? FRotator(-14, 0, 0) : FRotator::ZeroRotator);
		ShipMesh->SetRelativeLocation(FVector::ZeroVector);
		ShipMesh->SetVisibility(bChaseCamera || Sim.docked == 0 ? bChaseCamera : false);
	}
	else
	{
		// astronaut view, yaw only; the parked ship stays where it is
		const FQuat Yaw(FRotator(0, -FMath::RadiansToDegrees(Sim.crewYaw), 0));
		SetActorLocationAndRotation(ToUE(Sim.crewPos), Yaw);
		Camera->SetRelativeLocation(FVector::ZeroVector);
		Camera->SetRelativeRotation(FRotator::ZeroRotator);
		ShipMesh->SetWorldLocationAndRotation(ToUE(Sim.pos), ToUE(Sim.att) * FQuat(FRotator(0, 90, 0)));
		ShipMesh->SetVisibility(Sim.location == IBE_LOC_EVA);
	}
}

void ASpacecraftPawn::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (!ShotPath.IsEmpty())
	{
		// wait for shaders and streaming, capture the frame with HUD, then quit
		ShotClock += FMath::Min(DeltaSeconds, 0.1f);
		if (!bShotTaken && ShotClock > 20)
		{
			bShotTaken = true;
			FScreenshotRequest::RequestScreenshot(ShotPath, true, false);
		}
		else if (ShotClock > 24) FPlatformMisc::RequestExit(false);
	}
	Accumulator += FMath::Min(DeltaSeconds, 0.1f) * TimeScale;
	while (Accumulator >= 1.0 / 60 && Sim.status == IBE_STATUS_ACTIVE)
	{
		Accumulator -= 1.0 / 60;
		IbeInput In = Held;
		if (bAutoplay) ibe_bot(&Sim, &In);
		ibe_step(&Sim, &In, 1.0 / 60);
		if (Sim.events & IBE_EVT_CONTACT_REJECTED)
			Message = FString::Printf(TEXT("Docking rejected: %s."), UTF8_TO_TCHAR(ibe_contact_text(Sim.contactReason)));
		const int32 Objective = ibe_current_objective(&Sim);
		while (LastObjective < Objective)
		{
			Message = FString::Printf(TEXT("Objective complete: %s"), UTF8_TO_TCHAR(ibe_objective_title(LastObjective)));
			UE_LOG(LogIbe, Display, TEXT("IBE_OBJECTIVE %d %s t=%.1f fuel=%.1f"), LastObjective + 1,
				UTF8_TO_TCHAR(ibe_objective_title(LastObjective)), Sim.time, Sim.fuel);
			++LastObjective;
		}
	}
	if (Sim.status != IBE_STATUS_ACTIVE && !bLoggedEnd)
	{
		bLoggedEnd = true;
		UE_LOG(LogIbe, Display, TEXT("IBE_RESULT status=%d score=%d time=%.1f fuel=%.1f hull=%.2f"),
			Sim.status, Sim.score, Sim.time, Sim.fuel, Sim.hull);
		if (FParse::Param(FCommandLine::Get(), TEXT("IbeExitOnEnd"))) FPlatformMisc::RequestExit(false);
	}
	ApplyView();
}
