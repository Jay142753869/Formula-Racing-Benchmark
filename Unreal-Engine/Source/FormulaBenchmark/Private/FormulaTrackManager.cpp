// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaTrackManager.h"
#include "FormulaBenchmarkModule.h"
#include "FormulaCoordUtils.h"
#include "Components/PrimitiveComponent.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "EngineUtils.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	bool ParseJsonVec3(const TSharedPtr<FJsonObject>& Obj, const TCHAR* FieldName, FVector& OutCanonical)
	{
		if (!Obj.IsValid())
		{
			return false;
		}
		const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
		if (!Obj->TryGetArrayField(FieldName, Arr) || Arr == nullptr || Arr->Num() < 3)
		{
			return false;
		}
		OutCanonical.X = (*Arr)[0]->AsNumber();
		OutCanonical.Y = (*Arr)[1]->AsNumber();
		OutCanonical.Z = (*Arr)[2]->AsNumber();
		return true;
	}
}

AFormulaTrackManager::AFormulaTrackManager()
{
	PrimaryActorTick.bCanEverTick = false;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("TrackManagerRoot"));
}

void AFormulaTrackManager::BeginPlay()
{
	Super::BeginPlay();
	if (!bCircuitLoaded)
	{
		LoadCircuitData();
	}
	DiscoverTaggedSectorActors();
}

bool AFormulaTrackManager::LoadCircuitData(const FString& OptionalOverridePath)
{
	const FString FilePath = OptionalOverridePath.IsEmpty()
		? FFormulaCoordUtils::ResolveBenchmarkDataFile(TEXT("SharedAssets/Tracks/circuit_data.json"))
		: OptionalOverridePath;

	FString RawJson;
	if (!FFileHelper::LoadFileToString(RawJson, *FilePath))
	{
		UE_LOG(LogFormulaBenchmark, Warning,
			TEXT("FormulaTrackManager: Could not read circuit_data.json at '%s'. Generating fallback procedural circuit."),
			*FilePath);
		BuildFallbackCircuit();
		return false;
	}

	TSharedPtr<FJsonObject> RootObj;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(RawJson);
	if (!FJsonSerializer::Deserialize(Reader, RootObj) || !RootObj.IsValid())
	{
		UE_LOG(LogFormulaBenchmark, Error, TEXT("FormulaTrackManager: Invalid JSON in '%s'. Using fallback circuit."), *FilePath);
		BuildFallbackCircuit();
		return false;
	}

	Sectors.Reset();
	Samples.Reset();
	GridSlots.Reset();
	FloodlightSpecs.Reset();

	RootObj->TryGetStringField(TEXT("name"), CircuitName);
	double NumberVal = 0.0;
	if (RootObj->TryGetNumberField(TEXT("total_length_m"), NumberVal))      TotalLengthM = static_cast<float>(NumberVal);
	if (RootObj->TryGetNumberField(TEXT("main_straight_length_m"), NumberVal)) MainStraightLengthM = static_cast<float>(NumberVal);
	if (RootObj->TryGetNumberField(TEXT("road_width_m"), NumberVal))        RoadWidthM = static_cast<float>(NumberVal);
	int32 IntVal = 6;
	if (RootObj->TryGetNumberField(TEXT("sector_count"), IntVal))           SectorCount = IntVal;

	// Parse sectors (S0..S5)
	const TArray<TSharedPtr<FJsonValue>>* SectorsArr = nullptr;
	if (RootObj->TryGetArrayField(TEXT("sectors"), SectorsArr) && SectorsArr)
	{
		for (const TSharedPtr<FJsonValue>& Val : *SectorsArr)
		{
			const TSharedPtr<FJsonObject>* SecObjPtr = nullptr;
			if (!Val.IsValid() || !Val->TryGetObject(SecObjPtr) || !SecObjPtr || !(*SecObjPtr).IsValid())
			{
				continue;
			}
			const TSharedPtr<FJsonObject>& SecObj = *SecObjPtr;

			FFormulaTrackSector Sec;
			SecObj->TryGetNumberField(TEXT("id"), Sec.Id);
			SecObj->TryGetStringField(TEXT("name"), Sec.Name);
			if (SecObj->TryGetNumberField(TEXT("start_dist_m"), NumberVal)) Sec.StartDistM = static_cast<float>(NumberVal);
			if (SecObj->TryGetNumberField(TEXT("end_dist_m"), NumberVal))   Sec.EndDistM = static_cast<float>(NumberVal);
			SecObj->TryGetStringField(TEXT("asphalt_mesh"), Sec.AsphaltMeshPath);
			SecObj->TryGetStringField(TEXT("kerbs_mesh"), Sec.KerbsMeshPath);
			SecObj->TryGetStringField(TEXT("runoff_mesh"), Sec.RunoffMeshPath);
			SecObj->TryGetStringField(TEXT("barriers_mesh"), Sec.BarriersMeshPath);

			FVector BoundsCanon = FVector::ZeroVector;
			if (ParseJsonVec3(SecObj, TEXT("bounds_center"), BoundsCanon))
			{
				Sec.BoundsCenterUE = FFormulaCoordUtils::CanonicalJsonToUE(BoundsCanon);
			}
			if (SecObj->TryGetNumberField(TEXT("bounds_radius_m"), NumberVal))
			{
				Sec.BoundsRadiusCm = FFormulaCoordUtils::MetersToCm(static_cast<float>(NumberVal));
			}

			Sectors.Add(Sec);
		}
	}

	// Parse spline samples
	const TArray<TSharedPtr<FJsonValue>>* SamplesArr = nullptr;
	if (RootObj->TryGetArrayField(TEXT("samples"), SamplesArr) && SamplesArr)
	{
		Samples.Reserve(SamplesArr->Num());
		for (const TSharedPtr<FJsonValue>& Val : *SamplesArr)
		{
			const TSharedPtr<FJsonObject>* SObjPtr = nullptr;
			if (!Val.IsValid() || !Val->TryGetObject(SObjPtr) || !SObjPtr || !(*SObjPtr).IsValid())
			{
				continue;
			}
			const TSharedPtr<FJsonObject>& SObj = *SObjPtr;

			FFormulaTrackSample Sample;
			if (SObj->TryGetNumberField(TEXT("dist_m"), NumberVal))           Sample.DistM = static_cast<float>(NumberVal);
			if (SObj->TryGetNumberField(TEXT("width_m"), NumberVal))          Sample.WidthM = static_cast<float>(NumberVal);
			if (SObj->TryGetNumberField(TEXT("banking_deg"), NumberVal))      Sample.BankingDeg = static_cast<float>(NumberVal);
			if (SObj->TryGetNumberField(TEXT("curvature"), NumberVal))        Sample.Curvature = static_cast<float>(NumberVal);
			if (SObj->TryGetNumberField(TEXT("raceline_offset_m"), NumberVal)) Sample.RacelineOffsetM = static_cast<float>(NumberVal);
			if (SObj->TryGetNumberField(TEXT("target_speed_kmh"), NumberVal)) Sample.TargetSpeedKmh = static_cast<float>(NumberVal);
			if (SObj->TryGetNumberField(TEXT("steer_angle_deg"), NumberVal))  Sample.SteerAngleDeg = static_cast<float>(NumberVal);
			SObj->TryGetNumberField(TEXT("sector_id"), Sample.SectorId);

			FVector CanonVec = FVector::ZeroVector;
			if (ParseJsonVec3(SObj, TEXT("pos"), CanonVec))
			{
				Sample.PositionUE = FFormulaCoordUtils::CanonicalJsonToUE(CanonVec);
			}
			if (ParseJsonVec3(SObj, TEXT("tangent"), CanonVec))
			{
				Sample.TangentUE = FFormulaCoordUtils::CanonicalJsonDirToUE(CanonVec.X, CanonVec.Y, CanonVec.Z);
			}
			if (ParseJsonVec3(SObj, TEXT("normal"), CanonVec))
			{
				Sample.NormalUE = FFormulaCoordUtils::CanonicalJsonDirToUE(CanonVec.X, CanonVec.Y, CanonVec.Z);
			}
			if (ParseJsonVec3(SObj, TEXT("right"), CanonVec))
			{
				Sample.RightUE = FFormulaCoordUtils::CanonicalJsonDirToUE(CanonVec.X, CanonVec.Y, CanonVec.Z);
			}
			else
			{
				Sample.RightUE = FVector::CrossProduct(Sample.NormalUE, Sample.TangentUE).GetSafeNormal();
			}

			Samples.Add(Sample);
		}
	}

	// Parse grid slots
	const TArray<TSharedPtr<FJsonValue>>* GridArr = nullptr;
	if (RootObj->TryGetArrayField(TEXT("grid_slots"), GridArr) && GridArr)
	{
		GridSlots.Reserve(GridArr->Num());
		for (const TSharedPtr<FJsonValue>& Val : *GridArr)
		{
			const TSharedPtr<FJsonObject>* GObjPtr = nullptr;
			if (!Val.IsValid() || !Val->TryGetObject(GObjPtr) || !GObjPtr || !(*GObjPtr).IsValid())
			{
				continue;
			}
			const TSharedPtr<FJsonObject>& GObj = *GObjPtr;

			FFormulaGridSlot Slot;
			GObj->TryGetNumberField(TEXT("slot_idx"), Slot.SlotIdx);
			if (GObj->TryGetNumberField(TEXT("dist_m"), NumberVal))           Slot.DistM = static_cast<float>(NumberVal);
			if (GObj->TryGetNumberField(TEXT("lateral_offset_m"), NumberVal)) Slot.LateralOffsetM = static_cast<float>(NumberVal);
			GObj->TryGetNumberField(TEXT("team_id"), Slot.TeamId);
			GObj->TryGetNumberField(TEXT("car_number"), Slot.CarNumber);
			GridSlots.Add(Slot);
		}
	}

	// Parse floodlight prop metadata (optional runtime reference for night race verification)
	const TSharedPtr<FJsonObject>* PropsObjPtr = nullptr;
	if (RootObj->TryGetObjectField(TEXT("props"), PropsObjPtr) && PropsObjPtr && (*PropsObjPtr).IsValid())
	{
		const TArray<TSharedPtr<FJsonValue>>* FloodArr = nullptr;
		if ((*PropsObjPtr)->TryGetArrayField(TEXT("floodlights"), FloodArr) && FloodArr)
		{
			for (const TSharedPtr<FJsonValue>& Val : *FloodArr)
			{
				const TSharedPtr<FJsonObject>* FObjPtr = nullptr;
				if (!Val.IsValid() || !Val->TryGetObject(FObjPtr) || !FObjPtr || !(*FObjPtr).IsValid())
				{
					continue;
				}
				const TSharedPtr<FJsonObject>& FObj = *FObjPtr;
				FFormulaTrackPropSpec Spec;
				Spec.Category = TEXT("floodlights");
				FObj->TryGetStringField(TEXT("mesh"), Spec.MeshPath);
				if (FObj->TryGetNumberField(TEXT("yaw_deg"), NumberVal)) Spec.YawDeg = static_cast<float>(NumberVal);
				FObj->TryGetNumberField(TEXT("sector_id"), Spec.SectorId);

				FVector CanonVec = FVector::ZeroVector;
				if (ParseJsonVec3(FObj, TEXT("pos"), CanonVec))
				{
					Spec.PositionUE = FFormulaCoordUtils::CanonicalJsonToUE(CanonVec);
				}
				if (ParseJsonVec3(FObj, TEXT("light_pos"), CanonVec))
				{
					Spec.LightPosUE = FFormulaCoordUtils::CanonicalJsonToUE(CanonVec);
				}
				if (ParseJsonVec3(FObj, TEXT("light_dir"), CanonVec))
				{
					Spec.LightDirUE = FFormulaCoordUtils::CanonicalJsonDirToUE(CanonVec.X, CanonVec.Y, CanonVec.Z);
				}
				FloodlightSpecs.Add(Spec);
			}
		}
	}

	if (Samples.Num() < 2)
	{
		UE_LOG(LogFormulaBenchmark, Warning, TEXT("FormulaTrackManager: circuit_data.json had <2 samples; building fallback circuit."));
		BuildFallbackCircuit();
		return false;
	}

	// Ensure samples are sorted ascending by DistM
	Samples.Sort([](const FFormulaTrackSample& A, const FFormulaTrackSample& B)
	{
		return A.DistM < B.DistM;
	});

	bCircuitLoaded = true;
	bCircuitLoadedFromFile = true;
	UE_LOG(LogFormulaBenchmark, Log,
		TEXT("FormulaTrackManager: Loaded '%s' (Length=%.1fm, Sectors=%d, Samples=%d, GridSlots=%d, Floodlights=%d) from '%s'."),
		*CircuitName, TotalLengthM, Sectors.Num(), Samples.Num(), GridSlots.Num(), FloodlightSpecs.Num(), *FilePath);

	return true;
}

bool AFormulaTrackManager::HasBenchmarkCircuit() const
{
	if (!bCircuitLoadedFromFile || CircuitName != TEXT("Apex Sovereign Circuit") ||
		TotalLengthM != 2250.0f || Sectors.Num() != 6 || Samples.Num() != 1125 || GridSlots.Num() != 22)
	{
		return false;
	}
	for (int32 i = 0; i < Samples.Num(); ++i)
	{
		const FFormulaTrackSample& S = Samples[i];
		if (S.DistM != 2.0f * i || !(S.TargetSpeedKmh >= 3.6f) || !(S.WidthM > 0.0f) ||
			!(FVector::CrossProduct(S.NormalUE, S.TangentUE).SizeSquared() > 0.9))
		{
			return false;
		}
	}
	return true;
}

void AFormulaTrackManager::BuildFallbackCircuit()
{
	bCircuitLoadedFromFile = false;
	CircuitName = TEXT("Apex Sovereign Circuit (Fallback Oval)");
	TotalLengthM = 2250.0f;
	MainStraightLengthM = 680.0f;
	RoadWidthM = 13.0f;
	SectorCount = 6;

	Sectors.Reset();
	for (int32 i = 0; i < SectorCount; ++i)
	{
		FFormulaTrackSector Sec;
		Sec.Id = i;
		Sec.Name = FString::Printf(TEXT("S%d_Fallback"), i);
		Sec.StartDistM = (TotalLengthM / SectorCount) * i;
		Sec.EndDistM = (TotalLengthM / SectorCount) * (i + 1);
		Sectors.Add(Sec);
	}

	Samples.Reset();
	const int32 NumSamples = 1125;
	const float SemiMajorX = 460.0f; // meters (UE X)
	const float SemiMinorY = 230.0f; // meters (UE Y)
	for (int32 i = 0; i < NumSamples; ++i)
	{
		const float Frac = static_cast<float>(i) / static_cast<float>(NumSamples);
		const float Theta = Frac * 2.0f * PI;
		const float Xm = SemiMajorX * FMath::Cos(Theta);
		const float Ym = SemiMinorY * FMath::Sin(Theta);
		const float Zm = 4.0f * FMath::Sin(Theta * 2.0f);

		const float dX = -SemiMajorX * FMath::Sin(Theta);
		const float dY = SemiMinorY * FMath::Cos(Theta);
		const float dZ = 8.0f * FMath::Cos(Theta * 2.0f);

		FFormulaTrackSample S;
		S.DistM = Frac * TotalLengthM;
		S.PositionUE = FVector(Xm * 100.0f, Ym * 100.0f, Zm * 100.0f);
		S.TangentUE = FVector(dX, dY, dZ).GetSafeNormal();
		S.NormalUE = FVector::UpVector;
		S.RightUE = FVector::CrossProduct(S.NormalUE, S.TangentUE).GetSafeNormal();
		S.NormalUE = FVector::CrossProduct(S.TangentUE, S.RightUE).GetSafeNormal();
		S.WidthM = RoadWidthM;
		S.TargetSpeedKmh = FMath::Lerp(140.0f, 320.0f, FMath::Square(FMath::Abs(FMath::Sin(Theta))));
		S.SteerAngleDeg = FMath::Clamp(8.0f * FMath::Cos(Theta), -20.0f, 20.0f);
		S.SectorId = FMath::Clamp(static_cast<int32>(Frac * SectorCount), 0, SectorCount - 1);
		Samples.Add(S);
	}

	GridSlots.Reset();
	for (int32 SlotIdx = 0; SlotIdx < 22; ++SlotIdx)
	{
		FFormulaGridSlot Slot;
		Slot.SlotIdx = SlotIdx;
		Slot.DistM = WrapDistanceM(30.0f - static_cast<float>(SlotIdx) * 8.0f);
		Slot.LateralOffsetM = (SlotIdx % 2 == 0) ? -2.2f : 2.2f;
		Slot.TeamId = (SlotIdx / 2) + 1;
		Slot.CarNumber = SlotIdx + 1;
		GridSlots.Add(Slot);
	}

	bCircuitLoaded = true;
}

void AFormulaTrackManager::DiscoverTaggedSectorActors()
{
	SectorActorBindings.Reset();
	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	for (TActorIterator<AActor> It(World); It; ++It)
	{
		AActor* Actor = *It;
		if (!Actor || Actor == this)
		{
			continue;
		}

		for (const FName& Tag : Actor->Tags)
		{
			const FString TagStr = Tag.ToString();
			if (TagStr.StartsWith(TEXT("SectorProp_")))
			{
				const int32 SecId = FCString::Atoi(*TagStr.RightChop(11));
				RegisterSectorActor(SecId, Actor, true);
			}
			else if (TagStr.StartsWith(TEXT("Sector_")))
			{
				const int32 SecId = FCString::Atoi(*TagStr.RightChop(7));
				RegisterSectorActor(SecId, Actor, false);
			}
		}
	}

	UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaTrackManager: Discovered %d tagged sector actors across %d sectors."),
		SectorActorBindings.Num(), Sectors.Num());
}

void AFormulaTrackManager::RegisterSectorActor(int32 SectorId, AActor* SectorActor, bool bIsMinorProp)
{
	if (!SectorActor)
	{
		return;
	}
	FSectorActorBinding Binding;
	Binding.Actor = SectorActor;
	Binding.SectorId = SectorId;
	Binding.bIsMinorProp = bIsMinorProp;
	SectorActorBindings.Add(Binding);
}

void AFormulaTrackManager::SetMileageCullingEnabled(bool bEnabled)
{
	bEnableMileageCulling = bEnabled;
	if (!bEnableMileageCulling)
	{
		for (const FSectorActorBinding& Binding : SectorActorBindings)
		{
			if (AActor* Actor = Binding.Actor.Get())
			{
				SetActorGroupStreamingState(Actor, true, true);
			}
		}
	}
}

float AFormulaTrackManager::WrapDistanceM(float DistM) const
{
	if (TotalLengthM <= KINDA_SMALL_NUMBER)
	{
		return 0.0f;
	}
	float Wrapped = FMath::Fmod(DistM, TotalLengthM);
	if (Wrapped < 0.0f)
	{
		Wrapped += TotalLengthM;
	}
	return Wrapped;
}

float AFormulaTrackManager::ComputeSignedWrappedDeltaM(float FromDistM, float ToDistM) const
{
	if (TotalLengthM <= KINDA_SMALL_NUMBER)
	{
		return 0.0f;
	}
	float Delta = WrapDistanceM(ToDistM) - WrapDistanceM(FromDistM);
	const float HalfLen = TotalLengthM * 0.5f;
	if (Delta > HalfLen)
	{
		Delta -= TotalLengthM;
	}
	else if (Delta < -HalfLen)
	{
		Delta += TotalLengthM;
	}
	return Delta;
}

void AFormulaTrackManager::UpdateSectorStreaming(float LeadCarDistM)
{
	if (!bEnableMileageCulling || Sectors.Num() == 0 || SectorActorBindings.Num() == 0)
	{
		return;
	}

	const float WrappedLead = WrapDistanceM(LeadCarDistM);

	// Precompute per-sector visibility and shadow status from wrapped circuit mileage
	TMap<int32, TPair<bool, bool>> SectorStates; // SectorId -> (bPropVisible, bPropDynamicShadow)
	for (const FFormulaTrackSector& Sec : Sectors)
	{
		const float MidDist = 0.5f * (Sec.StartDistM + Sec.EndDistM);
		const float HalfSpan = 0.5f * FMath::Max(Sec.EndDistM - Sec.StartDistM, 1.0f);
		const float CenterDelta = ComputeSignedWrappedDeltaM(WrappedLead, MidDist);

		// Compute closest signed mileage distance from lead car to sector interval
		float EdgeDelta = 0.0f;
		if (CenterDelta > HalfSpan)
		{
			EdgeDelta = CenterDelta - HalfSpan;
		}
		else if (CenterDelta < -HalfSpan)
		{
			EdgeDelta = CenterDelta + HalfSpan;
		}

		const bool bInActiveWindow = (EdgeDelta >= -ActiveBehindWindowM) && (EdgeDelta <= ActiveAheadWindowM);
		const bool bInHorizonWindow = (EdgeDelta >= -HorizonBehindWindowM) && (EdgeDelta <= HorizonAheadWindowM);

		SectorStates.Add(Sec.Id, TPair<bool, bool>(bInHorizonWindow, bInActiveWindow));
	}

	for (const FSectorActorBinding& Binding : SectorActorBindings)
	{
		AActor* Actor = Binding.Actor.Get();
		if (!Actor)
		{
			continue;
		}

		const TPair<bool, bool>* StatePtr = SectorStates.Find(Binding.SectorId);
		if (!StatePtr)
		{
			continue;
		}

		// Primary track geometry remains visible to preserve silhouette and mirrors;
		// minor sector props use mileage culling & shadow culling beyond active window.
		const bool bVisible = Binding.bIsMinorProp ? StatePtr->Key : true;
		const bool bCastShadow = StatePtr->Value;
		SetActorGroupStreamingState(Actor, bVisible, bCastShadow);
	}
}

void AFormulaTrackManager::SetActorGroupStreamingState(AActor* Actor, bool bVisible, bool bCastDynamicShadow) const
{
	if (!Actor)
	{
		return;
	}

	const bool bShouldHide = !bVisible;
	if (Actor->IsHidden() != bShouldHide)
	{
		Actor->SetActorHiddenInGame(bShouldHide);
	}

	TInlineComponentArray<UPrimitiveComponent*> PrimComps(Actor);
	for (UPrimitiveComponent* Comp : PrimComps)
	{
		if (Comp && Comp->CastShadow != bCastDynamicShadow)
		{
			Comp->SetCastShadow(bCastDynamicShadow);
		}
	}
}

FFormulaTrackSample AFormulaTrackManager::SampleTrackAtDistance(float DistM) const
{
	if (Samples.Num() == 0)
	{
		return FFormulaTrackSample();
	}
	if (Samples.Num() == 1)
	{
		return Samples[0];
	}

	const float Wrapped = WrapDistanceM(DistM);
	const int32 Num = Samples.Num();

	// Binary search for highest index with Samples[Idx].DistM <= Wrapped
	int32 Low = 0;
	int32 High = Num - 1;
	while (Low < High)
	{
		const int32 Mid = (Low + High + 1) >> 1;
		if (Samples[Mid].DistM <= Wrapped)
		{
			Low = Mid;
		}
		else
		{
			High = Mid - 1;
		}
	}

	const int32 Idx0 = Low;
	const int32 Idx1 = (Idx0 + 1) % Num;
	const FFormulaTrackSample& A = Samples[Idx0];
	const FFormulaTrackSample& B = Samples[Idx1];

	float SegmentLen = (Idx1 == 0) ? (TotalLengthM - A.DistM + B.DistM) : (B.DistM - A.DistM);
	SegmentLen = FMath::Max(SegmentLen, KINDA_SMALL_NUMBER);

	float LocalOffset = Wrapped - A.DistM;
	if (LocalOffset < 0.0f)
	{
		LocalOffset += TotalLengthM;
	}
	const float Alpha = FMath::Clamp(LocalOffset / SegmentLen, 0.0f, 1.0f);

	FFormulaTrackSample Out;
	Out.DistM = Wrapped;
	Out.PositionUE = FMath::Lerp(A.PositionUE, B.PositionUE, Alpha);
	Out.TangentUE = FMath::Lerp(A.TangentUE, B.TangentUE, Alpha).GetSafeNormal();
	Out.NormalUE = FMath::Lerp(A.NormalUE, B.NormalUE, Alpha).GetSafeNormal();
	Out.RightUE = FVector::CrossProduct(Out.NormalUE, Out.TangentUE).GetSafeNormal();
	if (Out.RightUE.IsNearlyZero())
	{
		Out.RightUE = FVector::RightVector;
	}
	Out.NormalUE = FVector::CrossProduct(Out.TangentUE, Out.RightUE).GetSafeNormal();
	Out.WidthM = FMath::Lerp(A.WidthM, B.WidthM, Alpha);
	Out.BankingDeg = FMath::Lerp(A.BankingDeg, B.BankingDeg, Alpha);
	Out.Curvature = FMath::Lerp(A.Curvature, B.Curvature, Alpha);
	Out.RacelineOffsetM = FMath::Lerp(A.RacelineOffsetM, B.RacelineOffsetM, Alpha);
	Out.TargetSpeedKmh = FMath::Lerp(A.TargetSpeedKmh, B.TargetSpeedKmh, Alpha);
	Out.SteerAngleDeg = FMath::Lerp(A.SteerAngleDeg, B.SteerAngleDeg, Alpha);
	Out.SectorId = A.SectorId;

	return Out;
}

FTransform AFormulaTrackManager::ComputeTrackTransform(float DistM, float LateralOffsetM, float HeightOffsetM) const
{
	const FFormulaTrackSample Sample = SampleTrackAtDistance(DistM);
	const FVector WorldPos = Sample.PositionUE
		+ Sample.RightUE * FFormulaCoordUtils::MetersToCm(LateralOffsetM)
		+ Sample.NormalUE * FFormulaCoordUtils::MetersToCm(HeightOffsetM);
	const FRotator WorldRot = FFormulaCoordUtils::BuildTrackBasisRotatorUE(Sample.TangentUE, Sample.NormalUE);
	return FTransform(WorldRot, WorldPos, FVector::OneVector);
}
