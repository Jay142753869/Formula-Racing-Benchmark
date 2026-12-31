// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaEnvironmentManager.h"
#include "FormulaBenchmarkModule.h"
#include "FormulaCoordUtils.h"
#include "FormulaTrackManager.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/LocalLightComponent.h"
#include "Components/SkyAtmosphereComponent.h"
#include "Components/SkyLightComponent.h"
#include "Components/SpotLightComponent.h"
#include "Components/VolumetricCloudComponent.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/SkyLight.h"
#include "Engine/SpotLight.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Kismet/KismetMaterialLibrary.h"
#include "Materials/MaterialParameterCollection.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	FLinearColor ReadJsonColorRgb(const TSharedPtr<FJsonObject>& Obj, const TCHAR* Key, const FLinearColor& DefaultVal)
	{
		const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
		if (Obj.IsValid() && Obj->TryGetArrayField(Key, Arr) && Arr && Arr->Num() >= 3)
		{
			return FLinearColor(
				static_cast<float>((*Arr)[0]->AsNumber()),
				static_cast<float>((*Arr)[1]->AsNumber()),
				static_cast<float>((*Arr)[2]->AsNumber()),
				1.0f);
		}
		return DefaultVal;
	}
}

AFormulaEnvironmentManager::AFormulaEnvironmentManager()
{
	PrimaryActorTick.bCanEverTick = false;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("EnvironmentManagerRoot"));
}

void AFormulaEnvironmentManager::BeginPlay()
{
	Super::BeginPlay();
	if (!bPresetsLoaded)
	{
		LoadWeatherPresets();
	}
	if (!bActorsDiscovered)
	{
		DiscoverOrSpawnEnvironmentActors();
	}
}

void AFormulaEnvironmentManager::BuildDefaultWeatherPresets()
{
	WeatherPresets.Reset();

	// Exact physical defaults matching Configs/weather_presets.json
	{
		FFormulaWeatherConfig W;
		W.DisplayName = TEXT("Scene A: Clear Sunny Noon");
		W.SunElevationDeg = 58.0f;
		W.SunAzimuthDeg = 145.0f;
		W.SunColorKelvin = 5800.0f;
		W.SunColorRGB = FLinearColor(1.0f, 0.985f, 0.955f, 1.0f);
		W.SunIntensityLux = 95000.0f;
		W.SkyIntensityMultiplier = 1.0f;
		W.AmbientColorRGB = FLinearColor(0.46f, 0.62f, 0.85f, 1.0f);
		W.bFogEnabled = true;
		W.FogDensity = 0.00025f;
		W.FogColorRGB = FLinearColor(0.72f, 0.82f, 0.94f, 1.0f);
		W.CloudCoverage = 0.22f;
		W.Wetness = 0.0f;
		W.PuddleLevel = 0.0f;
		W.bTrackLightsOn = false;
		W.ExposureEV100 = 14.5f;
		W.SkyHdrFile = TEXT("SharedAssets/Textures/sky_sunny_noon.hdr");
		WeatherPresets.Add(EFormulaWeatherPreset::SunnyNoon, W);
	}
	{
		FFormulaWeatherConfig W;
		W.DisplayName = TEXT("Scene B: Golden Hour Sunset");
		W.SunElevationDeg = 11.5f;
		W.SunAzimuthDeg = 252.0f;
		W.SunColorKelvin = 3400.0f;
		W.SunColorRGB = FLinearColor(1.0f, 0.64f, 0.36f, 1.0f);
		W.SunIntensityLux = 24000.0f;
		W.SkyIntensityMultiplier = 0.72f;
		W.AmbientColorRGB = FLinearColor(0.42f, 0.34f, 0.45f, 1.0f);
		W.bFogEnabled = true;
		W.FogDensity = 0.00055f;
		W.FogColorRGB = FLinearColor(0.85f, 0.58f, 0.40f, 1.0f);
		W.CloudCoverage = 0.45f;
		W.Wetness = 0.0f;
		W.PuddleLevel = 0.0f;
		W.bTrackLightsOn = false;
		W.ExposureEV100 = 12.2f;
		W.SkyHdrFile = TEXT("SharedAssets/Textures/sky_sunset_dusk.hdr");
		WeatherPresets.Add(EFormulaWeatherPreset::SunsetDusk, W);
	}
	{
		FFormulaWeatherConfig W;
		W.DisplayName = TEXT("Scene C: Overcast Post-Rain Wet Track");
		W.SunElevationDeg = 34.0f;
		W.SunAzimuthDeg = 190.0f;
		W.SunColorKelvin = 6800.0f;
		W.SunColorRGB = FLinearColor(0.86f, 0.90f, 0.96f, 1.0f);
		W.SunIntensityLux = 14000.0f;
		W.SkyIntensityMultiplier = 0.85f;
		W.AmbientColorRGB = FLinearColor(0.48f, 0.52f, 0.58f, 1.0f);
		W.bFogEnabled = true;
		W.FogDensity = 0.0011f;
		W.FogColorRGB = FLinearColor(0.62f, 0.66f, 0.71f, 1.0f);
		W.CloudCoverage = 0.88f;
		W.Wetness = 0.85f;
		W.PuddleLevel = 0.65f;
		W.bTrackLightsOn = false;
		W.ExposureEV100 = 11.8f;
		W.SkyHdrFile = TEXT("SharedAssets/Textures/sky_overcast_wet.hdr");
		WeatherPresets.Add(EFormulaWeatherPreset::OvercastWet, W);
	}
	{
		FFormulaWeatherConfig W;
		W.DisplayName = TEXT("Scene D: Night Floodlit Circuit");
		W.SunElevationDeg = -12.0f;
		W.SunAzimuthDeg = 280.0f;
		W.SunColorKelvin = 7500.0f;
		W.SunColorRGB = FLinearColor(0.22f, 0.30f, 0.48f, 1.0f);
		W.SunIntensityLux = 8.0f;
		W.SkyIntensityMultiplier = 0.15f;
		W.AmbientColorRGB = FLinearColor(0.06f, 0.08f, 0.13f, 1.0f);
		W.bFogEnabled = true;
		W.FogDensity = 0.00065f;
		W.FogColorRGB = FLinearColor(0.07f, 0.09f, 0.14f, 1.0f);
		W.CloudCoverage = 0.30f;
		W.Wetness = 0.15f;
		W.PuddleLevel = 0.0f;
		W.bTrackLightsOn = true;
		W.FloodlightColorKelvin = 5600.0f;
		W.FloodlightIntensityLumen = 180000.0f;
		W.FloodlightRangeM = 65.0f;
		W.FloodlightSpotAngleDeg = 78.0f;
		W.ExposureEV100 = 6.8f;
		W.SkyHdrFile = TEXT("SharedAssets/Textures/sky_night_race.hdr");
		WeatherPresets.Add(EFormulaWeatherPreset::NightRace, W);
	}

	ActiveWeatherConfig = WeatherPresets[EFormulaWeatherPreset::SunnyNoon];
	bPresetsLoaded = true;
}

bool AFormulaEnvironmentManager::LoadWeatherPresets(const FString& OptionalOverridePath)
{
	BuildDefaultWeatherPresets();

	const FString FilePath = OptionalOverridePath.IsEmpty()
		? FFormulaCoordUtils::ResolveBenchmarkDataFile(TEXT("Configs/weather_presets.json"))
		: OptionalOverridePath;

	FString RawJson;
	if (!FFileHelper::LoadFileToString(RawJson, *FilePath))
	{
		UE_LOG(LogFormulaBenchmark, Warning,
			TEXT("FormulaEnvironmentManager: Could not read weather_presets.json at '%s'. Using embedded defaults."),
			*FilePath);
		return false;
	}

	TSharedPtr<FJsonObject> RootObj;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(RawJson);
	if (!FJsonSerializer::Deserialize(Reader, RootObj) || !RootObj.IsValid())
	{
		return false;
	}

	const TSharedPtr<FJsonObject>* PresetsObjPtr = nullptr;
	if (RootObj->TryGetObjectField(TEXT("presets"), PresetsObjPtr) && PresetsObjPtr && (*PresetsObjPtr).IsValid())
	{
		const TSharedPtr<FJsonObject>& PresetsObj = *PresetsObjPtr;
		const TPair<const TCHAR*, EFormulaWeatherPreset> Keys[4] = {
			{ TEXT("sunny_noon"),   EFormulaWeatherPreset::SunnyNoon },
			{ TEXT("sunset_dusk"),  EFormulaWeatherPreset::SunsetDusk },
			{ TEXT("overcast_wet"), EFormulaWeatherPreset::OvercastWet },
			{ TEXT("night_race"),   EFormulaWeatherPreset::NightRace }
		};

		for (const auto& Pair : Keys)
		{
			const TSharedPtr<FJsonObject>* PObjPtr = nullptr;
			if (!PresetsObj->TryGetObjectField(Pair.Key, PObjPtr) || !PObjPtr || !(*PObjPtr).IsValid())
			{
				continue;
			}
			const TSharedPtr<FJsonObject>& PObj = *PObjPtr;
			FFormulaWeatherConfig& W = WeatherPresets.FindOrAdd(Pair.Value);

			PObj->TryGetStringField(TEXT("display_name"), W.DisplayName);
			double Num = 0.0;
			bool BoolVal = false;
			if (PObj->TryGetNumberField(TEXT("sun_elevation_deg"), Num))          W.SunElevationDeg = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("sun_azimuth_deg"), Num))            W.SunAzimuthDeg = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("sun_color_kelvin"), Num))           W.SunColorKelvin = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("sun_intensity_lux"), Num))          W.SunIntensityLux = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("sky_intensity_multiplier"), Num))   W.SkyIntensityMultiplier = static_cast<float>(Num);
			if (PObj->TryGetBoolField(TEXT("fog_enabled"), BoolVal))              W.bFogEnabled = BoolVal;
			if (PObj->TryGetNumberField(TEXT("fog_density"), Num))                W.FogDensity = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("cloud_coverage"), Num))             W.CloudCoverage = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("wetness"), Num))                    W.Wetness = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("puddle_level"), Num))               W.PuddleLevel = static_cast<float>(Num);
			if (PObj->TryGetBoolField(TEXT("track_lights_on"), BoolVal))          W.bTrackLightsOn = BoolVal;
			if (PObj->TryGetNumberField(TEXT("floodlight_color_kelvin"), Num))    W.FloodlightColorKelvin = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("floodlight_intensity_lumen"), Num)) W.FloodlightIntensityLumen = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("floodlight_range_m"), Num))         W.FloodlightRangeM = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("floodlight_spot_angle_deg"), Num))  W.FloodlightSpotAngleDeg = static_cast<float>(Num);
			if (PObj->TryGetNumberField(TEXT("exposure_ev100"), Num))             W.ExposureEV100 = static_cast<float>(Num);
			PObj->TryGetStringField(TEXT("sky_hdr_file"), W.SkyHdrFile);

			W.SunColorRGB = ReadJsonColorRgb(PObj, TEXT("sun_color_rgb"), W.SunColorRGB);
			W.AmbientColorRGB = ReadJsonColorRgb(PObj, TEXT("ambient_color_rgb"), W.AmbientColorRGB);
			W.FogColorRGB = ReadJsonColorRgb(PObj, TEXT("fog_color_rgb"), W.FogColorRGB);
		}
	}

	UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaEnvironmentManager: Loaded 4 weather presets from '%s'."), *FilePath);
	return true;
}

void AFormulaEnvironmentManager::DiscoverOrSpawnEnvironmentActors(AFormulaTrackManager* TrackManager)
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	FActorSpawnParameters SpawnParams;
	SpawnParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

	if (!SunLight)
	{
		for (TActorIterator<ADirectionalLight> It(World); It; ++It) { SunLight = *It; break; }
		if (!SunLight)
		{
			SunLight = World->SpawnActor<ADirectionalLight>(ADirectionalLight::StaticClass(), FVector::ZeroVector, FRotator(-58.0f, 325.0f, 0.0f), SpawnParams);
		}
	}

	if (!SkyAtmosphere)
	{
		for (TActorIterator<ASkyAtmosphere> It(World); It; ++It) { SkyAtmosphere = *It; break; }
		if (!SkyAtmosphere)
		{
			SkyAtmosphere = World->SpawnActor<ASkyAtmosphere>(ASkyAtmosphere::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
		}
	}

	if (!VolumetricCloud)
	{
		for (TActorIterator<AVolumetricCloud> It(World); It; ++It) { VolumetricCloud = *It; break; }
		if (!VolumetricCloud)
		{
			VolumetricCloud = World->SpawnActor<AVolumetricCloud>(AVolumetricCloud::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
		}
	}

	if (!HeightFog)
	{
		for (TActorIterator<AExponentialHeightFog> It(World); It; ++It) { HeightFog = *It; break; }
		if (!HeightFog)
		{
			HeightFog = World->SpawnActor<AExponentialHeightFog>(AExponentialHeightFog::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
		}
	}

	if (!SkyLight)
	{
		for (TActorIterator<ASkyLight> It(World); It; ++It) { SkyLight = *It; break; }
		if (!SkyLight)
		{
			SkyLight = World->SpawnActor<ASkyLight>(ASkyLight::StaticClass(), FVector(0.0f, 0.0f, 1500.0f), FRotator::ZeroRotator, SpawnParams);
		}
	}

	if (!GlobalPostProcess)
	{
		for (TActorIterator<APostProcessVolume> It(World); It; ++It) { GlobalPostProcess = *It; break; }
		if (!GlobalPostProcess)
		{
			GlobalPostProcess = World->SpawnActor<APostProcessVolume>(APostProcessVolume::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
		}
	}

	if (!WeatherMPC)
	{
		WeatherMPC = Cast<UMaterialParameterCollection>(
			StaticLoadObject(UMaterialParameterCollection::StaticClass(), nullptr, TEXT("/Game/Materials/MPC_TrackWeather.MPC_TrackWeather")));
	}

	// Discover track floodlights placed by setup_ue5_project.py
	TrackFloodlights.Reset();
	for (TActorIterator<ASpotLight> It(World); It; ++It)
	{
		ASpotLight* Spot = *It;
		if (Spot && Spot->ActorHasTag(TEXT("FormulaFloodlight")))
		{
			TrackFloodlights.Add(Spot);
		}
	}

	// Fallback: if map had no pre-placed floodlight actors, spawn them from TrackManager JSON specs
	if (TrackFloodlights.Num() == 0 && TrackManager)
	{
		for (const FFormulaTrackPropSpec& Spec : TrackManager->GetFloodlightSpecs())
		{
			const FRotator LightRot = Spec.LightDirUE.IsNearlyZero() ? FRotator(-55.0f, 0.0f, 0.0f) : Spec.LightDirUE.Rotation();
			ASpotLight* Spot = World->SpawnActor<ASpotLight>(ASpotLight::StaticClass(), Spec.LightPosUE, LightRot, SpawnParams);
			if (Spot)
			{
				Spot->Tags.Add(TEXT("FormulaFloodlight"));
				TrackFloodlights.Add(Spot);
			}
		}
	}

	bActorsDiscovered = true;
}

void AFormulaEnvironmentManager::ApplyWeatherPreset(EFormulaWeatherPreset Preset)
{
	if (!bPresetsLoaded)
	{
		LoadWeatherPresets();
	}
	if (!bActorsDiscovered)
	{
		DiscoverOrSpawnEnvironmentActors();
	}

	ActiveWeather = Preset;
	if (const FFormulaWeatherConfig* Found = WeatherPresets.Find(Preset))
	{
		ActiveWeatherConfig = *Found;
	}

	const FFormulaWeatherConfig& W = ActiveWeatherConfig;

	// 1. Directional Sun / Moon Light (physical Lux, Kelvin + exact solar elevation/azimuth math)
	if (SunLight)
	{
		const FRotator SunRot = FFormulaCoordUtils::ComputeSunLightRotationUE(W.SunElevationDeg, W.SunAzimuthDeg);
		SunLight->SetActorRotation(SunRot);

		if (UDirectionalLightComponent* DirComp = Cast<UDirectionalLightComponent>(SunLight->GetLightComponent()))
		{
			DirComp->SetMobility(EComponentMobility::Movable);
			DirComp->SetAtmosphereSunLight(true);
			DirComp->SetAtmosphereSunLightIndex(0);
			// Physical Lux directly matching Configs/weather_presets.json (95000 / 24000 / 14000 / 8 lux)
			DirComp->SetIntensity(FMath::Max(W.SunIntensityLux, 0.05f));
			DirComp->SetLightColor(W.SunColorRGB);
			DirComp->SetUseTemperature(true);
			DirComp->SetTemperature(W.SunColorKelvin);
			DirComp->SetCastShadows(W.SunElevationDeg > -5.0f);
			DirComp->MarkRenderStateDirty();
		}
	}

	// 2. SkyLight (Real-time atmosphere capture + calibrated ambient fill for low-light presets)
	if (SkyLight)
	{
		if (USkyLightComponent* SkyComp = SkyLight->GetLightComponent())
		{
			SkyComp->SetMobility(EComponentMobility::Movable);
			SkyComp->bRealTimeCapture = true;
			float EffectiveSkyIntensity = W.SkyIntensityMultiplier;
			if (ActiveQualityTier == EFormulaQualityTier::Optimized)
			{
				// Compensate for disabled Lumen diffuse GI bounce so shadowed car sidepods retain visual legibility
				EffectiveSkyIntensity *= 1.30f;
			}
			if (Preset == EFormulaWeatherPreset::SunsetDusk)
			{
				EffectiveSkyIntensity = FMath::Max(EffectiveSkyIntensity * 1.6f, 1.15f);
			}
			else if (Preset == EFormulaWeatherPreset::NightRace)
			{
				EffectiveSkyIntensity = FMath::Max(EffectiveSkyIntensity * 3.5f, 0.55f);
			}
			SkyComp->SetIntensity(EffectiveSkyIntensity);
			SkyComp->SetLightColor(W.AmbientColorRGB);
			SkyComp->RecaptureSky();
		}
	}

	// 3. Exponential Height Fog + Volumetric Fog
	if (HeightFog)
	{
		if (UExponentialHeightFogComponent* FogComp = HeightFog->GetComponent())
		{
			FogComp->SetVisibility(W.bFogEnabled);
			// Map canonical density scale into UE5 ExponentialHeightFog visual density
			FogComp->SetFogDensity(FMath::Clamp(W.FogDensity * 18.0f, 0.0f, 0.05f));
			FogComp->FogInscatteringLuminance = W.FogColorRGB;
			FogComp->bEnableVolumetricFog = W.bFogEnabled && bTierVolumetricFogEnabled;
			FogComp->VolumetricFogScatteringDistribution = 0.25f;
			FogComp->VolumetricFogExtinctionScale = (Preset == EFormulaWeatherPreset::OvercastWet) ? 1.35f : 0.85f;
			FogComp->MarkRenderStateDirty();
		}
	}

	// 4. Volumetric Cloud visibility
	if (VolumetricCloud)
	{
		VolumetricCloud->SetActorHiddenInGame(!bTierVolumetricCloudsEnabled);
	}

	// 5. Global Post-Process Volume: ACES Filmic (UE5 default) + Fixed EV100 (+/-0.35 EV clamp)
	if (GlobalPostProcess)
	{
		GlobalPostProcess->bUnbound = true;
		GlobalPostProcess->bEnabled = true;
		GlobalPostProcess->BlendWeight = 1.0f;

		FPostProcessSettings& PP = GlobalPostProcess->Settings;
		PP.bOverride_AutoExposureMethod = true;
		PP.AutoExposureMethod = EAutoExposureMethod::AEM_Histogram;

		// Physical EV100 matching Configs/weather_presets.json (+/-0.35 EV clamp) with calibrated
		// low-angle sunset & stadium floodlit night exposure offsets for commercial broadcast readability.
		// Requires r.DefaultFeature.AutoExposure.ExtendDefaultLuminanceRange=True (set in DefaultEngine.ini)
		float CalibratedEV100 = W.ExposureEV100;
		if (Preset == EFormulaWeatherPreset::SunsetDusk)
		{
			CalibratedEV100 -= 1.65f;
		}
		else if (Preset == EFormulaWeatherPreset::NightRace)
		{
			CalibratedEV100 -= 1.85f;
		}
		PP.bOverride_AutoExposureMinBrightness = true;
		PP.AutoExposureMinBrightness = CalibratedEV100 - 0.35f;
		PP.bOverride_AutoExposureMaxBrightness = true;
		PP.AutoExposureMaxBrightness = CalibratedEV100 + 0.35f;

		PP.bOverride_AutoExposureBias = true;
		PP.AutoExposureBias = 0.0f;

		// Disable motion blur for clean, comparable frame inspection
		PP.bOverride_MotionBlurAmount = true;
		PP.MotionBlurAmount = 0.0f;
	}

	// 6. Track Floodlights (Night Race)
	UpdateFloodlights(W);

	// 7. Global Material Parameter Collection (MPC_TrackWeather)
	UpdateMaterialParameterCollection(W);

	UE_LOG(LogFormulaBenchmark, Log,
		TEXT("FormulaEnvironmentManager: Applied weather '%s' (SunElev=%.1f, Az=%.1f, Wet=%.2f, Puddle=%.2f, Lights=%s, EV100=%.2f)."),
		*W.DisplayName, W.SunElevationDeg, W.SunAzimuthDeg, W.Wetness, W.PuddleLevel,
		W.bTrackLightsOn ? TEXT("ON") : TEXT("OFF"), W.ExposureEV100);
}

void AFormulaEnvironmentManager::ApplyShadowAndFogForTier(
	EFormulaQualityTier Tier,
	bool bUseVSM,
	bool bEnableVolumetricFog,
	bool bEnableVolumetricClouds)
{
	ActiveQualityTier = Tier;
	bTierVolumetricFogEnabled = bEnableVolumetricFog;
	bTierVolumetricCloudsEnabled = bEnableVolumetricClouds;

	float ShadowDistM = 160.0f;
	int32 CsmCascades = 4;
	switch (Tier)
	{
	case EFormulaQualityTier::Performance:
		ShadowDistM = 90.0f;
		CsmCascades = 2;
		break;
	case EFormulaQualityTier::Balanced:
	case EFormulaQualityTier::Optimized:
		ShadowDistM = 160.0f;
		CsmCascades = 4;
		break;
	case EFormulaQualityTier::Quality:
		ShadowDistM = 240.0f;
		CsmCascades = 4;
		break;
	case EFormulaQualityTier::Ultra:
		ShadowDistM = 320.0f;
		CsmCascades = 4;
		break;
	}
	ActiveShadowDistanceM = ShadowDistM;

	if (SunLight)
	{
		if (UDirectionalLightComponent* DirComp = Cast<UDirectionalLightComponent>(SunLight->GetLightComponent()))
		{
			DirComp->DynamicShadowDistanceMovableLight = FFormulaCoordUtils::MetersToCm(ShadowDistM);
			DirComp->DynamicShadowCascades = CsmCascades;
			DirComp->CascadeDistributionExponent = bUseVSM ? 3.0f : 2.6f;
			DirComp->MarkRenderStateDirty();
		}
	}

	if (HeightFog)
	{
		if (UExponentialHeightFogComponent* FogComp = HeightFog->GetComponent())
		{
			FogComp->bEnableVolumetricFog = ActiveWeatherConfig.bFogEnabled && bTierVolumetricFogEnabled;
			FogComp->MarkRenderStateDirty();
		}
	}

	if (VolumetricCloud)
	{
		VolumetricCloud->SetActorHiddenInGame(!bTierVolumetricCloudsEnabled);
	}
}

void AFormulaEnvironmentManager::UpdateFloodlights(const FFormulaWeatherConfig& Config)
{
	for (ASpotLight* Spot : TrackFloodlights)
	{
		if (!Spot)
		{
			continue;
		}
		Spot->SetActorHiddenInGame(!Config.bTrackLightsOn);
		if (USpotLightComponent* SpotComp = Cast<USpotLightComponent>(Spot->GetLightComponent()))
		{
			SpotComp->SetMobility(EComponentMobility::Movable);
			SpotComp->SetVisibility(Config.bTrackLightsOn);
			SpotComp->SetIntensityUnits(ELightUnits::Lumens);
			// Stadium-grade multi-fixture floodlight mast output for clear night-race visibility
			SpotComp->SetIntensity(Config.FloodlightIntensityLumen * 6.0f);
			SpotComp->SetUseTemperature(true);
			SpotComp->SetTemperature(Config.FloodlightColorKelvin);
			SpotComp->SetAttenuationRadius(FFormulaCoordUtils::MetersToCm(FMath::Max(Config.FloodlightRangeM * 1.45f, 95.0f)));
			const float HalfConeDeg = FMath::Clamp(Config.FloodlightSpotAngleDeg * 0.68f, 15.0f, 75.0f);
			SpotComp->SetOuterConeAngle(HalfConeDeg);
			SpotComp->SetInnerConeAngle(HalfConeDeg * 0.65f);
			SpotComp->SetCastShadows(Config.bTrackLightsOn);
			SpotComp->MarkRenderStateDirty();
		}
	}
}

void AFormulaEnvironmentManager::UpdateMaterialParameterCollection(const FFormulaWeatherConfig& Config)
{
	UWorld* World = GetWorld();
	if (!World || !WeatherMPC)
	{
		return;
	}

	UKismetMaterialLibrary::SetScalarParameterValue(World, WeatherMPC, TEXT("Wetness"), Config.Wetness);
	UKismetMaterialLibrary::SetScalarParameterValue(World, WeatherMPC, TEXT("PuddleLevel"), Config.PuddleLevel);
	UKismetMaterialLibrary::SetScalarParameterValue(World, WeatherMPC, TEXT("CloudCoverage"), Config.CloudCoverage);
	UKismetMaterialLibrary::SetScalarParameterValue(World, WeatherMPC, TEXT("NightMode"), Config.bTrackLightsOn ? 1.0f : 0.0f);
}

const FFormulaWeatherConfig& AFormulaEnvironmentManager::GetActiveWeatherConfig() const
{
	return ActiveWeatherConfig;
}
