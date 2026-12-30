// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FormulaBenchmarkTypes.h"
#include "FormulaCarActor.generated.h"

class UStaticMesh;
class UStaticMeshComponent;
class UMaterialInstanceDynamic;
class UFormulaMirrorCaptureComponent;

/**
 * Procedural / StaticMesh-based Formula car actor matching Configs/coordinate_and_asset_spec.json:
 *   - Length 5.40 m, Width 1.90 m, Wheelbase 3.40 m (Front axle +1.70 m, Rear axle -1.70 m)
 *   - Track width 1.56 m (+/-0.78 m), Wheel radius 0.36 m
 *   - Body UStaticMeshComponent (LOD0/1/2), 4 independent wheel UStaticMeshComponents (spinning at v / 0.36m
 *     with front steering hubs), independent steering wheel mesh, dynamic team livery MIDs with Clear Coat
 *     and wetness controls, subtle suspension heave/pitch/roll response, and rear-view mirror capture.
 */
UCLASS(Blueprintable)
class FORMULABENCHMARK_API AFormulaCarActor : public AActor
{
	GENERATED_BODY()

public:
	AFormulaCarActor();

	virtual void BeginPlay() override;
	bool HasBenchmarkMeshes() const;

	UFUNCTION(BlueprintCallable, Category = "FormulaCar")
	void InitializeCar(const FFormulaTeamLivery& Livery, int32 InCarNumber, bool bInIsHeroCar);

	UFUNCTION(BlueprintCallable, Category = "FormulaCar")
	void ApplyTeamLivery(const FFormulaTeamLivery& Livery, int32 InCarNumber);

	UFUNCTION(BlueprintCallable, Category = "FormulaCar")
	void SetClearCoatEnabled(bool bEnabled);

	UFUNCTION(BlueprintCallable, Category = "FormulaCar")
	void SetWetness(float InWetness);

	UFUNCTION(BlueprintCallable, Category = "FormulaCar")
	void SetRainLightActive(bool bActive);

	UFUNCTION(BlueprintCallable, Category = "FormulaCar")
	void ConfigureMirror(EFormulaQualityTier Tier, bool bActive);

	void SetReplayWheelSpin(float AngleDeg) { WheelSpinAngleDeg = AngleDeg; }

	UFUNCTION(BlueprintCallable, Category = "FormulaCar")
	void UpdateCarKinematics(
		const FFormulaTrackSample& TrackSample,
		float LateralOffsetM,
		float SpeedMps,
		float DeltaTime,
		float LongitudinalAccelMps2,
		float LateralAccelMps2);

	UFUNCTION(BlueprintPure, Category = "FormulaCar")
	float GetCurrentSpeedKmh() const { return CurrentSpeedMps * 3.6f; }

	UFUNCTION(BlueprintPure, Category = "FormulaCar")
	float GetCurrentTrackDistM() const { return CurrentTrackDistM; }

	UFUNCTION(BlueprintPure, Category = "FormulaCar")
	int32 GetCarNumber() const { return CarNumber; }

	UFUNCTION(BlueprintPure, Category = "FormulaCar")
	UFormulaMirrorCaptureComponent* GetMirrorCaptureComponent() const { return MirrorCaptureComponent; }

protected:
	void EnsureMeshesLoaded();
	void CreateDynamicMaterialInstances();
	void UpdateMirrorMaterialBinding();

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<USceneComponent> CarRoot;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<USceneComponent> ChassisPivot;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UStaticMeshComponent> BodyMesh;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UStaticMeshComponent> SteeringWheelMesh;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<USceneComponent> FrontLeftSteerHub;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<USceneComponent> FrontRightSteerHub;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UStaticMeshComponent> WheelFrontLeft;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UStaticMeshComponent> WheelFrontRight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UStaticMeshComponent> WheelRearLeft;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UStaticMeshComponent> WheelRearRight;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UFormulaMirrorCaptureComponent> MirrorCaptureComponent;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UMaterialInstanceDynamic>> GlossPaintMIDs;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UMaterialInstanceDynamic>> MattePaintMIDs;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UMaterialInstanceDynamic>> WettableMIDs;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UMaterialInstanceDynamic>> RainLightMIDs;

	UPROPERTY(Transient)
	TObjectPtr<UMaterialInstanceDynamic> MirrorSurfaceMID = nullptr;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCar")
	FFormulaTeamLivery CurrentLivery;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCar")
	int32 CarNumber = 1;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCar")
	bool bIsHeroCar = false;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCar")
	bool bClearCoatEnabled = true;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCar")
	float CurrentWetness = 0.0f;

	float CurrentTrackDistM = 0.0f;
	float CurrentSpeedMps = 0.0f;
	float WheelSpinAngleDeg = 0.0f;
	float SmoothedPitchDeg = 0.0f;
	float SmoothedRollDeg = 0.0f;
	float SmoothedHeaveCm = 0.0f;
	bool bDynamicMaterialsReady = false;
};
