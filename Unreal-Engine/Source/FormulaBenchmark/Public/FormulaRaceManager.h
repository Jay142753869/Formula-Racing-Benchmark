// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FormulaBenchmarkTypes.h"
#include "FormulaRaceManager.generated.h"

class AFormulaCarActor;
class AFormulaTrackManager;

/**
 * Spawns and deterministically simulates 1 / 5 / 10 / 22 AFormulaCarActor instances
 * using SharedAssets/Tracks/circuit_data.json grid slots and Configs/teams_liveries.json.
 * Includes an optional interactive manual-drive mode (disabled during automated benchmarks).
 */
UCLASS(Blueprintable)
class FORMULABENCHMARK_API AFormulaRaceManager : public AActor
{
	GENERATED_BODY()

public:
	AFormulaRaceManager();

	virtual void BeginPlay() override;

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	bool LoadTeamsLiveries(const FString& OptionalOverridePath = TEXT(""));

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	void SetupRace(
		AFormulaTrackManager* InTrackManager,
		EFormulaScenario Scenario,
		int32 DesiredCarCount,
		int32 Seed);

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	void AdvanceSimulation(float DeltaTime);

	void ResetReplay() { SeekReplay(0.0); }
	void SeekReplay(double ElapsedSeconds);

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	void TeleportPackToDistance(float HeroDistM, int32 DesiredCarCount, bool bStaticShowcase = false);

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	void ApplyEnvironmentToAllCars(float Wetness, bool bRainLightsOn);

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	void ApplyQualityToAllCars(EFormulaQualityTier Tier, bool bClearCoatEnabled, bool bMirrorActive);

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	void SetManualDriveEnabled(bool bEnabled) { bManualDriveEnabled = bEnabled; }

	UFUNCTION(BlueprintCallable, Category = "FormulaRace")
	void SetManualInputs(float Throttle, float Brake, float Steer);

	UFUNCTION(BlueprintPure, Category = "FormulaRace")
	AFormulaCarActor* GetHeroCar() const { return Cars.Num() > 0 ? Cars[0] : nullptr; }

	UFUNCTION(BlueprintPure, Category = "FormulaRace")
	int32 GetActiveCarCount() const { return Cars.Num(); }

	UFUNCTION(BlueprintPure, Category = "FormulaRace")
	float GetHeroTrackDistM() const;

	UFUNCTION(BlueprintPure, Category = "FormulaRace")
	float GetHeroSpeedKmh() const;

protected:
	struct FCarSimState
	{
		float DistM = 0.0f;
		float LateralOffsetM = 0.0f;
		float SpeedMps = 0.0f;
	};

	void BuildFallbackLiveries();
	void RebuildCarPool(int32 DesiredCarCount);
	const FFormulaTeamLivery& GetLiveryForTeamId(int32 TeamId) const;
	void BuildReplay();
	void ApplyReplay(double ElapsedSeconds, bool bSkipHero);

	UPROPERTY()
	TObjectPtr<AFormulaTrackManager> TrackManager = nullptr;

	UPROPERTY()
	TArray<TObjectPtr<AFormulaCarActor>> Cars;

	UPROPERTY()
	TArray<FFormulaTeamLivery> Teams;

	TArray<FCarSimState> CarStates;

	EFormulaScenario ActiveScenario = EFormulaScenario::SingleTT;
	bool bStaticShowcaseMode = false;
	bool bLiveriesLoaded = false;
	bool bManualDriveEnabled = false;
	int32 ActiveSeed = 20260101;
	double ElapsedRaceTimeS = 0.0;
	float ReplayStartM = 0.0f;
	double ReplayStepM = 0.0;
	TArray<double> ReplayTimes;
	TArray<double> ReplaySpeeds;

	// Manual drive state (interactive debug only)
	float ManualThrottle = 0.0f;
	float ManualBrake = 0.0f;
	float ManualSteer = 0.0f;
};
