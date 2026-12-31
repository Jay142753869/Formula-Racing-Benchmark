// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaMirrorCapture.h"
#include "FormulaBenchmarkModule.h"
#include "Engine/TextureRenderTarget2D.h"

UFormulaMirrorCaptureComponent::UFormulaMirrorCaptureComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.bStartWithTickEnabled = false;

	// Never capture automatically every frame; throttle manually in TickComponent
	bCaptureEveryFrame = false;
	bCaptureOnMovement = false;
	bAlwaysPersistRenderingState = false;
	CaptureSource = ESceneCaptureSource::SCS_FinalColorLDR;
	FOVAngle = 62.0f;
	MaxViewDistanceOverride = 40000.0f; // 400 m mirror clip distance
	LODDistanceFactor = 2.0f;
}

void UFormulaMirrorCaptureComponent::BeginPlay()
{
	Super::BeginPlay();
	ApplyMirrorShowFlags();
	if (bMirrorActive && MirrorRenderTarget == nullptr)
	{
		AllocateOrResizeRenderTarget(CurrentResolutionPx);
	}
}

void UFormulaMirrorCaptureComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);

	if (!bMirrorActive || CurrentRefreshHz <= 0.0f)
	{
		return;
	}

	if (MirrorRenderTarget == nullptr)
	{
		AllocateOrResizeRenderTarget(CurrentResolutionPx);
	}

	const float CaptureIntervalS = 1.0f / FMath::Max(CurrentRefreshHz, 1.0f);
	CaptureAccumulatorS += DeltaTime;
	if (CaptureAccumulatorS >= CaptureIntervalS)
	{
		CaptureAccumulatorS = FMath::Fmod(CaptureAccumulatorS, CaptureIntervalS);
		CaptureScene();
	}
}

void UFormulaMirrorCaptureComponent::GetTierMirrorSettings(EFormulaQualityTier Tier, int32& OutResolutionPx, float& OutRefreshHz)
{
	// Exact values from Configs/quality_tiers.json
	switch (Tier)
	{
	case EFormulaQualityTier::Performance:
		OutResolutionPx = 256;
		OutRefreshHz = 20.0f;
		break;
	case EFormulaQualityTier::Balanced:
	case EFormulaQualityTier::Optimized:
		OutResolutionPx = 384;
		OutRefreshHz = 30.0f;
		break;
	case EFormulaQualityTier::Quality:
	case EFormulaQualityTier::Ultra:
	default:
		OutResolutionPx = 512;
		OutRefreshHz = 60.0f;
		break;
	}
}

void UFormulaMirrorCaptureComponent::ConfigureForQualityTier(EFormulaQualityTier Tier)
{
	int32 ResPx = 384;
	float Hz = 30.0f;
	GetTierMirrorSettings(Tier, ResPx, Hz);
	ConfigureCustom(ResPx, Hz);
}

void UFormulaMirrorCaptureComponent::ConfigureCustom(int32 ResolutionPx, float RefreshHz)
{
	CurrentResolutionPx = FMath::Clamp(ResolutionPx, 64, 1024);
	CurrentRefreshHz = FMath::Clamp(RefreshHz, 5.0f, 120.0f);
	CaptureAccumulatorS = 0.0f;

	if (bMirrorActive)
	{
		AllocateOrResizeRenderTarget(CurrentResolutionPx);
	}
}

void UFormulaMirrorCaptureComponent::SetMirrorActive(bool bInActive)
{
	// Dedicated mirror tests require matched targets, materials and refresh rates.
	constexpr bool bMirrorExperimentEnabled = false;
	bMirrorActive = bMirrorExperimentEnabled && bInActive;
	SetComponentTickEnabled(bMirrorActive);

	if (bMirrorActive)
	{
		AllocateOrResizeRenderTarget(CurrentResolutionPx);
		CaptureAccumulatorS = 1.0f; // Force immediate capture on first active tick
	}
}

void UFormulaMirrorCaptureComponent::AllocateOrResizeRenderTarget(int32 ResolutionPx)
{
	if (MirrorRenderTarget == nullptr)
	{
		MirrorRenderTarget = NewObject<UTextureRenderTarget2D>(this, TEXT("RT_FormulaMirror"));
		if (MirrorRenderTarget)
		{
			MirrorRenderTarget->bAutoGenerateMips = false;
			MirrorRenderTarget->InitCustomFormat(ResolutionPx, FMath::Max(ResolutionPx / 2, 64), PF_B8G8R8A8, false);
			MirrorRenderTarget->UpdateResourceImmediate(true);
		}
	}
	else if (MirrorRenderTarget->SizeX != ResolutionPx)
	{
		MirrorRenderTarget->ResizeTarget(ResolutionPx, ResolutionPx / 2);
	}

	TextureTarget = MirrorRenderTarget;
}

void UFormulaMirrorCaptureComponent::ApplyMirrorShowFlags()
{
	// Trim expensive view features inside the tiny rear-view mirror render target
	ShowFlags.SetMotionBlur(false);
	ShowFlags.SetBloom(false);
	ShowFlags.SetDepthOfField(false);
	ShowFlags.SetVolumetricFog(false);
	ShowFlags.SetLensFlares(false);
	ShowFlags.SetAmbientOcclusion(false);
	ShowFlags.SetTemporalAA(false);
	ShowFlags.SetAntiAliasing(false);
}
