// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FormulaBenchmarkTypes.h"
#include "FormulaCameraRig.generated.h"

class UCameraComponent;
class AFormulaCarActor;
class AFormulaTrackManager;

/**
 * Implements all 5 unified benchmark cameras from Configs/cameras.json:
 *   - tcam      (T-Cam Onboard, VFOV 48 deg)
 *   - cockpit   (Driver Cockpit Eye, VFOV 54 deg)
 *   - chase     (Third-Person Chase, VFOV 52 deg, zero benchmark damping)
 *   - trackside (4 world-anchored broadcast cameras, VFOV 28 deg)
 *   - showcase  (Grid Car Showcase Orbit, VFOV 38 deg)
 *
 * Dynamically converts canonical Vertical FOV (source of truth) to UE5 Horizontal FOV
 * every frame using the active viewport aspect ratio and enforces GNearClippingPlane = 8.0 cm (0.08m).
 */
UCLASS(Blueprintable)
class FORMULABENCHMARK_API AFormulaCameraRig : public AActor
{
	GENERATED_BODY()

public:
	AFormulaCameraRig();

	virtual void BeginPlay() override;

	UFUNCTION(BlueprintCallable, Category = "FormulaCamera")
	bool LoadCameraProfiles(const FString& OptionalOverridePath = TEXT(""));

	UFUNCTION(BlueprintCallable, Category = "FormulaCamera")
	void SetCameraMode(EFormulaCameraMode NewMode);

	UFUNCTION(BlueprintCallable, Category = "FormulaCamera")
	void SetTargetResolution(int32 Width, int32 Height);

	UFUNCTION(BlueprintCallable, Category = "FormulaCamera")
	void SetShowcaseOrbitFrozen(bool bFrozen, float OptionalAzimuthDeg = 38.0f);

	UFUNCTION(BlueprintCallable, Category = "FormulaCamera")
	void ActivateAsViewTarget();

	UFUNCTION(BlueprintCallable, Category = "FormulaCamera")
	void UpdateCameraRig(AFormulaCarActor* TargetCar, AFormulaTrackManager* TrackManager, float DeltaTime);

	UFUNCTION(BlueprintPure, Category = "FormulaCamera")
	EFormulaCameraMode GetCameraMode() const { return ActiveCameraMode; }

	UFUNCTION(BlueprintPure, Category = "FormulaCamera")
	float GetCurrentVerticalFovDeg() const { return ActiveVerticalFovDeg; }

	UFUNCTION(BlueprintPure, Category = "FormulaCamera")
	float GetCurrentHorizontalFovDeg() const { return ActiveHorizontalFovDeg; }

	UFUNCTION(BlueprintPure, Category = "FormulaCamera")
	UCameraComponent* GetCameraComponent() const { return BenchmarkCamera; }

protected:
	void BuildDefaultProfiles();
	float QueryViewportAspectRatio() const;
	void ApplyVerticalFov(float VFovDeg);

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<USceneComponent> RigRoot;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UCameraComponent> BenchmarkCamera;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCamera")
	EFormulaCameraMode ActiveCameraMode = EFormulaCameraMode::TCam;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCamera")
	float ActiveVerticalFovDeg = 48.0f;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCamera")
	float ActiveHorizontalFovDeg = 70.93f;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCamera")
	float NearClipM = 0.08f;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaCamera")
	float FarClipM = 2500.0f;

	TMap<EFormulaCameraMode, FFormulaCameraProfile> Profiles;

	int32 FallbackWidth = 1920;
	int32 FallbackHeight = 1200;
	float ShowcaseAzimuthDeg = 38.0f;
	bool bFreezeShowcaseOrbit = false;
	bool bProfilesLoaded = false;
};
