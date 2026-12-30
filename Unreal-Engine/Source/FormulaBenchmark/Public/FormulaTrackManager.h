// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FormulaBenchmarkTypes.h"
#include "FormulaTrackManager.generated.h"

/**
 * Loads SharedAssets/Tracks/circuit_data.json, interpolates exact track spline kinematics
 * at any circuit mileage DistM, provides grid slots, and manages the 6 track sectors (S0..S5)
 * for mileage-based visibility/shadow/LOD streaming optimizations.
 */
UCLASS(Blueprintable)
class FORMULABENCHMARK_API AFormulaTrackManager : public AActor
{
	GENERATED_BODY()

public:
	AFormulaTrackManager();

	virtual void BeginPlay() override;

	UFUNCTION(BlueprintCallable, Category = "FormulaTrack")
	bool LoadCircuitData(const FString& OptionalOverridePath = TEXT(""));

	UFUNCTION(BlueprintCallable, Category = "FormulaTrack")
	void DiscoverTaggedSectorActors();

	UFUNCTION(BlueprintCallable, Category = "FormulaTrack")
	void RegisterSectorActor(int32 SectorId, AActor* SectorActor, bool bIsMinorProp = false);

	UFUNCTION(BlueprintCallable, Category = "FormulaTrack")
	void UpdateSectorStreaming(float LeadCarDistM);

	UFUNCTION(BlueprintCallable, Category = "FormulaTrack")
	void SetMileageCullingEnabled(bool bEnabled);

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	float WrapDistanceM(float DistM) const;

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	FFormulaTrackSample SampleTrackAtDistance(float DistM) const;

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	FTransform ComputeTrackTransform(float DistM, float LateralOffsetM = 0.0f, float HeightOffsetM = 0.0f) const;

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	float GetTotalLengthM() const { return TotalLengthM; }

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	float GetRoadWidthM() const { return RoadWidthM; }

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	const TArray<FFormulaTrackSector>& GetSectors() const { return Sectors; }

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	const TArray<FFormulaGridSlot>& GetGridSlots() const { return GridSlots; }

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	const TArray<FFormulaTrackPropSpec>& GetFloodlightSpecs() const { return FloodlightSpecs; }

	UFUNCTION(BlueprintPure, Category = "FormulaTrack")
	bool IsCircuitLoaded() const { return bCircuitLoaded; }

	bool HasBenchmarkCircuit() const;

protected:
	void BuildFallbackCircuit();
	float ComputeSignedWrappedDeltaM(float FromDistM, float ToDistM) const;
	void SetActorGroupStreamingState(AActor* Actor, bool bVisible, bool bCastDynamicShadow) const;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaTrack")
	FString CircuitName = TEXT("Apex Sovereign Circuit");

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaTrack")
	float TotalLengthM = 2250.0f;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaTrack")
	float MainStraightLengthM = 680.0f;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaTrack")
	float RoadWidthM = 13.0f;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaTrack")
	int32 SectorCount = 6;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaTrack")
	bool bCircuitLoaded = false;

	bool bCircuitLoadedFromFile = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FormulaTrack|Optimization")
	bool bEnableMileageCulling = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FormulaTrack|Optimization")
	float ActiveAheadWindowM = 700.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FormulaTrack|Optimization")
	float ActiveBehindWindowM = 180.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FormulaTrack|Optimization")
	float HorizonAheadWindowM = 1250.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FormulaTrack|Optimization")
	float HorizonBehindWindowM = 380.0f;

	UPROPERTY()
	TArray<FFormulaTrackSector> Sectors;

	UPROPERTY()
	TArray<FFormulaTrackSample> Samples;

	UPROPERTY()
	TArray<FFormulaGridSlot> GridSlots;

	UPROPERTY()
	TArray<FFormulaTrackPropSpec> FloodlightSpecs;

	struct FSectorActorBinding
	{
		TWeakObjectPtr<AActor> Actor;
		int32 SectorId = 0;
		bool bIsMinorProp = false;
	};

	TArray<FSectorActorBinding> SectorActorBindings;
};
