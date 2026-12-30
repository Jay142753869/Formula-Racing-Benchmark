// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaCameraRig.h"
#include "FormulaBenchmarkModule.h"
#include "FormulaCarActor.h"
#include "FormulaCoordUtils.h"
#include "FormulaTrackManager.h"
#include "Camera/CameraComponent.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/World.h"
#include "EngineGlobals.h"
#include "GameFramework/PlayerController.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UnrealClient.h"

namespace
{
	bool ReadJsonVec3(const TSharedPtr<FJsonObject>& Obj, const TCHAR* Key, FVector& OutVec)
	{
		const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
		if (Obj.IsValid() && Obj->TryGetArrayField(Key, Arr) && Arr && Arr->Num() >= 3)
		{
			OutVec.X = (*Arr)[0]->AsNumber();
			OutVec.Y = (*Arr)[1]->AsNumber();
			OutVec.Z = (*Arr)[2]->AsNumber();
			return true;
		}
		return false;
	}
}

AFormulaCameraRig::AFormulaCameraRig()
{
	PrimaryActorTick.bCanEverTick = false;

	RigRoot = CreateDefaultSubobject<USceneComponent>(TEXT("RigRoot"));
	SetRootComponent(RigRoot);

	BenchmarkCamera = CreateDefaultSubobject<UCameraComponent>(TEXT("BenchmarkCamera"));
	BenchmarkCamera->SetupAttachment(RigRoot);
	BenchmarkCamera->bConstrainAspectRatio = false;
	BenchmarkCamera->bUsePawnControlRotation = false;
	BenchmarkCamera->SetFieldOfView(70.93f);
}

void AFormulaCameraRig::BeginPlay()
{
	Super::BeginPlay();
	if (!bProfilesLoaded)
	{
		LoadCameraProfiles();
	}

	// Enforce exact near clipping plane from Configs/cameras.json (0.08m = 8.0 cm)
	GNearClippingPlane = FMath::Max(FFormulaCoordUtils::MetersToCm(NearClipM), 1.0f);
	ActivateAsViewTarget();
}

void AFormulaCameraRig::BuildDefaultProfiles()
{
	Profiles.Reset();
	NearClipM = 0.08f;
	FarClipM = 2500.0f;

	// Exact defaults mirroring Configs/cameras.json
	{
		FFormulaCameraProfile P;
		P.DisplayName = TEXT("T-Cam Onboard");
		P.LocalPositionUE = FFormulaCoordUtils::CanonicalJsonToUE(0.0, 1.08, -0.35);
		P.LocalRotationUE = FFormulaCoordUtils::CanonicalCameraEulerToUE(6.5f, 0.0f, 0.0f);
		P.VerticalFovDeg = 48.0f;
		Profiles.Add(EFormulaCameraMode::TCam, P);
	}
	{
		FFormulaCameraProfile P;
		P.DisplayName = TEXT("Driver Cockpit Eye");
		P.LocalPositionUE = FFormulaCoordUtils::CanonicalJsonToUE(0.0, 0.64, 0.08);
		P.LocalRotationUE = FFormulaCoordUtils::CanonicalCameraEulerToUE(2.0f, 0.0f, 0.0f);
		P.VerticalFovDeg = 54.0f;
		Profiles.Add(EFormulaCameraMode::Cockpit, P);
	}
	{
		FFormulaCameraProfile P;
		P.DisplayName = TEXT("Third-Person Chase");
		P.LocalPositionUE = FFormulaCoordUtils::CanonicalJsonToUE(0.0, 1.55, -5.20);
		P.LocalRotationUE = FFormulaCoordUtils::CanonicalCameraEulerToUE(8.0f, 0.0f, 0.0f);
		P.VerticalFovDeg = 52.0f;
		P.FollowDamping = 0.0f; // Zero damping during automated benchmarks
		Profiles.Add(EFormulaCameraMode::Chase, P);
	}
	{
		FFormulaCameraProfile P;
		P.DisplayName = TEXT("Trackside Broadcast Fixed");
		P.VerticalFovDeg = 28.0f;
		P.Anchors = {
			{ TEXT("cam_start_finish"),  120.0f,  16.0f, 4.2f,    0.0f,  450.0f },
			{ TEXT("cam_highspeed_s"),   920.0f, -18.0f, 5.5f,  450.0f, 1250.0f },
			{ TEXT("cam_hairpin"),      1580.0f,  15.0f, 3.5f, 1250.0f, 1850.0f },
			{ TEXT("cam_pit_exit"),     2050.0f, -16.0f, 6.0f, 1850.0f, 2600.0f }
		};
		Profiles.Add(EFormulaCameraMode::Trackside, P);
	}
	{
		FFormulaCameraProfile P;
		P.DisplayName = TEXT("Grid Car Showcase Orbit");
		P.OrbitRadiusCm = FFormulaCoordUtils::MetersToCm(4.6f);
		P.OrbitHeightCm = FFormulaCoordUtils::MetersToCm(1.15f);
		P.LookTargetOffsetUE = FFormulaCoordUtils::CanonicalJsonToUE(0.0, 0.48, 0.20);
		P.InitialAzimuthDeg = 38.0f;
		P.OrbitSpeedDegPerS = 12.0f;
		P.VerticalFovDeg = 38.0f;
		Profiles.Add(EFormulaCameraMode::Showcase, P);
	}

	bProfilesLoaded = true;
}

bool AFormulaCameraRig::LoadCameraProfiles(const FString& OptionalOverridePath)
{
	BuildDefaultProfiles();

	const FString FilePath = OptionalOverridePath.IsEmpty()
		? FFormulaCoordUtils::ResolveBenchmarkDataFile(TEXT("Configs/cameras.json"))
		: OptionalOverridePath;

	FString RawJson;
	if (!FFileHelper::LoadFileToString(RawJson, *FilePath))
	{
		UE_LOG(LogFormulaBenchmark, Warning,
			TEXT("FormulaCameraRig: Could not read cameras.json at '%s'. Using embedded canonical defaults."),
			*FilePath);
		return false;
	}

	TSharedPtr<FJsonObject> RootObj;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(RawJson);
	if (!FJsonSerializer::Deserialize(Reader, RootObj) || !RootObj.IsValid())
	{
		return false;
	}

	const TSharedPtr<FJsonObject>* ClipObjPtr = nullptr;
	if (RootObj->TryGetObjectField(TEXT("clip_planes_m"), ClipObjPtr) && ClipObjPtr && (*ClipObjPtr).IsValid())
	{
		double Val = 0.0;
		if ((*ClipObjPtr)->TryGetNumberField(TEXT("near"), Val)) NearClipM = static_cast<float>(Val);
		if ((*ClipObjPtr)->TryGetNumberField(TEXT("far"), Val))  FarClipM = static_cast<float>(Val);
	}

	GNearClippingPlane = FMath::Max(FFormulaCoordUtils::MetersToCm(NearClipM), 1.0f);

	const TSharedPtr<FJsonObject>* CamsObjPtr = nullptr;
	if (RootObj->TryGetObjectField(TEXT("cameras"), CamsObjPtr) && CamsObjPtr && (*CamsObjPtr).IsValid())
	{
		const TSharedPtr<FJsonObject>& CamsObj = *CamsObjPtr;
		const TPair<const TCHAR*, EFormulaCameraMode> CamKeys[5] = {
			{ TEXT("tcam"),      EFormulaCameraMode::TCam },
			{ TEXT("cockpit"),   EFormulaCameraMode::Cockpit },
			{ TEXT("chase"),     EFormulaCameraMode::Chase },
			{ TEXT("trackside"), EFormulaCameraMode::Trackside },
			{ TEXT("showcase"),  EFormulaCameraMode::Showcase }
		};

		for (const auto& Pair : CamKeys)
		{
			const TSharedPtr<FJsonObject>* CObjPtr = nullptr;
			if (!CamsObj->TryGetObjectField(Pair.Key, CObjPtr) || !CObjPtr || !(*CObjPtr).IsValid())
			{
				continue;
			}
			const TSharedPtr<FJsonObject>& CObj = *CObjPtr;
			FFormulaCameraProfile& P = Profiles.FindOrAdd(Pair.Value);

			CObj->TryGetStringField(TEXT("display_name"), P.DisplayName);
			double Num = 0.0;
			if (CObj->TryGetNumberField(TEXT("vertical_fov_deg"), Num))      P.VerticalFovDeg = static_cast<float>(Num);
			if (CObj->TryGetNumberField(TEXT("follow_damping"), Num))        P.FollowDamping = static_cast<float>(Num);
			if (CObj->TryGetNumberField(TEXT("orbit_radius_m"), Num))        P.OrbitRadiusCm = FFormulaCoordUtils::MetersToCm(static_cast<float>(Num));
			if (CObj->TryGetNumberField(TEXT("orbit_height_m"), Num))        P.OrbitHeightCm = FFormulaCoordUtils::MetersToCm(static_cast<float>(Num));
			if (CObj->TryGetNumberField(TEXT("initial_azimuth_deg"), Num))   P.InitialAzimuthDeg = static_cast<float>(Num);
			if (CObj->TryGetNumberField(TEXT("orbit_speed_deg_per_s"), Num)) P.OrbitSpeedDegPerS = static_cast<float>(Num);

			FVector TmpVec = FVector::ZeroVector;
			if (ReadJsonVec3(CObj, TEXT("local_position_m"), TmpVec))
			{
				P.LocalPositionUE = FFormulaCoordUtils::CanonicalJsonToUE(TmpVec);
			}
			if (ReadJsonVec3(CObj, TEXT("local_euler_deg"), TmpVec))
			{
				P.LocalRotationUE = FFormulaCoordUtils::CanonicalCameraEulerToUE(
					static_cast<float>(TmpVec.X), static_cast<float>(TmpVec.Y), static_cast<float>(TmpVec.Z));
			}
			if (ReadJsonVec3(CObj, TEXT("look_target_offset_m"), TmpVec))
			{
				P.LookTargetOffsetUE = FFormulaCoordUtils::CanonicalJsonToUE(TmpVec);
			}

			const TArray<TSharedPtr<FJsonValue>>* AnchorsArr = nullptr;
			if (CObj->TryGetArrayField(TEXT("anchors"), AnchorsArr) && AnchorsArr)
			{
				P.Anchors.Reset();
				for (const TSharedPtr<FJsonValue>& AVal : *AnchorsArr)
				{
					const TSharedPtr<FJsonObject>* AObjPtr = nullptr;
					if (!AVal.IsValid() || !AVal->TryGetObject(AObjPtr) || !AObjPtr || !(*AObjPtr).IsValid())
					{
						continue;
					}
					const TSharedPtr<FJsonObject>& AObj = *AObjPtr;
					FFormulaCameraAnchor Anchor;
					AObj->TryGetStringField(TEXT("id"), Anchor.Id);
					if (AObj->TryGetNumberField(TEXT("track_dist_m"), Num))     Anchor.TrackDistM = static_cast<float>(Num);
					if (AObj->TryGetNumberField(TEXT("lateral_offset_m"), Num)) Anchor.LateralOffsetM = static_cast<float>(Num);
					if (AObj->TryGetNumberField(TEXT("height_m"), Num))         Anchor.HeightM = static_cast<float>(Num);
					if (AObj->TryGetNumberField(TEXT("trigger_start_m"), Num))  Anchor.TriggerStartM = static_cast<float>(Num);
					if (AObj->TryGetNumberField(TEXT("trigger_end_m"), Num))    Anchor.TriggerEndM = static_cast<float>(Num);
					P.Anchors.Add(Anchor);
				}
			}
		}
	}

	if (const FFormulaCameraProfile* ShowcaseProfile = Profiles.Find(EFormulaCameraMode::Showcase))
	{
		ShowcaseAzimuthDeg = ShowcaseProfile->InitialAzimuthDeg;
	}

	UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaCameraRig: Loaded camera profiles from '%s' (NearClip=%.2fm)."), *FilePath, NearClipM);
	return true;
}

void AFormulaCameraRig::SetCameraMode(EFormulaCameraMode NewMode)
{
	ActiveCameraMode = NewMode;
	if (NewMode == EFormulaCameraMode::Showcase)
	{
		if (const FFormulaCameraProfile* ShowcaseProfile = Profiles.Find(EFormulaCameraMode::Showcase))
		{
			ShowcaseAzimuthDeg = ShowcaseProfile->InitialAzimuthDeg;
		}
	}
	if (const FFormulaCameraProfile* ActiveProfile = Profiles.Find(ActiveCameraMode))
	{
		ApplyVerticalFov(ActiveProfile->VerticalFovDeg);
	}
}

void AFormulaCameraRig::SetTargetResolution(int32 Width, int32 Height)
{
	if (Width > 0 && Height > 0)
	{
		FallbackWidth = Width;
		FallbackHeight = Height;
	}
}

void AFormulaCameraRig::SetShowcaseOrbitFrozen(bool bFrozen, float OptionalAzimuthDeg)
{
	bFreezeShowcaseOrbit = bFrozen;
	ShowcaseAzimuthDeg = OptionalAzimuthDeg;
}

void AFormulaCameraRig::ActivateAsViewTarget()
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}
	if (APlayerController* PC = World->GetFirstPlayerController())
	{
		PC->SetViewTarget(this);
	}
}

float AFormulaCameraRig::QueryViewportAspectRatio() const
{
	if (GEngine && GEngine->GameViewport && GEngine->GameViewport->Viewport)
	{
		const FIntPoint Size = GEngine->GameViewport->Viewport->GetSizeXY();
		if (Size.X > 0 && Size.Y > 0)
		{
			return static_cast<float>(Size.X) / static_cast<float>(Size.Y);
		}
	}
	return static_cast<float>(FMath::Max(FallbackWidth, 1)) / static_cast<float>(FMath::Max(FallbackHeight, 1));
}

void AFormulaCameraRig::ApplyVerticalFov(float VFovDeg)
{
	ActiveVerticalFovDeg = VFovDeg;
	const float Aspect = QueryViewportAspectRatio();
	ActiveHorizontalFovDeg = FFormulaCoordUtils::ComputeHorizontalFovDeg(VFovDeg, Aspect);

	if (BenchmarkCamera)
	{
		BenchmarkCamera->SetFieldOfView(ActiveHorizontalFovDeg);
	}
}

void AFormulaCameraRig::UpdateCameraRig(AFormulaCarActor* TargetCar, AFormulaTrackManager* TrackManager, float DeltaTime)
{
	if (!TargetCar)
	{
		return;
	}

	const FFormulaCameraProfile* Profile = Profiles.Find(ActiveCameraMode);
	if (!Profile)
	{
		return;
	}

	// Recompute exact HFOV from canonical VFOV and live viewport aspect ratio every tick
	ApplyVerticalFov(Profile->VerticalFovDeg);

	const FTransform CarTransform = TargetCar->GetActorTransform();

	switch (ActiveCameraMode)
	{
	case EFormulaCameraMode::TCam:
	case EFormulaCameraMode::Cockpit:
	case EFormulaCameraMode::Chase:
	{
		// Deterministic zero-damping rigid mount matching cross-engine benchmark protocol
		const FVector WorldPos = CarTransform.TransformPosition(Profile->LocalPositionUE);
		const FQuat WorldRot = CarTransform.GetRotation() * Profile->LocalRotationUE.Quaternion();
		SetActorLocationAndRotation(WorldPos, WorldRot.Rotator(), false, nullptr, ETeleportType::TeleportPhysics);
		break;
	}

	case EFormulaCameraMode::Trackside:
	{
		if (TrackManager && Profile->Anchors.Num() > 0)
		{
			const float CarDistM = TargetCar->GetCurrentTrackDistM();
			const FFormulaCameraAnchor* Selected = &Profile->Anchors[0];
			for (const FFormulaCameraAnchor& Anchor : Profile->Anchors)
			{
				if (CarDistM >= Anchor.TriggerStartM && CarDistM < Anchor.TriggerEndM)
				{
					Selected = &Anchor;
					break;
				}
			}

			const FTransform AnchorTf = TrackManager->ComputeTrackTransform(
				Selected->TrackDistM, Selected->LateralOffsetM, Selected->HeightM);
			const FVector CamPos = AnchorTf.GetLocation();
			const FVector LookTarget = CarTransform.TransformPosition(FVector(0.0f, 0.0f, 55.0f));
			const FRotator LookRot = (LookTarget - CamPos).GetSafeNormal().Rotation();
			SetActorLocationAndRotation(CamPos, LookRot, false, nullptr, ETeleportType::TeleportPhysics);
		}
		break;
	}

	case EFormulaCameraMode::Showcase:
	{
		if (!bFreezeShowcaseOrbit)
		{
			ShowcaseAzimuthDeg = FMath::Fmod(ShowcaseAzimuthDeg + Profile->OrbitSpeedDegPerS * FMath::Max(DeltaTime, 0.0f), 360.0f);
		}

		// Canonical azimuth 0 = +Z forward (UE +X), 90 = +X right (UE +Y)
		const float AzRad = FMath::DegreesToRadians(ShowcaseAzimuthDeg);
		const FVector LocalOrbitPos(
			Profile->OrbitRadiusCm * FMath::Cos(AzRad),
			Profile->OrbitRadiusCm * FMath::Sin(AzRad),
			Profile->OrbitHeightCm);

		const FVector CamPos = CarTransform.TransformPosition(LocalOrbitPos);
		const FVector LookTarget = CarTransform.TransformPosition(Profile->LookTargetOffsetUE);
		const FRotator LookRot = (LookTarget - CamPos).GetSafeNormal().Rotation();
		SetActorLocationAndRotation(CamPos, LookRot, false, nullptr, ETeleportType::TeleportPhysics);
		break;
	}

	default:
		break;
	}
}
