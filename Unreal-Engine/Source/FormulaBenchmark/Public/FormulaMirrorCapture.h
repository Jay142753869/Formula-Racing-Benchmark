// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "Components/SceneCaptureComponent2D.h"
#include "FormulaBenchmarkTypes.h"
#include "FormulaMirrorCapture.generated.h"

class UTextureRenderTarget2D;

/**
 * Rear-view mirror USceneCaptureComponent2D with quality-tier configurable
 * RenderTarget resolution (256 / 384 / 512) and throttled refresh rate (20 / 30 / 60 Hz)
 * matching Configs/quality_tiers.json.
 *
 * Uses bCaptureEveryFrame = false and explicitly invokes CaptureScene() on an accumulator
 * so mirror rendering overhead stays tightly bounded and cross-engine aligned.
 */
UCLASS(ClassGroup = (FormulaBenchmark), meta = (BlueprintSpawnableComponent))
class FORMULABENCHMARK_API UFormulaMirrorCaptureComponent : public USceneCaptureComponent2D
{
	GENERATED_BODY()

public:
	UFormulaMirrorCaptureComponent();

	virtual void BeginPlay() override;
	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

	UFUNCTION(BlueprintCallable, Category = "FormulaMirror")
	void ConfigureForQualityTier(EFormulaQualityTier Tier);

	UFUNCTION(BlueprintCallable, Category = "FormulaMirror")
	void ConfigureCustom(int32 ResolutionPx, float RefreshHz);

	UFUNCTION(BlueprintCallable, Category = "FormulaMirror")
	void SetMirrorActive(bool bInActive);

	UFUNCTION(BlueprintPure, Category = "FormulaMirror")
	UTextureRenderTarget2D* GetMirrorRenderTarget() const { return MirrorRenderTarget; }

	UFUNCTION(BlueprintPure, Category = "FormulaMirror")
	int32 GetCurrentResolution() const { return CurrentResolutionPx; }

	UFUNCTION(BlueprintPure, Category = "FormulaMirror")
	float GetCurrentRefreshHz() const { return CurrentRefreshHz; }

	static void GetTierMirrorSettings(EFormulaQualityTier Tier, int32& OutResolutionPx, float& OutRefreshHz);

protected:
	void AllocateOrResizeRenderTarget(int32 ResolutionPx);
	void ApplyMirrorShowFlags();

	UPROPERTY(Transient)
	TObjectPtr<UTextureRenderTarget2D> MirrorRenderTarget = nullptr;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaMirror")
	int32 CurrentResolutionPx = 384;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaMirror")
	float CurrentRefreshHz = 30.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FormulaMirror")
	bool bMirrorActive = false;

	float CaptureAccumulatorS = 0.0f;
};
