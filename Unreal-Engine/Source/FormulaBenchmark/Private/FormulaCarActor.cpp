// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaCarActor.h"
#include "FormulaBenchmarkModule.h"
#include "FormulaCoordUtils.h"
#include "FormulaMirrorCapture.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Materials/MaterialInstanceDynamic.h"

namespace
{
	// Exact vehicle dimensions from Configs/coordinate_and_asset_spec.json converted to UE5 cm:
	// Canonical +Z forward -> UE +X, +X right -> UE +Y, +Y up -> UE +Z
	constexpr float FrontAxleX_Cm = 170.0f;    // +1.70 m
	constexpr float RearAxleX_Cm = -170.0f;    // -1.70 m
	constexpr float HalfTrackY_Cm = 78.0f;     // 1.56 m / 2
	constexpr float WheelCenterZ_Cm = 36.0f;   // 0.36 m radius
	constexpr float SteeringWheelX_Cm = 38.0f;
	constexpr float SteeringWheelZ_Cm = 53.0f;
}

AFormulaCarActor::AFormulaCarActor()
{
	PrimaryActorTick.bCanEverTick = false;

	CarRoot = CreateDefaultSubobject<USceneComponent>(TEXT("CarRoot"));
	SetRootComponent(CarRoot);

	ChassisPivot = CreateDefaultSubobject<USceneComponent>(TEXT("ChassisPivot"));
	ChassisPivot->SetupAttachment(CarRoot);

	BodyMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("BodyMesh"));
	BodyMesh->SetupAttachment(ChassisPivot);
	BodyMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	BodyMesh->SetCastShadow(true);

	SteeringWheelMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("SteeringWheelMesh"));
	SteeringWheelMesh->SetupAttachment(ChassisPivot);
	SteeringWheelMesh->SetRelativeLocation(FVector(SteeringWheelX_Cm, 0.0f, SteeringWheelZ_Cm));
	SteeringWheelMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	SteeringWheelMesh->SetCastShadow(false);

	// Front steering hubs (steer around +Z Yaw)
	FrontLeftSteerHub = CreateDefaultSubobject<USceneComponent>(TEXT("FrontLeftSteerHub"));
	FrontLeftSteerHub->SetupAttachment(CarRoot);
	FrontLeftSteerHub->SetRelativeLocation(FVector(FrontAxleX_Cm, -HalfTrackY_Cm, WheelCenterZ_Cm));

	FrontRightSteerHub = CreateDefaultSubobject<USceneComponent>(TEXT("FrontRightSteerHub"));
	FrontRightSteerHub->SetupAttachment(CarRoot);
	FrontRightSteerHub->SetRelativeLocation(FVector(FrontAxleX_Cm, HalfTrackY_Cm, WheelCenterZ_Cm));

	// Four independent wheel static mesh components
	WheelFrontLeft = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("WheelFrontLeft"));
	WheelFrontLeft->SetupAttachment(FrontLeftSteerHub);
	WheelFrontLeft->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	WheelFrontLeft->SetCastShadow(true);

	WheelFrontRight = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("WheelFrontRight"));
	WheelFrontRight->SetupAttachment(FrontRightSteerHub);
	WheelFrontRight->SetRelativeRotation(FRotator(0.0f, 180.0f, 0.0f)); // Mirror outward face on right side
	WheelFrontRight->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	WheelFrontRight->SetCastShadow(true);

	WheelRearLeft = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("WheelRearLeft"));
	WheelRearLeft->SetupAttachment(CarRoot);
	WheelRearLeft->SetRelativeLocation(FVector(RearAxleX_Cm, -HalfTrackY_Cm, WheelCenterZ_Cm));
	WheelRearLeft->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	WheelRearLeft->SetCastShadow(true);

	WheelRearRight = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("WheelRearRight"));
	WheelRearRight->SetupAttachment(CarRoot);
	WheelRearRight->SetRelativeLocation(FVector(RearAxleX_Cm, HalfTrackY_Cm, WheelCenterZ_Cm));
	WheelRearRight->SetRelativeRotation(FRotator(0.0f, 180.0f, 0.0f));
	WheelRearRight->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	WheelRearRight->SetCastShadow(true);

	// Rear-view mirror SceneCapture2D looking backwards (-X)
	MirrorCaptureComponent = CreateDefaultSubobject<UFormulaMirrorCaptureComponent>(TEXT("MirrorCaptureComponent"));
	MirrorCaptureComponent->SetupAttachment(ChassisPivot);
	MirrorCaptureComponent->SetRelativeLocation(FVector(-18.0f, 0.0f, 76.0f));
	MirrorCaptureComponent->SetRelativeRotation(FRotator(0.0f, 180.0f, 0.0f));
}

void AFormulaCarActor::BeginPlay()
{
	Super::BeginPlay();
	EnsureMeshesLoaded();
	if (!bDynamicMaterialsReady)
	{
		CreateDynamicMaterialInstances();
	}
}

void AFormulaCarActor::EnsureMeshesLoaded()
{
	auto LoadMeshIfNull = [](UStaticMeshComponent* Comp, const TCHAR* AssetPath)
	{
		if (Comp && Comp->GetStaticMesh() == nullptr)
		{
			if (UStaticMesh* Mesh = Cast<UStaticMesh>(StaticLoadObject(UStaticMesh::StaticClass(), nullptr, AssetPath)))
			{
				Comp->SetStaticMesh(Mesh);
			}
		}
	};

	LoadMeshIfNull(BodyMesh, TEXT("/Game/Cars/SM_FormulaCar_Body.SM_FormulaCar_Body"));
	LoadMeshIfNull(SteeringWheelMesh, TEXT("/Game/Cars/SM_FormulaSteeringWheel.SM_FormulaSteeringWheel"));
	LoadMeshIfNull(WheelFrontLeft, TEXT("/Game/Cars/SM_FormulaWheel_Front.SM_FormulaWheel_Front"));
	LoadMeshIfNull(WheelFrontRight, TEXT("/Game/Cars/SM_FormulaWheel_Front.SM_FormulaWheel_Front"));
	LoadMeshIfNull(WheelRearLeft, TEXT("/Game/Cars/SM_FormulaWheel_Rear.SM_FormulaWheel_Rear"));
	LoadMeshIfNull(WheelRearRight, TEXT("/Game/Cars/SM_FormulaWheel_Rear.SM_FormulaWheel_Rear"));
}

void AFormulaCarActor::CreateDynamicMaterialInstances()
{
	GlossPaintMIDs.Reset();
	MattePaintMIDs.Reset();
	WettableMIDs.Reset();
	RainLightMIDs.Reset();
	MirrorSurfaceMID = nullptr;

	auto BindComponentMaterials = [this](UStaticMeshComponent* MeshComp, bool bIsBody)
	{
		if (!MeshComp || MeshComp->GetStaticMesh() == nullptr)
		{
			return;
		}
		const TArray<FName> SlotNames = MeshComp->GetMaterialSlotNames();
		const int32 NumMats = MeshComp->GetNumMaterials();
		for (int32 Idx = 0; Idx < NumMats; ++Idx)
		{
			UMaterialInterface* BaseMat = MeshComp->GetMaterial(Idx);
			if (!BaseMat)
			{
				continue;
			}
			UMaterialInstanceDynamic* MID = MeshComp->CreateAndSetMaterialInstanceDynamic(Idx);
			if (!MID)
			{
				continue;
			}
			WettableMIDs.Add(MID);

			const FString SlotStr = SlotNames.IsValidIndex(Idx) ? SlotNames[Idx].ToString() : FString();
			if (bIsBody)
			{
				if (SlotStr.Contains(TEXT("CarPaint_Gloss"), ESearchCase::IgnoreCase) || Idx == 0)
				{
					GlossPaintMIDs.Add(MID);
				}
				else if (SlotStr.Contains(TEXT("CarPaint_Matte"), ESearchCase::IgnoreCase))
				{
					MattePaintMIDs.Add(MID);
				}
				else if (SlotStr.Contains(TEXT("Emissive_RainLight"), ESearchCase::IgnoreCase))
				{
					RainLightMIDs.Add(MID);
				}
				else if (SlotStr.Contains(TEXT("Mirror"), ESearchCase::IgnoreCase))
				{
					MirrorSurfaceMID = MID;
				}
			}
		}
	};

	BindComponentMaterials(BodyMesh, true);
	BindComponentMaterials(WheelFrontLeft, false);
	BindComponentMaterials(WheelFrontRight, false);
	BindComponentMaterials(WheelRearLeft, false);
	BindComponentMaterials(WheelRearRight, false);

	bDynamicMaterialsReady = true;
}

void AFormulaCarActor::InitializeCar(const FFormulaTeamLivery& Livery, int32 InCarNumber, bool bInIsHeroCar)
{
	bIsHeroCar = bInIsHeroCar;
	EnsureMeshesLoaded();
	if (!bDynamicMaterialsReady)
	{
		CreateDynamicMaterialInstances();
	}
	ApplyTeamLivery(Livery, InCarNumber);

	if (MirrorCaptureComponent)
	{
		MirrorCaptureComponent->SetMirrorActive(false);
	}
}

void AFormulaCarActor::ApplyTeamLivery(const FFormulaTeamLivery& Livery, int32 InCarNumber)
{
	CurrentLivery = Livery;
	CarNumber = InCarNumber;

	for (UMaterialInstanceDynamic* MID : GlossPaintMIDs)
	{
		if (!MID) continue;
		MID->SetVectorParameterValue(TEXT("PrimaryColor"), Livery.PrimaryColor);
		MID->SetVectorParameterValue(TEXT("SecondaryColor"), Livery.SecondaryColor);
		MID->SetVectorParameterValue(TEXT("AccentColor"), Livery.AccentColor);
		MID->SetScalarParameterValue(TEXT("ClearCoatAmount"), bClearCoatEnabled ? Livery.GlossRatio : 0.0f);
		MID->SetScalarParameterValue(TEXT("BaseRoughness"), FMath::Lerp(0.42f, 0.16f, Livery.GlossRatio));
	}

	for (UMaterialInstanceDynamic* MID : MattePaintMIDs)
	{
		if (!MID) continue;
		MID->SetVectorParameterValue(TEXT("PrimaryColor"), Livery.SecondaryColor);
		MID->SetVectorParameterValue(TEXT("SecondaryColor"), Livery.PrimaryColor);
		MID->SetVectorParameterValue(TEXT("AccentColor"), Livery.AccentColor);
		MID->SetScalarParameterValue(TEXT("ClearCoatAmount"), 0.0f);
		MID->SetScalarParameterValue(TEXT("BaseRoughness"), 0.58f);
	}
}

void AFormulaCarActor::SetClearCoatEnabled(bool bEnabled)
{
	bClearCoatEnabled = bEnabled;
	for (UMaterialInstanceDynamic* MID : GlossPaintMIDs)
	{
		if (MID)
		{
			MID->SetScalarParameterValue(TEXT("ClearCoatAmount"), bClearCoatEnabled ? CurrentLivery.GlossRatio : 0.0f);
		}
	}
}

void AFormulaCarActor::SetWetness(float InWetness)
{
	CurrentWetness = FMath::Clamp(InWetness, 0.0f, 1.0f);
	for (UMaterialInstanceDynamic* MID : WettableMIDs)
	{
		if (MID)
		{
			MID->SetScalarParameterValue(TEXT("Wetness"), CurrentWetness);
		}
	}
}

void AFormulaCarActor::SetRainLightActive(bool bActive)
{
	const float EmissiveVal = bActive ? 18.0f : 1.5f;
	for (UMaterialInstanceDynamic* MID : RainLightMIDs)
	{
		if (MID)
		{
			MID->SetScalarParameterValue(TEXT("EmissiveIntensity"), EmissiveVal);
		}
	}
}

void AFormulaCarActor::ConfigureMirror(EFormulaQualityTier Tier, bool bActive)
{
	if (!MirrorCaptureComponent)
	{
		return;
	}
	MirrorCaptureComponent->ConfigureForQualityTier(Tier);
	MirrorCaptureComponent->SetMirrorActive(bIsHeroCar && bActive);
	UpdateMirrorMaterialBinding();
}

void AFormulaCarActor::UpdateMirrorMaterialBinding()
{
	if (MirrorSurfaceMID && MirrorCaptureComponent && MirrorCaptureComponent->GetMirrorRenderTarget())
	{
		MirrorSurfaceMID->SetTextureParameterValue(TEXT("MirrorTexture"), MirrorCaptureComponent->GetMirrorRenderTarget());
	}
}

void AFormulaCarActor::UpdateCarKinematics(
	const FFormulaTrackSample& TrackSample,
	float LateralOffsetM,
	float SpeedMps,
	float DeltaTime,
	float LongitudinalAccelMps2,
	float LateralAccelMps2)
{
	CurrentTrackDistM = TrackSample.DistM;
	CurrentSpeedMps = FMath::Max(SpeedMps, 0.0f);

	// 1. Place vehicle root accurately on the banked road surface
	const FVector WorldPos = TrackSample.PositionUE
		+ TrackSample.RightUE * FFormulaCoordUtils::MetersToCm(LateralOffsetM);
	const FRotator WorldRot = FFormulaCoordUtils::BuildTrackBasisRotatorUE(TrackSample.TangentUE, TrackSample.NormalUE);
	SetActorLocationAndRotation(WorldPos, WorldRot, false, nullptr, ETeleportType::TeleportPhysics);

	// 2. Spin all four wheels at angular velocity omega = v / 0.36m
	// In UE5 (+X forward, +Z up), negative Pitch rotates top (+Z) forward toward +X.
	const float AngularVelRadPerS = CurrentSpeedMps / FFormulaCoordUtils::WheelRadiusMeters;
	const float DeltaSpinDeg = FMath::RadiansToDegrees(AngularVelRadPerS * FMath::Max(DeltaTime, 0.0f));
	WheelSpinAngleDeg = FMath::Fmod(WheelSpinAngleDeg + DeltaSpinDeg, 360.0f);

	if (WheelFrontLeft)  WheelFrontLeft->SetRelativeRotation(FRotator(-WheelSpinAngleDeg, 0.0f, 0.0f));
	if (WheelFrontRight) WheelFrontRight->SetRelativeRotation(FRotator(WheelSpinAngleDeg, 180.0f, 0.0f));
	if (WheelRearLeft)   WheelRearLeft->SetRelativeRotation(FRotator(-WheelSpinAngleDeg, 0.0f, 0.0f));
	if (WheelRearRight)  WheelRearRight->SetRelativeRotation(FRotator(WheelSpinAngleDeg, 180.0f, 0.0f));

	// 3. Steer front wheel hubs and cockpit steering wheel
	const float ClampedSteerDeg = FMath::Clamp(TrackSample.SteerAngleDeg, -24.0f, 24.0f);
	if (FrontLeftSteerHub)  FrontLeftSteerHub->SetRelativeRotation(FRotator(0.0f, ClampedSteerDeg, 0.0f));
	if (FrontRightSteerHub) FrontRightSteerHub->SetRelativeRotation(FRotator(0.0f, ClampedSteerDeg, 0.0f));
	if (SteeringWheelMesh)  SteeringWheelMesh->SetRelativeRotation(FRotator(0.0f, 0.0f, ClampedSteerDeg * 2.5f));

	// 4. Subtle deterministic suspension heave, squat/dive pitch, and cornering roll on ChassisPivot
	const float TargetPitchDeg = FMath::Clamp(-LongitudinalAccelMps2 * 0.045f, -1.2f, 1.2f);
	const float TargetRollDeg = FMath::Clamp(LateralAccelMps2 * 0.04f, -1.4f, 1.4f);
	const float SpeedNorm = FMath::Clamp(CurrentSpeedMps / 88.9f, 0.0f, 1.0f);
	const float MicroBumpCm = SpeedNorm * (0.28f * FMath::Sin(CurrentTrackDistM * 0.85f) + 0.14f * FMath::Sin(CurrentTrackDistM * 2.13f));
	const float AeroSquatCm = -1.1f * SpeedNorm * SpeedNorm;
	const float TargetHeaveCm = AeroSquatCm + MicroBumpCm;

	const float InterpAlpha = (DeltaTime > 0.0f) ? FMath::Clamp(DeltaTime * 14.0f, 0.0f, 1.0f) : 1.0f;
	SmoothedPitchDeg = FMath::Lerp(SmoothedPitchDeg, TargetPitchDeg, InterpAlpha);
	SmoothedRollDeg = FMath::Lerp(SmoothedRollDeg, TargetRollDeg, InterpAlpha);
	SmoothedHeaveCm = FMath::Lerp(SmoothedHeaveCm, TargetHeaveCm, InterpAlpha);

	if (ChassisPivot)
	{
		ChassisPivot->SetRelativeLocation(FVector(0.0f, 0.0f, SmoothedHeaveCm));
		ChassisPivot->SetRelativeRotation(FRotator(SmoothedPitchDeg, 0.0f, SmoothedRollDeg));
	}
}
