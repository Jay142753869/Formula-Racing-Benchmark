// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "FormulaBenchmarkTypes.generated.h"

UENUM(BlueprintType)
enum class EFormulaWeatherPreset : uint8
{
	SunnyNoon   UMETA(DisplayName = "sunny_noon"),
	SunsetDusk  UMETA(DisplayName = "sunset_dusk"),
	OvercastWet UMETA(DisplayName = "overcast_wet"),
	NightRace   UMETA(DisplayName = "night_race")
};

UENUM(BlueprintType)
enum class EFormulaQualityTier : uint8
{
	Performance UMETA(DisplayName = "performance"),
	Balanced    UMETA(DisplayName = "balanced"),
	Optimized   UMETA(DisplayName = "optimized"),
	Quality     UMETA(DisplayName = "quality"),
	Ultra       UMETA(DisplayName = "ultra")
};

UENUM(BlueprintType)
enum class EFormulaCameraMode : uint8
{
	TCam      UMETA(DisplayName = "tcam"),
	Cockpit   UMETA(DisplayName = "cockpit"),
	Chase     UMETA(DisplayName = "chase"),
	Trackside UMETA(DisplayName = "trackside"),
	Showcase  UMETA(DisplayName = "showcase")
};

UENUM(BlueprintType)
enum class EFormulaAblationMode : uint8
{
	None         UMETA(DisplayName = "none"),
	NoLumenGI    UMETA(DisplayName = "no_lumen_gi"),
	NoLumenRefl  UMETA(DisplayName = "no_lumen_refl"),
	NoLumenBoth  UMETA(DisplayName = "no_lumen_both"),
	NoVSM        UMETA(DisplayName = "no_vsm"),
	NoNaniteVSM  UMETA(DisplayName = "no_nanite_vsm"),
	NoVolClouds  UMETA(DisplayName = "no_vol_clouds"),
	HWRTOn       UMETA(DisplayName = "hwrt_on")
};

UENUM(BlueprintType)
enum class EFormulaScenario : uint8
{
	SingleTT   UMETA(DisplayName = "single_tt"),
	Pack5      UMETA(DisplayName = "pack_5"),
	Pack10     UMETA(DisplayName = "pack_10"),
	Grid22     UMETA(DisplayName = "grid_22"),
	PitComplex UMETA(DisplayName = "pit_complex"),
	Showcase   UMETA(DisplayName = "showcase")
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaTrackSample
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float DistM = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector PositionUE = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector TangentUE = FVector::ForwardVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector NormalUE = FVector::UpVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector RightUE = FVector::RightVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float WidthM = 13.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float BankingDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float Curvature = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float RacelineOffsetM = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float TargetSpeedKmh = 200.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float SteerAngleDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	int32 SectorId = 0;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaTrackSector
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	int32 Id = 0;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FString Name;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float StartDistM = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float EndDistM = 375.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FString AsphaltMeshPath;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FString KerbsMeshPath;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FString RunoffMeshPath;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FString BarriersMeshPath;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector BoundsCenterUE = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float BoundsRadiusCm = 25000.0f;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaTrackPropSpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FString Category;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FString MeshPath;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector PositionUE = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	float YawDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector ScaleUE = FVector::OneVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	int32 SectorId = 0;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector LightPosUE = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Track")
	FVector LightDirUE = FVector(0.0f, 0.0f, -1.0f);
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaGridSlot
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	int32 SlotIdx = 0;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	float DistM = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	float LateralOffsetM = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	int32 TeamId = 1;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	int32 CarNumber = 1;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaTeamLivery
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	int32 TeamId = 1;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	FString Name = TEXT("Apex Sovereign GP");

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	FLinearColor PrimaryColor = FLinearColor(0.78f, 0.08f, 0.11f, 1.0f);

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	FLinearColor SecondaryColor = FLinearColor(0.10f, 0.11f, 0.13f, 1.0f);

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	FLinearColor AccentColor = FLinearColor(0.96f, 0.80f, 0.22f, 1.0f);

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	float GlossRatio = 0.85f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Race")
	TArray<int32> Numbers;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaCameraAnchor
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	FString Id;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float TrackDistM = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float LateralOffsetM = 16.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float HeightM = 4.2f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float TriggerStartM = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float TriggerEndM = 450.0f;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaCameraProfile
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	FString DisplayName;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	FVector LocalPositionUE = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	FRotator LocalRotationUE = FRotator::ZeroRotator;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float VerticalFovDeg = 48.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float FollowDamping = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float OrbitRadiusCm = 460.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float OrbitHeightCm = 115.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	FVector LookTargetOffsetUE = FVector(20.0f, 0.0f, 48.0f);

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float InitialAzimuthDeg = 38.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	float OrbitSpeedDegPerS = 12.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Camera")
	TArray<FFormulaCameraAnchor> Anchors;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaWeatherConfig
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	FString DisplayName;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float SunElevationDeg = 58.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float SunAzimuthDeg = 145.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float SunColorKelvin = 5800.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	FLinearColor SunColorRGB = FLinearColor(1.0f, 0.985f, 0.955f, 1.0f);

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float SunIntensityLux = 95000.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float SkyIntensityMultiplier = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	FLinearColor AmbientColorRGB = FLinearColor(0.46f, 0.62f, 0.85f, 1.0f);

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	bool bFogEnabled = true;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float FogDensity = 0.00025f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	FLinearColor FogColorRGB = FLinearColor(0.72f, 0.82f, 0.94f, 1.0f);

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float CloudCoverage = 0.22f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float Wetness = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float PuddleLevel = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	bool bTrackLightsOn = false;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float FloodlightColorKelvin = 5600.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float FloodlightIntensityLumen = 180000.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float FloodlightRangeM = 65.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float FloodlightSpotAngleDeg = 78.0f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	float ExposureEV100 = 14.5f;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Weather")
	FString SkyHdrFile;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaScreenshotShot
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Benchmark")
	FString Id;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Benchmark")
	EFormulaWeatherPreset Weather = EFormulaWeatherPreset::SunnyNoon;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Benchmark")
	EFormulaCameraMode Camera = EFormulaCameraMode::TCam;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Benchmark")
	int32 CarCount = 1;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Benchmark")
	float TrackDistM = 180.0f;
};

USTRUCT(BlueprintType)
struct FORMULABENCHMARK_API FFormulaBenchmarkConfig
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	EFormulaScenario Scenario = EFormulaScenario::SingleTT;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	EFormulaWeatherPreset Weather = EFormulaWeatherPreset::SunnyNoon;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	int32 CarCount = 1;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	EFormulaCameraMode Camera = EFormulaCameraMode::TCam;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	EFormulaQualityTier Quality = EFormulaQualityTier::Balanced;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	EFormulaAblationMode Ablation = EFormulaAblationMode::None;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	int32 Width = 1920;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	int32 Height = 1200;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	float WarmupSeconds = 30.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	float DurationSeconds = 60.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	int32 Seed = 20260101;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	bool bCpuSimLoad = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	bool bCaptureShots = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Benchmark")
	FString OutputDir;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Benchmark")
	bool bHasExplicitBenchmarkArgs = false;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Benchmark")
	bool bCarsExplicitlySpecified = false;
};

struct FFormulaFrameTelemetry
{
	int32 FrameIdx = 0;
	double SimTimeS = 0.0;
	double TrackDistM = 0.0;
	double SpeedKmh = 0.0;
	double FrameTimeMs = 0.0;
	double CpuTimeMs = 0.0;
	double GpuTimeMs = 0.0;
	double RenderThreadMs = 0.0;
	uint32 DrawCalls = 0;
	uint32 Triangles = 0;
	double RamMB = 0.0;
	double VramMB = 0.0;
};

namespace FFormulaEnumUtils
{
	inline FString WeatherToString(EFormulaWeatherPreset Preset)
	{
		switch (Preset)
		{
		case EFormulaWeatherPreset::SunnyNoon:   return TEXT("sunny_noon");
		case EFormulaWeatherPreset::SunsetDusk:  return TEXT("sunset_dusk");
		case EFormulaWeatherPreset::OvercastWet: return TEXT("overcast_wet");
		case EFormulaWeatherPreset::NightRace:   return TEXT("night_race");
		default:                                 return TEXT("sunny_noon");
		}
	}

	inline EFormulaWeatherPreset StringToWeather(const FString& Str)
	{
		const FString Lower = Str.ToLower();
		if (Lower == TEXT("sunset_dusk"))  return EFormulaWeatherPreset::SunsetDusk;
		if (Lower == TEXT("overcast_wet")) return EFormulaWeatherPreset::OvercastWet;
		if (Lower == TEXT("night_race"))   return EFormulaWeatherPreset::NightRace;
		return EFormulaWeatherPreset::SunnyNoon;
	}

	inline FString QualityToString(EFormulaQualityTier Tier)
	{
		switch (Tier)
		{
		case EFormulaQualityTier::Performance: return TEXT("performance");
		case EFormulaQualityTier::Balanced:    return TEXT("balanced");
		case EFormulaQualityTier::Optimized:   return TEXT("optimized");
		case EFormulaQualityTier::Quality:     return TEXT("quality");
		case EFormulaQualityTier::Ultra:       return TEXT("ultra");
		default:                               return TEXT("balanced");
		}
	}

	inline EFormulaQualityTier StringToQuality(const FString& Str)
	{
		const FString Lower = Str.ToLower();
		if (Lower == TEXT("performance")) return EFormulaQualityTier::Performance;
		if (Lower == TEXT("optimized"))   return EFormulaQualityTier::Optimized;
		if (Lower == TEXT("quality"))     return EFormulaQualityTier::Quality;
		if (Lower == TEXT("ultra"))       return EFormulaQualityTier::Ultra;
		return EFormulaQualityTier::Balanced;
	}

	inline FString CameraToString(EFormulaCameraMode Mode)
	{
		switch (Mode)
		{
		case EFormulaCameraMode::TCam:      return TEXT("tcam");
		case EFormulaCameraMode::Cockpit:   return TEXT("cockpit");
		case EFormulaCameraMode::Chase:     return TEXT("chase");
		case EFormulaCameraMode::Trackside: return TEXT("trackside");
		case EFormulaCameraMode::Showcase:  return TEXT("showcase");
		default:                            return TEXT("tcam");
		}
	}

	inline EFormulaCameraMode StringToCamera(const FString& Str)
	{
		const FString Lower = Str.ToLower();
		if (Lower == TEXT("cockpit"))   return EFormulaCameraMode::Cockpit;
		if (Lower == TEXT("chase"))     return EFormulaCameraMode::Chase;
		if (Lower == TEXT("trackside")) return EFormulaCameraMode::Trackside;
		if (Lower == TEXT("showcase"))  return EFormulaCameraMode::Showcase;
		return EFormulaCameraMode::TCam;
	}

	inline FString AblationToString(EFormulaAblationMode Mode)
	{
		switch (Mode)
		{
		case EFormulaAblationMode::None:        return TEXT("none");
		case EFormulaAblationMode::NoLumenGI:   return TEXT("no_lumen_gi");
		case EFormulaAblationMode::NoLumenRefl: return TEXT("no_lumen_refl");
		case EFormulaAblationMode::NoLumenBoth: return TEXT("no_lumen_both");
		case EFormulaAblationMode::NoVSM:       return TEXT("no_vsm");
		case EFormulaAblationMode::NoNaniteVSM: return TEXT("no_nanite_vsm");
		case EFormulaAblationMode::NoVolClouds: return TEXT("no_vol_clouds");
		case EFormulaAblationMode::HWRTOn:      return TEXT("hwrt_on");
		default:                                return TEXT("none");
		}
	}

	inline EFormulaAblationMode StringToAblation(const FString& Str)
	{
		const FString Lower = Str.ToLower();
		if (Lower == TEXT("no_lumen_gi"))   return EFormulaAblationMode::NoLumenGI;
		if (Lower == TEXT("no_lumen_refl")) return EFormulaAblationMode::NoLumenRefl;
		if (Lower == TEXT("no_lumen_both")) return EFormulaAblationMode::NoLumenBoth;
		if (Lower == TEXT("no_vsm"))        return EFormulaAblationMode::NoVSM;
		if (Lower == TEXT("no_nanite_vsm")) return EFormulaAblationMode::NoNaniteVSM;
		if (Lower == TEXT("no_vol_clouds")) return EFormulaAblationMode::NoVolClouds;
		if (Lower == TEXT("hwrt_on"))       return EFormulaAblationMode::HWRTOn;
		return EFormulaAblationMode::None;
	}

	inline bool IsAblationCoupled(EFormulaAblationMode Mode)
	{
		return Mode == EFormulaAblationMode::NoLumenBoth || Mode == EFormulaAblationMode::NoNaniteVSM;
	}

	inline FString ScenarioToString(EFormulaScenario Scenario)
	{
		switch (Scenario)
		{
		case EFormulaScenario::SingleTT:   return TEXT("single_tt");
		case EFormulaScenario::Pack5:      return TEXT("pack_5");
		case EFormulaScenario::Pack10:     return TEXT("pack_10");
		case EFormulaScenario::Grid22:     return TEXT("grid_22");
		case EFormulaScenario::PitComplex: return TEXT("pit_complex");
		case EFormulaScenario::Showcase:   return TEXT("showcase");
		default:                           return TEXT("single_tt");
		}
	}

	inline EFormulaScenario StringToScenario(const FString& Str)
	{
		const FString Lower = Str.ToLower();
		if (Lower == TEXT("pack_5"))      return EFormulaScenario::Pack5;
		if (Lower == TEXT("pack_10"))     return EFormulaScenario::Pack10;
		if (Lower == TEXT("grid_22"))     return EFormulaScenario::Grid22;
		if (Lower == TEXT("pit_complex")) return EFormulaScenario::PitComplex;
		if (Lower == TEXT("showcase"))    return EFormulaScenario::Showcase;
		return EFormulaScenario::SingleTT;
	}

	inline int32 DefaultCarsForScenario(EFormulaScenario Scenario)
	{
		switch (Scenario)
		{
		case EFormulaScenario::SingleTT:   return 1;
		case EFormulaScenario::Pack5:      return 5;
		case EFormulaScenario::Pack10:     return 10;
		case EFormulaScenario::Grid22:     return 22;
		case EFormulaScenario::PitComplex: return 22;
		case EFormulaScenario::Showcase:   return 1;
		default:                           return 1;
		}
	}

	inline float StartDistMForScenario(EFormulaScenario Scenario)
	{
		switch (Scenario)
		{
		case EFormulaScenario::PitComplex: return 2020.0f;
		case EFormulaScenario::Showcase:   return 30.0f;
		default:                           return 0.0f;
		}
	}
}
