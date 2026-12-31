// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FormulaBenchmarkTypes.h"
#include "FormulaEnvironmentManager.generated.h"

class ADirectionalLight;
class ASkyAtmosphere;
class AVolumetricCloud;
class AExponentialHeightFog;
class ASkyLight;
class APostProcessVolume;
class ASpotLight;
class UMaterialParameterCollection;
class AFormulaTrackManager;

/**
 * Controls physical atmosphere, lighting, volumetric clouds/fog, ACES Filmic fixed EV100
 * exposure (+/-0.35 EV clamped per Configs/weather_presets.json), night track floodlights,
 * and global MPC_TrackWeather parameters (Wetness, PuddleLevel, CloudCoverage, NightMode)
 * across all 4 weather scenarios (sunny_noon, sunset_dusk, overcast_wet, night_race).
 */
UCLASS(Blueprintable)
class FORMULABENCHMARK_API AFormulaEnvironmentManager : public AActor
{
	GENERATED_BODY()

public:
	AFormulaEnvironmentManager();

	virtual void BeginPlay() override;

	UFUNCTION(BlueprintCallable, Category = "FormulaEnvironment")
	bool LoadWeatherPresets(const FString& OptionalOverridePath = TEXT(""));

	UFUNCTION(BlueprintCallable, Category = "FormulaEnvironment")
	void DiscoverOrSpawnEnvironmentActors(AFormulaTrackManager* TrackManager = nullptr);

	UFUNCTION(BlueprintCallable, Category = "FormulaEnvironment")
	void ApplyWeatherPreset(EFormulaWeatherPreset Preset);

	UFUNCTION(BlueprintCallable, Category = "FormulaEnvironment")
	void ApplyShadowAndFogForTier(EFormulaQualityTier Tier, bool bUseVSM, bool bEnableVolumetricFog, bool bEnableVolumetricClouds);

	UFUNCTION(BlueprintPure, Category = "FormulaEnvironment")
	EFormulaWeatherPreset GetActiveWeatherPreset() const { return ActiveWeather; }

	UFUNCTION(BlueprintPure, Category = "FormulaEnvironment")
	const FFormulaWeatherConfig& GetActiveWeatherConfig() const;

	UFUNCTION(BlueprintPure, Category = "FormulaEnvironment")
	float GetCurrentWetness() const { return ActiveWeatherConfig.Wetness; }

	UFUNCTION(BlueprintPure, Category = "FormulaEnvironment")
	bool AreTrackLightsOn() const { return ActiveWeatherConfig.bTrackLightsOn; }

	UFUNCTION(BlueprintPure, Category = "FormulaEnvironment")
	float GetActiveShadowDistanceM() const { return ActiveShadowDistanceM; }

protected:
	void BuildDefaultWeatherPresets();
	void UpdateMaterialParameterCollection(const FFormulaWeatherConfig& Config);
	void UpdateFloodlights(const FFormulaWeatherConfig& Config);

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "EnvironmentRefs")
	TObjectPtr<ADirectionalLight> SunLight = nullptr;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "EnvironmentRefs")
	TObjectPtr<ASkyAtmosphere> SkyAtmosphere = nullptr;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "EnvironmentRefs")
	TObjectPtr<AVolumetricCloud> VolumetricCloud = nullptr;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "EnvironmentRefs")
	TObjectPtr<AExponentialHeightFog> HeightFog = nullptr;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "EnvironmentRefs")
	TObjectPtr<ASkyLight> SkyLight = nullptr;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "EnvironmentRefs")
	TObjectPtr<APostProcessVolume> GlobalPostProcess = nullptr;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "EnvironmentRefs")
	TObjectPtr<UMaterialParameterCollection> WeatherMPC = nullptr;

	UPROPERTY(Transient)
	TArray<TObjectPtr<ASpotLight>> TrackFloodlights;

	TMap<EFormulaWeatherPreset, FFormulaWeatherConfig> WeatherPresets;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaEnvironment")
	EFormulaWeatherPreset ActiveWeather = EFormulaWeatherPreset::SunnyNoon;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FormulaEnvironment")
	FFormulaWeatherConfig ActiveWeatherConfig;

	bool bPresetsLoaded = false;
	bool bActorsDiscovered = false;
	bool bTierVolumetricFogEnabled = true;
	bool bTierVolumetricCloudsEnabled = true;
	EFormulaQualityTier ActiveQualityTier = EFormulaQualityTier::Balanced;
	float ActiveShadowDistanceM = 160.0f;
};
