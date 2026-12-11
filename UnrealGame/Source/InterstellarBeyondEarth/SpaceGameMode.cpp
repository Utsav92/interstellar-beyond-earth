#include "SpaceGameMode.h"

#include "Components/DirectionalLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/Canvas.h"
#include "Engine/DirectionalLight.h"
#include "Engine/Engine.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Kismet/GameplayStatics.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "SpacecraftPawn.h"

namespace
{
	template <typename T> T* Asset(const TCHAR* Path) { return LoadObject<T>(nullptr, Path); }
}

ASpaceGameMode::ASpaceGameMode()
{
	DefaultPawnClass = ASpacecraftPawn::StaticClass();
	HUDClass = ASpaceHUD::StaticClass();
	PrimaryActorTick.bCanEverTick = true;
}

AActor* ASpaceGameMode::Spawn(UStaticMesh* Mesh, const FVector& Location, const FVector& Scale, const FRotator& Rotation, UMaterialInterface* Material)
{
	if (!Mesh) return nullptr;
	AStaticMeshActor* Actor = GetWorld()->SpawnActor<AStaticMeshActor>(Location, Rotation);
	UStaticMeshComponent* Component = Actor->GetStaticMeshComponent();
	Component->SetMobility(EComponentMobility::Movable);
	Component->SetStaticMesh(Mesh);
	Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	if (Material) Component->SetMaterial(0, Material);
	Actor->SetActorScale3D(Scale);
	return Actor;
}

void ASpaceGameMode::StartPlay()
{
	Super::StartPlay();
	using namespace IbeUnits;
	UStaticMesh* Sphere = Asset<UStaticMesh>(TEXT("/Engine/BasicShapes/Sphere.Sphere"));
	UStaticMesh* Cube = Asset<UStaticMesh>(TEXT("/Engine/BasicShapes/Cube.Cube"));
	UMaterialInterface* Basic = Asset<UMaterialInterface>(TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	auto Tinted = [&](const FLinearColor& Color)
	{
		UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(Basic, this);
		M->SetVectorParameterValue(TEXT("Color"), Color);
		return M;
	};

	// Station: the imported model, or the collision boxes when the asset is missing.
	UStaticMesh* Station = Asset<UStaticMesh>(TEXT("/Game/SpaceStations/MeridianStation/MeridianStation_joined/StaticMeshes/MeridianStation_joined.MeridianStation_joined"));
	if (Station)
	{
		Spawn(Station, FVector::ZeroVector, FVector::OneVector, FRotator(0, 90, 0));
	}
	else
	{
		UE_LOG(LogTemp, Warning, TEXT("IBE_ASSET missing station mesh; showing collision boxes"));
		for (int32 i = 0; i < ibe_station_box_count(); ++i)
		{
			IbeVec3 C, H;
			ibe_station_box(i, &C, &H);
			Spawn(Cube, ToUE(C), FVector(H.z, H.x, H.y) * 2.0, FRotator::ZeroRotator, Tinted(FLinearColor(0.5f, 0.52f, 0.55f)));
		}
	}
	for (int32 i = 0; i < ibe_debris_count(); ++i)
	{
		IbeVec3 C;
		double R = 0;
		ibe_debris(i, &C, &R);
		Spawn(Cube, ToUE(C), FVector(R * 1.6, R * 0.5, R), FRotator(30 * i, 50 * i, 20), Tinted(FLinearColor(0.2f, 0.18f, 0.16f)));
	}
	Part = Spawn(Asset<UStaticMesh>(TEXT("/Game/Spacecraft/AntennaModule/AntennaModule_joined/StaticMeshes/AntennaModule_joined.AntennaModule_joined")),
		ToUE(ibe_task_position(IBE_TASK_PART)), FVector::OneVector);

	// Pre-rendered sky and Earth (Scripts/make_textures.py), unlit. As on Vision Pro the view is
	// pitched 12 degrees so the horizon is visible; the true value at 420 km is 19.6 degrees down.
	const FQuat Tilt = FQuat(FRotator(12, 0, 0));
	auto Backdrop = [&](const TCHAR* MeshPath, const TCHAR* MaterialPath)
	{
		UStaticMesh* Mesh = Asset<UStaticMesh>(MeshPath);
		UMaterialInterface* Material = Asset<UMaterialInterface>(MaterialPath);
		if (!Mesh || !Material)
		{
			UE_LOG(LogTemp, Warning, TEXT("IBE_ASSET missing %s (run Scripts/unreal.sh import)"), MeshPath);
			return;
		}
		AActor* Actor = Spawn(Mesh, FVector::ZeroVector, FVector::OneVector, FRotator::ZeroRotator, Material);
		Actor->SetActorRotation(Tilt * FQuat(FRotator(0, 90, 0)));
		CastChecked<AStaticMeshActor>(Actor)->GetStaticMeshComponent()->SetCastShadow(false);
	};
	Backdrop(TEXT("/Game/Planets/SkyDome/SkyDome_joined/StaticMeshes/SkyDome_joined.SkyDome_joined"), TEXT("/Game/Materials/M_Sky.M_Sky"));
	Backdrop(TEXT("/Game/Planets/EarthCap/EarthCap_joined/StaticMeshes/EarthCap_joined.EarthCap_joined"), TEXT("/Game/Materials/M_Earth.M_Earth"));

	auto Light = [&](const FRotator& Rotation, float Intensity, const FLinearColor& Color, bool bShadows)
	{
		ADirectionalLight* L = GetWorld()->SpawnActor<ADirectionalLight>(FVector::ZeroVector, Rotation);
		UDirectionalLightComponent* C = Cast<UDirectionalLightComponent>(L->GetLightComponent());
		C->SetMobility(EComponentMobility::Movable);
		C->SetIntensity(Intensity);
		C->SetLightColor(Color);
		C->SetCastShadows(bShadows);
		C->ForwardShadingPriority = bShadows ? 1 : 0; // the Sun is the primary light
		C->MarkRenderStateDirty();
	};
	// the Sun matches the one painted into the sky (simulation direction 0.55, 0.5, 0.35)
	Light((-Tilt.RotateVector(FVector(-0.35, 0.55, 0.5))).Rotation(), 2.8f, FLinearColor(1.0f, 0.95f, 0.88f), true);
	Light(FRotator(70, 0, 0), 1.2f, FLinearColor(0.35f, 0.55f, 1.0f), false);     // earthshine from below
}

void ASpaceGameMode::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (const ASpacecraftPawn* Pawn = Cast<ASpacecraftPawn>(UGameplayStatics::GetPlayerPawn(this, 0)))
	{
		if (Part) Part->SetActorHiddenInGame((Pawn->Sim.tasks & IBE_TASK_PART) != 0);
	}
}

void ASpaceHUD::DrawHUD()
{
	Super::DrawHUD();
	ASpacecraftPawn* Pawn = Cast<ASpacecraftPawn>(GetOwningPawn());
	if (!Pawn || !Canvas) return;
	IbeSim& S = Pawn->Sim;
	UFont* Font = GEngine->GetMediumFont();
	const float Scale = FMath::Max(1.0f, Canvas->SizeY / 720.0f);
	float Y = 24 * Scale;
	auto Line = [&](const FString& Text, float X, float& Row, const FLinearColor& Color = FLinearColor::White)
	{
		DrawText(Text, Color, X, Row, Font, Scale);
		Row += 19 * Scale;
	};
	DrawRect(FLinearColor(0, 0, 0, 0.45f), 14 * Scale, 16 * Scale, 340 * Scale, 240 * Scale);
	Line(TEXT("MISSION 01: ORBITAL RENDEZVOUS"), 24 * Scale, Y, FLinearColor(1.0f, 0.7f, 0.35f));
	const int32 Current = ibe_current_objective(&S);
	for (int32 i = 0; i < IBE_OBJECTIVE_COUNT; ++i)
	{
		const bool bDone = (S.objectives & (1u << i)) != 0;
		Line(FString::Printf(TEXT("%s %s"), bDone ? TEXT("[x]") : i == Current ? TEXT(" >>") : TEXT("[ ]"), UTF8_TO_TCHAR(ibe_objective_title(i))),
			24 * Scale, Y, bDone ? FLinearColor::Green : i == Current ? FLinearColor::White : FLinearColor(0.55f, 0.55f, 0.6f));
	}

	const float Right = Canvas->SizeX - 300 * Scale;
	float Y2 = 24 * Scale;
	DrawRect(FLinearColor(0, 0, 0, 0.45f), Right - 10 * Scale, 16 * Scale, 296 * Scale, 240 * Scale);
	const IbeDocking D = ibe_docking(&S);
	Line(FString::Printf(TEXT("Fuel %.0f kg   Battery %.0f%%   Hull %.0f%%"), S.fuel, S.battery * 100, S.hull * 100), Right, Y2);
	Line(FString::Printf(TEXT("T+%02d:%02d   %s"), int32(S.time) / 60, int32(S.time) % 60,
		S.location == IBE_LOC_COCKPIT ? TEXT("COCKPIT") : S.location == IBE_LOC_STATION ? TEXT("STATION") : TEXT("EVA")), Right, Y2);
	Line(FString::Printf(TEXT("Range %.2f m"), D.range), Right, Y2);
	Line(FString::Printf(TEXT("Closing %+.2f m/s   Drift %.2f"), D.axialSpeed, D.lateralSpeed), Right, Y2);
	Line(FString::Printf(TEXT("Offset %.2f m   Angle %.1f deg"), FMath::Sqrt(D.offsetX * D.offsetX + D.offsetY * D.offsetY), D.angleDeg), Right, Y2);
	Line(S.docked ? TEXT("DOCKED") : D.withinLimits ? TEXT("WITHIN CAPTURE LIMITS") : TEXT("OUTSIDE CAPTURE LIMITS"), Right, Y2,
		S.docked || D.withinLimits ? FLinearColor::Green : FLinearColor(1.0f, 0.55f, 0.1f));
	Line(FString::Printf(TEXT("Autopilot %s%s"), S.autopilot ? TEXT("ON") : TEXT("off"), Pawn->bAutoplay ? TEXT("   [AUTOPLAY]") : TEXT("")), Right, Y2);

	// docking reticle
	if (S.nav && S.location == IBE_LOC_COCKPIT && !S.docked)
	{
		const float CX = Canvas->SizeX / 2.0f, CY = Canvas->SizeY / 2.0f;
		const FLinearColor C = D.withinLimits ? FLinearColor::Green : FLinearColor(0.4f, 0.8f, 1.0f, 0.8f);
		DrawLine(CX - 14 * Scale, CY, CX + 14 * Scale, CY, C);
		DrawLine(CX, CY - 14 * Scale, CX, CY + 14 * Scale, C);
		const float PX = CX + FMath::Clamp(D.offsetX, -3.0, 3.0) * 30 * Scale;
		const float PY = CY - FMath::Clamp(D.offsetY, -3.0, 3.0) * 30 * Scale;
		DrawRect(FLinearColor(1.0f, 0.6f, 0.1f), PX - 4 * Scale, PY - 4 * Scale, 8 * Scale, 8 * Scale);
	}

	float Bottom = Canvas->SizeY - 66 * Scale;
	DrawRect(FLinearColor(0, 0, 0, 0.45f), 14 * Scale, Bottom - 8 * Scale, Canvas->SizeX - 28 * Scale, 54 * Scale);
	Line(Pawn->Message, 24 * Scale, Bottom);
	Line(TEXT("1 power 2 nav 3 target 4 autopilot | WASD RF move, arrows QE rotate | H hatch X/C airlock B board Space use | V view F5/F9 save/load Backspace restart"),
		24 * Scale, Bottom, FLinearColor(0.6f, 0.65f, 0.75f));
	if (S.status != IBE_STATUS_ACTIVE)
	{
		const FString Result = S.status == IBE_STATUS_SUCCESS ? FString::Printf(TEXT("MISSION COMPLETE   score %d"), S.score)
			: FString::Printf(TEXT("MISSION FAILED: %s"), UTF8_TO_TCHAR(ibe_failure_text(S.failure)));
		DrawText(Result, S.status == IBE_STATUS_SUCCESS ? FLinearColor::Green : FLinearColor::Red,
			Canvas->SizeX / 2.0f - 180 * Scale, Canvas->SizeY * 0.4f, Font, Scale * 2);
	}
}
