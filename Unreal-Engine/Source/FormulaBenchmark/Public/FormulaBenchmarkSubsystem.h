// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "Tickable.h"
#include "FormulaBenchmarkTypes.h"
#include "FormulaBenchmarkSubsystem.generated.h"

class AFormulaTrackManager;
class AFormulaRaceManager;
class AFormulaCameraRig;
class AFormulaEnvironmentManager;

/**
 * Automated benchmark, CVar ablation, deterministic 10-shot screenshot, and
 * per-frame telemetry capture subsystem for Unreal Engine 5 (5.5 / 5.6 / 5.7).
 *
 * Implements 100% of the unified CLI contract from Configs/benchmark_matrix.json,
 * all 4 quality tiers from Configs/quality_tiers.json, and all 8 UE5 ablations
 * from Configs/ablation_matrix.json.
 */
UCLASS()
class FORMULABENCHMARK_API UFormulaBenchmarkSubsystem : public UGameInstanceSubsystem, public FTickableGameObject
{
	GENERATED_BODY()

public:
	// USubsystem interface
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;

	// FTickableGameObject interface
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;
	virtual bool IsTickable() const override;
	virtual bool IsTickableInEditor() const override { return false; }
	virtual UWorld* GetTickableGameObjectWorld() const override;

	/** Called by AFormulaBenchmarkGameMode::StartPlay() when FormulaCircuit begins play. */
	void NotifyWorldStarted(UWorld* World);

	UFUNCTION(BlueprintPure, Category = "FormulaBenchmark")
	const FFormulaBenchmarkConfig& GetBenchmarkConfig() const { return Config; }

	UFUNCTION(BlueprintCallable, Category = "FormulaBenchmark")
	void CycleCameraInteractive();

	UFUNCTION(BlueprintCallable, Category = "FormulaBenchmark")
	void CycleWeatherInteractive();

	void SetCameraInteractive(EFormulaCameraMode NewMode);
	void SetWeatherInteractive(EFormulaWeatherPreset NewPreset);
	void SetQualityInteractive(EFormulaQualityTier NewTier);
	void CycleCarCountInteractive();
	void ToggleManualDriveInteractive();

	bool IsInteractiveHudVisible() const { return Phase == EBenchmarkPhase::InteractiveFreeRun && bInteractiveHudVisible; }
	void GetInteractiveHudLines(TArray<FString>& OutLines) const;

protected:
	enum class EBenchmarkPhase : uint8
	{
		WaitingForWorld,
		Warmup,
		Capture,
		ScreenshotPrepare,
		ScreenshotSettle,
		ScreenshotFlush,
		Finalizing,
		Completed,
		InteractiveFreeRun
	};

	void ParseBenchmarkCommandLine(const FString& CmdLine);
	void ApplyWindowAndResolutionSettings();
	void ApplyQualityTierAndAblationCVars();
	void DiscoverOrSpawnWorldManagers(UWorld* World);
	void LoadScreenshotPlan();
	void BuildDefaultScreenshotPlan();

	void ExecuteSyntheticCpuSimLoad();
	void PollInteractiveInput();
	void RecordFrameTelemetry(float DeltaTime);
	void AdvanceScreenshotPipeline();
	bool FinalizeAndWriteOutputs();
	bool WriteTelemetryCsv(const FString& FilePath) const;
	bool WriteRunSummaryJson(const FString& FilePath) const;
	bool WriteRuntimeLog(const FString& FilePath) const;

	void SetCVarInt(const TCHAR* Name, int32 Value);
	void SetCVarFloat(const TCHAR* Name, float Value);

	UPROPERTY()
	FFormulaBenchmarkConfig Config;

	TWeakObjectPtr<UWorld> ActiveWorld;

	UPROPERTY(Transient)
	TObjectPtr<AFormulaTrackManager> TrackManager = nullptr;

	UPROPERTY(Transient)
	TObjectPtr<AFormulaRaceManager> RaceManager = nullptr;

	UPROPERTY(Transient)
	TObjectPtr<AFormulaCameraRig> CameraRig = nullptr;

	UPROPERTY(Transient)
	TObjectPtr<AFormulaEnvironmentManager> EnvironmentManager = nullptr;

	TArray<FFormulaFrameTelemetry> TelemetryFrames;
	TArray<FFormulaScreenshotShot> ScreenshotPlan;
	TArray<FString> CapturedScreenshotFiles;

	EBenchmarkPhase Phase = EBenchmarkPhase::WaitingForWorld;
	bool bWorldReady = false;
	bool bShouldAutoExit = false;
	bool bInteractiveHudVisible = true;
	bool bInteractiveManualDrive = false;
	bool bForceWindowedMode = false;

	double SubsystemInitWallTimeS = 0.0;
	double SceneLoadTimeS = 0.0;
	double WarmupElapsedS = 0.0;
	double CaptureElapsedS = 0.0;
	uint64 ReadyQpc = 0, StartQpc = 0, EndQpc = 0;
	int32 CapturedFrameCounter = 0;

	int32 CurrentShotIndex = 0;
	int32 ShotFrameCountdown = 0;
	FString PendingScreenshotPath;

	// Effective rendering feature flags (logged verbatim to run_summary.json)
	bool bEffectiveNanite = false;
	bool bEffectiveVSM = false;
	bool bEffectiveLumenGI = false;
	bool bEffectiveLumenRefl = false;
	bool bEffectiveHWRT = false;
	bool bEffectiveVolClouds = false;
	bool bEffectiveVolFog = false;
	bool bEffectiveClearCoat = true;

	// Volatile sink preventing dead-code elimination of synthetic CPU benchmark load
	volatile double CpuSimWorkloadSink = 0.0;
};
