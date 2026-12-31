// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaBenchmarkSubsystem.h"
#include "FormulaBenchmarkModule.h"
#include "FormulaCameraRig.h"
#include "FormulaCarActor.h"
#include "FormulaCoordUtils.h"
#include "FormulaEnvironmentManager.h"
#include "FormulaRaceManager.h"
#include "FormulaTrackManager.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "DynamicRHI.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "HAL/PlatformProcess.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/GameUserSettings.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformFileManager.h"
#include "HAL/PlatformMemory.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformTime.h"
#include "InputCoreTypes.h"
#include "Misc/App.h"
#include "Misc/CommandLine.h"
#include "Misc/DateTime.h"
#include "Misc/EngineVersion.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "RHI.h"
#include "RHIStats.h"
#include "RenderCore.h"
#include "RenderingThread.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "UnrealClient.h"
#include "Widgets/SWindow.h"

namespace
{
	// Safe helper supporting scalar, raw C-array, and TStaticArray forms of GNumDrawCallsRHI / GNumPrimitivesDrawnRHI
	template <typename T>
	uint32 ExtractRhiCounter(const T& Value)
	{
		if constexpr (requires { Value[0]; })
		{
			return static_cast<uint32>(Value[0]);
		}
		else
		{
			return static_cast<uint32>(Value);
		}
	}

	// Safe C++20 VRAM extractor resilient across UE 5.5 / 5.6 / 5.7 FTextureMemoryStats layout changes
	template <typename TStats>
	double ExtractAllocatedVramMB(const TStats& Stats)
	{
		if constexpr (requires { Stats.AllocatedMemorySize; })
		{
			if (Stats.AllocatedMemorySize > 0)
			{
				return static_cast<double>(Stats.AllocatedMemorySize) / (1024.0 * 1024.0);
			}
		}
		if constexpr (requires { Stats.StreamingMemorySize; })
		{
			if (Stats.StreamingMemorySize > 0)
			{
				return static_cast<double>(Stats.StreamingMemorySize) / (1024.0 * 1024.0);
			}
		}
		if constexpr (requires { Stats.TotalGraphicsMemory; })
		{
			if (Stats.TotalGraphicsMemory > 0)
			{
				return static_cast<double>(Stats.TotalGraphicsMemory) / (1024.0 * 1024.0);
			}
		}
		return 0.0;
	}

	double QueryEngineVramUsageMB()
	{
		if (GDynamicRHI == nullptr)
		{
			return 0.0;
		}
		FTextureMemoryStats MemStats;
		RHIGetTextureMemoryStats(MemStats);
		return ExtractAllocatedVramMB(MemStats);
	}

	double ComputePercentileSorted(const TArray<double>& SortedAsc, double Fraction01)
	{
		if (SortedAsc.Num() == 0)
		{
			return 0.0;
		}
		const double Clamped = FMath::Clamp(Fraction01, 0.0, 1.0);
		const double IndexF = Clamped * static_cast<double>(SortedAsc.Num() - 1);
		const int32 Lo = FMath::FloorToInt(IndexF);
		const int32 Hi = FMath::Min(Lo + 1, SortedAsc.Num() - 1);
		const double Frac = IndexF - static_cast<double>(Lo);
		return FMath::Lerp(SortedAsc[Lo], SortedAsc[Hi], Frac);
	}

	/**
	 * Tokenizes raw Windows command line respecting double-quoted values
	 * so paths with spaces (e.g. --output-dir "D:\My Runs\run1") parse cleanly.
	 */
	void TokenizeCommandLine(const FString& CmdLine, TArray<FString>& OutTokens)
	{
		OutTokens.Reset();
		FString Current;
		bool bInQuotes = false;

		for (int32 i = 0; i < CmdLine.Len(); ++i)
		{
			const TCHAR Ch = CmdLine[i];
			if (Ch == TEXT('"'))
			{
				bInQuotes = !bInQuotes;
				continue;
			}
			if (FChar::IsWhitespace(Ch) && !bInQuotes)
			{
				if (!Current.IsEmpty())
				{
					OutTokens.Add(Current);
					Current.Empty();
				}
			}
			else
			{
				Current.AppendChar(Ch);
			}
		}
		if (!Current.IsEmpty())
		{
			OutTokens.Add(Current);
		}
	}
}

void UFormulaBenchmarkSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	SubsystemInitWallTimeS = FPlatformTime::Seconds();
	Phase = EBenchmarkPhase::WaitingForWorld;
	bWorldReady = false;

	ParseBenchmarkCommandLine(FCommandLine::Get());

	// Auto-exit standalone runs when invoked with explicit benchmark CLI args or outside Editor
#if WITH_EDITOR
	bShouldAutoExit = Config.bHasExplicitBenchmarkArgs && !GIsEditor;
#else
	bShouldAutoExit = Config.bHasExplicitBenchmarkArgs;
#endif

	UE_LOG(LogFormulaBenchmark, Log,
		TEXT("FormulaBenchmarkSubsystem initialized: scenario=%s weather=%s cars=%d camera=%s quality=%s ablation=%s res=%dx%d warmup=%.1fs dur=%.1fs seed=%d cpu_load=%d shots=%d out='%s'"),
		*FFormulaEnumUtils::ScenarioToString(Config.Scenario),
		*FFormulaEnumUtils::WeatherToString(Config.Weather),
		Config.CarCount,
		*FFormulaEnumUtils::CameraToString(Config.Camera),
		*FFormulaEnumUtils::QualityToString(Config.Quality),
		*FFormulaEnumUtils::AblationToString(Config.Ablation),
		Config.Width, Config.Height,
		Config.WarmupSeconds, Config.DurationSeconds,
		Config.Seed,
		Config.bCpuSimLoad ? 1 : 0,
		Config.bCaptureShots ? 1 : 0,
		*Config.OutputDir);
}

void UFormulaBenchmarkSubsystem::Deinitialize()
{
	bWorldReady = false;
	ActiveWorld.Reset();
	Super::Deinitialize();
}

void UFormulaBenchmarkSubsystem::ParseBenchmarkCommandLine(const FString& CmdLine)
{
	TArray<FString> Tokens;
	TokenizeCommandLine(CmdLine, Tokens);

	TMap<FString, FString> ArgMap;
	for (int32 i = 0; i < Tokens.Num(); ++i)
	{
		const FString& Tok = Tokens[i];
		if (!Tok.StartsWith(TEXT("-")))
		{
			continue;
		}

		// Strip leading '-' or '--'
		FString Stripped = Tok;
		while (Stripped.StartsWith(TEXT("-")))
		{
			Stripped.RightChopInline(1);
		}
		if (Stripped.IsEmpty())
		{
			continue;
		}

		FString Key;
		FString Val;
		if (Stripped.Split(TEXT("="), &Key, &Val))
		{
			ArgMap.Add(Key.ToLower(), Val);
		}
		else
		{
			Key = Stripped.ToLower();
			if (i + 1 < Tokens.Num() && !Tokens[i + 1].StartsWith(TEXT("-")))
			{
				ArgMap.Add(Key, Tokens[i + 1]);
				++i;
			}
			else
			{
				ArgMap.Add(Key, TEXT("1"));
			}
		}
	}

	auto HasAny = [&ArgMap](const TCHAR* Key) -> bool { return ArgMap.Contains(Key); };
	auto GetVal = [&ArgMap](const TCHAR* Key, FString& Out) -> bool
	{
		if (const FString* Found = ArgMap.Find(Key))
		{
			Out = *Found;
			return true;
		}
		return false;
	};

	FString Value;
	if (GetVal(TEXT("scenario"), Value))
	{
		Config.Scenario = FFormulaEnumUtils::StringToScenario(Value);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("weather"), Value))
	{
		Config.Weather = FFormulaEnumUtils::StringToWeather(Value);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("cars"), Value))
	{
		Config.CarCount = FMath::Clamp(FCString::Atoi(*Value), 1, 22);
		Config.bCarsExplicitlySpecified = true;
		Config.bHasExplicitBenchmarkArgs = true;
	}
	else
	{
		Config.CarCount = FFormulaEnumUtils::DefaultCarsForScenario(Config.Scenario);
	}
	if (GetVal(TEXT("camera"), Value))
	{
		Config.Camera = FFormulaEnumUtils::StringToCamera(Value);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("quality"), Value))
	{
		Config.Quality = FFormulaEnumUtils::StringToQuality(Value);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("ablation"), Value))
	{
		Config.Ablation = FFormulaEnumUtils::StringToAblation(Value);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("width"), Value) || GetVal(TEXT("resx"), Value))
	{
		Config.Width = FMath::Clamp(FCString::Atoi(*Value), 640, 7680);
	}
	if (GetVal(TEXT("height"), Value) || GetVal(TEXT("resy"), Value))
	{
		Config.Height = FMath::Clamp(FCString::Atoi(*Value), 360, 4320);
	}
	if (GetVal(TEXT("warmup"), Value))
	{
		Config.WarmupSeconds = FMath::Max(FCString::Atof(*Value), 0.0f);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("duration"), Value))
	{
		Config.DurationSeconds = FMath::Max(FCString::Atof(*Value), 0.0f);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("seed"), Value))
	{
		Config.Seed = FCString::Atoi(*Value);
	}
	if (GetVal(TEXT("cpu-sim-load"), Value) || GetVal(TEXT("cpu_sim_load"), Value))
	{
		Config.bCpuSimLoad = (FCString::Atoi(*Value) != 0) || Value.Equals(TEXT("true"), ESearchCase::IgnoreCase);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("capture-shots"), Value) || GetVal(TEXT("capture_shots"), Value))
	{
		Config.bCaptureShots = (FCString::Atoi(*Value) != 0) || Value.Equals(TEXT("true"), ESearchCase::IgnoreCase);
		Config.bHasExplicitBenchmarkArgs = true;
	}
	if (GetVal(TEXT("output-dir"), Value) || GetVal(TEXT("output_dir"), Value))
	{
		Config.OutputDir = Value;
		Config.bHasExplicitBenchmarkArgs = true;
	}
	bForceWindowedMode = HasAny(TEXT("windowed")) || Config.bCaptureShots;

	if (Config.OutputDir.IsEmpty())
	{
		const FString Timestamp = FDateTime::Now().ToString(TEXT("%Y%m%d_%H%M%S"));
		Config.OutputDir = FPaths::ConvertRelativePathToFull(
			FPaths::Combine(FPaths::ProjectSavedDir(), TEXT("BenchmarkOutput"), Timestamp));
	}
	else
	{
		Config.OutputDir = FPaths::ConvertRelativePathToFull(Config.OutputDir);
	}

	// Suppress unused lambda warning if HasAny is not called
	(void)HasAny;
}

void UFormulaBenchmarkSubsystem::NotifyWorldStarted(UWorld* World)
{
	if (!World || !World->IsGameWorld())
	{
		return;
	}

	ActiveWorld = World;
	SceneLoadTimeS = FPlatformTime::Seconds() - SubsystemInitWallTimeS;

	ApplyWindowAndResolutionSettings();
	ApplyQualityTierAndAblationCVars();
	DiscoverOrSpawnWorldManagers(World);

	// Configure environment lighting, shadows, volumetric fog/clouds, and MPC_TrackWeather
	if (EnvironmentManager)
	{
		EnvironmentManager->ApplyShadowAndFogForTier(
			Config.Quality, bEffectiveVSM, bEffectiveVolFog, bEffectiveVolClouds);
		EnvironmentManager->ApplyWeatherPreset(Config.Weather);
	}

	// Spawn deterministic racing pack and bind quality/environment parameters
	if (RaceManager && TrackManager)
	{
		RaceManager->SetupRace(TrackManager, Config.Scenario, Config.CarCount, Config.Seed);
		const float Wetness = EnvironmentManager ? EnvironmentManager->GetCurrentWetness() : 0.0f;
		const bool bRainLights = (Config.Weather == EFormulaWeatherPreset::OvercastWet || Config.Weather == EFormulaWeatherPreset::NightRace);
		RaceManager->ApplyEnvironmentToAllCars(Wetness, bRainLights);

		const bool bMirrorOn = (Config.Camera == EFormulaCameraMode::Cockpit || Config.Camera == EFormulaCameraMode::TCam);
		RaceManager->ApplyQualityToAllCars(Config.Quality, bEffectiveClearCoat, bMirrorOn);
	}

	if (Config.bHasExplicitBenchmarkArgs &&
		(!TrackManager || !TrackManager->HasBenchmarkCircuit() || !CameraRig || !EnvironmentManager ||
		 !RaceManager || !RaceManager->GetHeroCar() || !RaceManager->GetHeroCar()->HasBenchmarkMeshes() ||
		 (!Config.bCaptureShots && RaceManager->GetActiveCarCount() != Config.CarCount)))
	{
		UE_LOG(LogFormulaBenchmark, Error, TEXT("Incomplete benchmark scene, grid or circuit."));
		Phase = EBenchmarkPhase::Completed;
		if (bShouldAutoExit) { FPlatformMisc::RequestExitWithStatus(false, 2); }
		return;
	}

	// Configure camera rig & activate as viewport view target
	if (CameraRig)
	{
		CameraRig->SetTargetResolution(Config.Width, Config.Height);
		CameraRig->SetCameraMode(Config.Camera);
		CameraRig->ActivateAsViewTarget();
		if (RaceManager && TrackManager)
		{
			CameraRig->UpdateCameraRig(RaceManager->GetHeroCar(), TrackManager, 0.0f);
		}
	}

	// Disable mileage culling in Showcase or Trackside modes where wide/orbit views inspect distant sectors
	if (TrackManager)
	{
		const bool bEnableCulling = (Config.Camera != EFormulaCameraMode::Showcase && Config.Camera != EFormulaCameraMode::Trackside);
		TrackManager->SetMileageCullingEnabled(bEnableCulling);
	}

	TelemetryFrames.Reset();
	CapturedScreenshotFiles.Reset();
	ReadyQpc = FPlatformTime::Cycles64();
	StartQpc = EndQpc = 0;
	WarmupElapsedS = 0.0;
	CaptureElapsedS = 0.0;
	CapturedFrameCounter = 0;

	if (Config.bCaptureShots)
	{
		LoadScreenshotPlan();
		CurrentShotIndex = 0;
		Phase = EBenchmarkPhase::ScreenshotPrepare;
	}
	else if (Config.bHasExplicitBenchmarkArgs)
	{
		Phase = (Config.WarmupSeconds > 0.0f) ? EBenchmarkPhase::Warmup : EBenchmarkPhase::Capture;
	}
	else
	{
		Phase = EBenchmarkPhase::InteractiveFreeRun;
	}

	bWorldReady = true;
	UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaBenchmarkSubsystem: World started (SceneLoad=%.3fs, Phase=%d)."),
		SceneLoadTimeS, static_cast<int32>(Phase));
}

void UFormulaBenchmarkSubsystem::ApplyWindowAndResolutionSettings()
{
#if !WITH_EDITOR
	if (UGameUserSettings* Settings = GEngine ? GEngine->GetGameUserSettings() : nullptr)
	{
		Settings->SetVSyncEnabled(false);
		Settings->SetFrameRateLimit(0.0f);
		Settings->SetScreenResolution(FIntPoint(Config.Width, Config.Height));
		Settings->SetFullscreenMode(bForceWindowedMode ? EWindowMode::Windowed : EWindowMode::WindowedFullscreen);
		Settings->ApplyResolutionSettings(false);
		Settings->ApplyNonResolutionSettings();
	}
#endif
}

void UFormulaBenchmarkSubsystem::SetCVarInt(const TCHAR* Name, int32 Value)
{
	if (IConsoleVariable* CVar = IConsoleManager::Get().FindConsoleVariable(Name))
	{
		if (CVar->TestFlags(ECVF_ReadOnly))
		{
			UE_LOG(LogFormulaBenchmark, Verbose, TEXT("Read-only startup CVar: %s"), Name);
			return;
		}
		CVar->Set(Value, ECVF_SetByConsole);
	}
}

void UFormulaBenchmarkSubsystem::SetCVarFloat(const TCHAR* Name, float Value)
{
	if (IConsoleVariable* CVar = IConsoleManager::Get().FindConsoleVariable(Name))
	{
		if (CVar->TestFlags(ECVF_ReadOnly))
		{
			UE_LOG(LogFormulaBenchmark, Verbose, TEXT("Read-only startup CVar: %s"), Name);
			return;
		}
		CVar->Set(Value, ECVF_SetByConsole);
	}
}

void UFormulaBenchmarkSubsystem::ApplyQualityTierAndAblationCVars()
{
	// 1. Mandatory benchmark protocol baselines (Configs/benchmark_matrix.json)
	SetCVarInt(TEXT("r.VSync"), 0);
	SetCVarFloat(TEXT("t.MaxFPS"), 0.0f);
	SetCVarFloat(TEXT("r.ScreenPercentage"), 100.0f);
	SetCVarInt(TEXT("r.DynamicRes.OperationMode"), 0);
	SetCVarInt(TEXT("r.DefaultFeature.MotionBlur"), 0);
	SetCVarInt(TEXT("r.Streaming.PoolSize"), 2400);

	// 2. Apply Quality Tier CVars matching Configs/quality_tiers.json (ue5 block)
	switch (Config.Quality)
	{
	case EFormulaQualityTier::Performance:
		SetCVarInt(TEXT("sg.ShadowQuality"), 0);
		SetCVarInt(TEXT("sg.GlobalIlluminationQuality"), 0);
		SetCVarInt(TEXT("sg.ReflectionQuality"), 0);
		SetCVarInt(TEXT("sg.AntiAliasingQuality"), 0);
		SetCVarInt(TEXT("sg.EffectsQuality"), 0);
		SetCVarInt(TEXT("sg.PostProcessQuality"), 0);
		SetCVarInt(TEXT("r.AntiAliasingMethod"), 2); // TAA
		SetCVarInt(TEXT("r.DynamicGlobalIlluminationMethod"), 0);
		SetCVarInt(TEXT("r.ReflectionMethod"), 0); // Captures only
		SetCVarInt(TEXT("r.Nanite"), 0);
		SetCVarInt(TEXT("r.Shadow.Virtual.Enable"), 0);
		SetCVarInt(TEXT("r.Shadow.MaxResolution"), 2048);
		SetCVarInt(TEXT("r.Shadow.MaxCSMResolution"), 2048);
		SetCVarInt(TEXT("r.Shadow.CSM.MaxCascades"), 2);
		SetCVarInt(TEXT("r.VolumetricCloud"), 0);
		SetCVarInt(TEXT("r.VolumetricFog"), 0);
		SetCVarInt(TEXT("r.AmbientOcclusionLevels"), 0);
		SetCVarInt(TEXT("r.Lumen.HardwareRayTracing"), 0);
		SetCVarFloat(TEXT("r.StaticMeshLODDistanceScale"), 1.25f);
		bEffectiveNanite = false;
		bEffectiveVSM = false;
		bEffectiveLumenGI = false;
		bEffectiveLumenRefl = false;
		bEffectiveHWRT = false;
		bEffectiveVolClouds = false;
		bEffectiveVolFog = false;
		bEffectiveClearCoat = false;
		break;

	case EFormulaQualityTier::Balanced:
		SetCVarInt(TEXT("sg.ShadowQuality"), 1);
		SetCVarInt(TEXT("sg.GlobalIlluminationQuality"), 1);
		SetCVarInt(TEXT("sg.ReflectionQuality"), 1);
		SetCVarInt(TEXT("sg.AntiAliasingQuality"), 1);
		SetCVarInt(TEXT("sg.EffectsQuality"), 1);
		SetCVarInt(TEXT("sg.PostProcessQuality"), 1);
		SetCVarInt(TEXT("r.AntiAliasingMethod"), 4); // TSR Medium
		SetCVarInt(TEXT("r.DynamicGlobalIlluminationMethod"), 0); // None / Baked / SkyLight
		SetCVarInt(TEXT("r.ReflectionMethod"), 2); // SSR + Reflection Captures
		SetCVarInt(TEXT("r.SSR.Quality"), 3);
		SetCVarInt(TEXT("r.Nanite"), 0);
		SetCVarInt(TEXT("r.Shadow.Virtual.Enable"), 0);
		SetCVarInt(TEXT("r.Shadow.MaxResolution"), 2048);
		SetCVarInt(TEXT("r.Shadow.MaxCSMResolution"), 2048);
		SetCVarInt(TEXT("r.Shadow.CSM.MaxCascades"), 4);
		SetCVarInt(TEXT("r.VolumetricCloud"), 0);
		SetCVarInt(TEXT("r.VolumetricFog"), 1);
		SetCVarInt(TEXT("r.AmbientOcclusionLevels"), 2);
		SetCVarInt(TEXT("r.Lumen.HardwareRayTracing"), 0);
		SetCVarFloat(TEXT("r.StaticMeshLODDistanceScale"), 1.0f);
		bEffectiveNanite = false;
		bEffectiveVSM = false;
		bEffectiveLumenGI = false;
		bEffectiveLumenRefl = false;
		bEffectiveHWRT = false;
		bEffectiveVolClouds = false;
		bEffectiveVolFog = true;
		bEffectiveClearCoat = true;
		break;

	case EFormulaQualityTier::Quality:
		SetCVarInt(TEXT("sg.ShadowQuality"), 2);
		SetCVarInt(TEXT("sg.GlobalIlluminationQuality"), 2);
		SetCVarInt(TEXT("sg.ReflectionQuality"), 2);
		SetCVarInt(TEXT("sg.AntiAliasingQuality"), 2);
		SetCVarInt(TEXT("sg.EffectsQuality"), 2);
		SetCVarInt(TEXT("sg.PostProcessQuality"), 2);
		SetCVarInt(TEXT("r.AntiAliasingMethod"), 4); // TSR High
		SetCVarInt(TEXT("r.DynamicGlobalIlluminationMethod"), 1); // Lumen SWRT
		SetCVarInt(TEXT("r.ReflectionMethod"), 1); // Lumen SWRT
		SetCVarInt(TEXT("r.Nanite"), 1);
		SetCVarInt(TEXT("r.Shadow.Virtual.Enable"), 1);
		SetCVarInt(TEXT("r.VolumetricCloud"), 1);
		SetCVarInt(TEXT("r.VolumetricFog"), 1);
		SetCVarInt(TEXT("r.AmbientOcclusionLevels"), 3);
		SetCVarInt(TEXT("r.Lumen.HardwareRayTracing"), 0);
		SetCVarFloat(TEXT("r.StaticMeshLODDistanceScale"), 1.0f);
		bEffectiveNanite = true;
		bEffectiveVSM = true;
		bEffectiveLumenGI = true;
		bEffectiveLumenRefl = true;
		bEffectiveHWRT = false;
		bEffectiveVolClouds = true;
		bEffectiveVolFog = true;
		bEffectiveClearCoat = true;
		break;

	case EFormulaQualityTier::Ultra:
		SetCVarInt(TEXT("sg.ShadowQuality"), 3);
		SetCVarInt(TEXT("sg.GlobalIlluminationQuality"), 3);
		SetCVarInt(TEXT("sg.ReflectionQuality"), 3);
		SetCVarInt(TEXT("sg.AntiAliasingQuality"), 3);
		SetCVarInt(TEXT("sg.EffectsQuality"), 3);
		SetCVarInt(TEXT("sg.PostProcessQuality"), 3);
		SetCVarInt(TEXT("r.AntiAliasingMethod"), 4); // TSR Epic
		SetCVarInt(TEXT("r.DynamicGlobalIlluminationMethod"), 1); // Lumen HWRT
		SetCVarInt(TEXT("r.ReflectionMethod"), 1); // Lumen HWRT
		SetCVarInt(TEXT("r.Nanite"), 1);
		SetCVarInt(TEXT("r.Shadow.Virtual.Enable"), 1);
		SetCVarInt(TEXT("r.VolumetricCloud"), 1);
		SetCVarInt(TEXT("r.VolumetricFog"), 1);
		SetCVarInt(TEXT("r.AmbientOcclusionLevels"), 3);
		SetCVarInt(TEXT("r.Lumen.HardwareRayTracing"), 1);
		SetCVarFloat(TEXT("r.StaticMeshLODDistanceScale"), 0.8f);
		bEffectiveNanite = true;
		bEffectiveVSM = true;
		bEffectiveLumenGI = true;
		bEffectiveLumenRefl = true;
		bEffectiveHWRT = true;
		bEffectiveVolClouds = true;
		bEffectiveVolFog = true;
		bEffectiveClearCoat = true;
		break;
	}

	// 3. Apply Ablation overrides matching ALL 8 cases in Configs/ablation_matrix.json (ue5)
	switch (Config.Ablation)
	{
	case EFormulaAblationMode::None:
		break;

	case EFormulaAblationMode::NoLumenGI:
		SetCVarInt(TEXT("r.DynamicGlobalIlluminationMethod"), 0);
		bEffectiveLumenGI = false;
		break;

	case EFormulaAblationMode::NoLumenRefl:
		SetCVarInt(TEXT("r.ReflectionMethod"), 2); // SSR + Reflection Captures fallback
		SetCVarInt(TEXT("r.SSR.Quality"), 3);
		bEffectiveLumenRefl = false;
		break;

	case EFormulaAblationMode::NoLumenBoth:
		SetCVarInt(TEXT("r.DynamicGlobalIlluminationMethod"), 0);
		SetCVarInt(TEXT("r.ReflectionMethod"), 2);
		SetCVarInt(TEXT("r.SSR.Quality"), 3);
		bEffectiveLumenGI = false;
		bEffectiveLumenRefl = false;
		break;

	case EFormulaAblationMode::NoVSM:
		SetCVarInt(TEXT("r.Shadow.Virtual.Enable"), 0);
		SetCVarInt(TEXT("r.Shadow.MaxResolution"), 4096);
		SetCVarInt(TEXT("r.Shadow.MaxCSMResolution"), 4096);
		SetCVarInt(TEXT("r.Shadow.CSM.MaxCascades"), 4);
		bEffectiveVSM = false;
		break;

	case EFormulaAblationMode::NoNaniteVSM:
		// Coupled runtime change: Nanite OFF + VSM OFF -> Traditional LOD meshes + CSM
		SetCVarInt(TEXT("r.Nanite"), 0);
		SetCVarInt(TEXT("r.Shadow.Virtual.Enable"), 0);
		SetCVarInt(TEXT("r.Shadow.MaxResolution"), 4096);
		SetCVarInt(TEXT("r.Shadow.MaxCSMResolution"), 4096);
		SetCVarInt(TEXT("r.Shadow.CSM.MaxCascades"), 4);
		bEffectiveNanite = false;
		bEffectiveVSM = false;
		break;

	case EFormulaAblationMode::NoVolClouds:
		SetCVarInt(TEXT("r.VolumetricCloud"), 0);
		bEffectiveVolClouds = false;
		break;

	case EFormulaAblationMode::HWRTOn:
		SetCVarInt(TEXT("r.Lumen.HardwareRayTracing"), 1);
		bEffectiveHWRT = true;
		break;
	}

	UE_LOG(LogFormulaBenchmark, Log,
		TEXT("Requested CVars [Quality=%s, Ablation=%s]: Nanite=%d VSM=%d LumenGI=%d LumenRefl=%d HWRT=%d VolClouds=%d VolFog=%d"),
		*FFormulaEnumUtils::QualityToString(Config.Quality),
		*FFormulaEnumUtils::AblationToString(Config.Ablation),
		bEffectiveNanite ? 1 : 0, bEffectiveVSM ? 1 : 0, bEffectiveLumenGI ? 1 : 0,
		bEffectiveLumenRefl ? 1 : 0, bEffectiveHWRT ? 1 : 0, bEffectiveVolClouds ? 1 : 0, bEffectiveVolFog ? 1 : 0);
}

void UFormulaBenchmarkSubsystem::DiscoverOrSpawnWorldManagers(UWorld* World)
{
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

	TrackManager = nullptr;
	for (TActorIterator<AFormulaTrackManager> It(World); It; ++It) { TrackManager = *It; break; }
	if (!TrackManager)
	{
		TrackManager = World->SpawnActor<AFormulaTrackManager>(AFormulaTrackManager::StaticClass(), FTransform::Identity, Params);
	}
	if (TrackManager && !TrackManager->IsCircuitLoaded())
	{
		TrackManager->LoadCircuitData();
		TrackManager->DiscoverTaggedSectorActors();
	}

	EnvironmentManager = nullptr;
	for (TActorIterator<AFormulaEnvironmentManager> It(World); It; ++It) { EnvironmentManager = *It; break; }
	if (!EnvironmentManager)
	{
		EnvironmentManager = World->SpawnActor<AFormulaEnvironmentManager>(AFormulaEnvironmentManager::StaticClass(), FTransform::Identity, Params);
	}
	if (EnvironmentManager)
	{
		EnvironmentManager->LoadWeatherPresets();
		EnvironmentManager->DiscoverOrSpawnEnvironmentActors(TrackManager);
	}

	RaceManager = nullptr;
	for (TActorIterator<AFormulaRaceManager> It(World); It; ++It) { RaceManager = *It; break; }
	if (!RaceManager)
	{
		RaceManager = World->SpawnActor<AFormulaRaceManager>(AFormulaRaceManager::StaticClass(), FTransform::Identity, Params);
	}
	if (RaceManager)
	{
		RaceManager->LoadTeamsLiveries();
	}

	CameraRig = nullptr;
	for (TActorIterator<AFormulaCameraRig> It(World); It; ++It) { CameraRig = *It; break; }
	if (!CameraRig)
	{
		CameraRig = World->SpawnActor<AFormulaCameraRig>(AFormulaCameraRig::StaticClass(), FTransform::Identity, Params);
	}
	if (CameraRig)
	{
		CameraRig->LoadCameraProfiles();
	}
}

void UFormulaBenchmarkSubsystem::BuildDefaultScreenshotPlan()
{
	// Exact 10-shot screenshot plan from Configs/benchmark_matrix.json
	ScreenshotPlan = {
		{ TEXT("01_sunny_cockpit"),   EFormulaWeatherPreset::SunnyNoon,   EFormulaCameraMode::Cockpit,  1,   180.0f },
		{ TEXT("02_sunny_tcam"),      EFormulaWeatherPreset::SunnyNoon,   EFormulaCameraMode::TCam,     1,   180.0f },
		{ TEXT("03_sunny_chase"),     EFormulaWeatherPreset::SunnyNoon,   EFormulaCameraMode::Chase,    1,   180.0f },
		{ TEXT("04_car_showcase"),    EFormulaWeatherPreset::SunnyNoon,   EFormulaCameraMode::Showcase, 1,    30.0f },
		{ TEXT("05_sunset_straight"), EFormulaWeatherPreset::SunsetDusk,  EFormulaCameraMode::TCam,     1,   260.0f },
		{ TEXT("06_tree_shadows"),    EFormulaWeatherPreset::SunnyNoon,   EFormulaCameraMode::TCam,     1,   980.0f },
		{ TEXT("07_wet_track"),       EFormulaWeatherPreset::OvercastWet, EFormulaCameraMode::TCam,     5,   240.0f },
		{ TEXT("08_night_race"),      EFormulaWeatherPreset::NightRace,   EFormulaCameraMode::TCam,    10,  2120.0f },
		{ TEXT("09_grid_22_start"),   EFormulaWeatherPreset::SunnyNoon,   EFormulaCameraMode::TCam,    22,    15.0f },
		{ TEXT("10_high_speed_320"),  EFormulaWeatherPreset::SunnyNoon,   EFormulaCameraMode::TCam,     5,   520.0f }
	};
}

void UFormulaBenchmarkSubsystem::LoadScreenshotPlan()
{
	BuildDefaultScreenshotPlan();

	const FString FilePath = FFormulaCoordUtils::ResolveBenchmarkDataFile(TEXT("Configs/benchmark_matrix.json"));
	FString RawJson;
	if (!FFileHelper::LoadFileToString(RawJson, *FilePath))
	{
		return;
	}

	TSharedPtr<FJsonObject> RootObj;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(RawJson);
	if (!FJsonSerializer::Deserialize(Reader, RootObj) || !RootObj.IsValid())
	{
		return;
	}

	const TArray<TSharedPtr<FJsonValue>>* PlanArr = nullptr;
	if (!RootObj->TryGetArrayField(TEXT("screenshot_capture_plan"), PlanArr) || !PlanArr || PlanArr->Num() == 0)
	{
		return;
	}

	ScreenshotPlan.Reset();
	for (const TSharedPtr<FJsonValue>& Val : *PlanArr)
	{
		const TSharedPtr<FJsonObject>* ObjPtr = nullptr;
		if (!Val.IsValid() || !Val->TryGetObject(ObjPtr) || !ObjPtr || !(*ObjPtr).IsValid())
		{
			continue;
		}
		const TSharedPtr<FJsonObject>& Obj = *ObjPtr;
		FFormulaScreenshotShot Shot;
		Obj->TryGetStringField(TEXT("id"), Shot.Id);
		FString WeatherStr, CamStr;
		if (Obj->TryGetStringField(TEXT("weather"), WeatherStr)) Shot.Weather = FFormulaEnumUtils::StringToWeather(WeatherStr);
		if (Obj->TryGetStringField(TEXT("camera"), CamStr))      Shot.Camera = FFormulaEnumUtils::StringToCamera(CamStr);
		Obj->TryGetNumberField(TEXT("cars"), Shot.CarCount);
		double DistVal = 180.0;
		if (Obj->TryGetNumberField(TEXT("track_dist_m"), DistVal)) Shot.TrackDistM = static_cast<float>(DistVal);
		ScreenshotPlan.Add(Shot);
	}
}

TStatId UFormulaBenchmarkSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UFormulaBenchmarkSubsystem, STATGROUP_Tickables);
}

bool UFormulaBenchmarkSubsystem::IsTickable() const
{
	return !IsTemplate() && bWorldReady && ActiveWorld.IsValid() && ActiveWorld->IsGameWorld()
		&& Phase != EBenchmarkPhase::Completed && Phase != EBenchmarkPhase::WaitingForWorld;
}

UWorld* UFormulaBenchmarkSubsystem::GetTickableGameObjectWorld() const
{
	return ActiveWorld.Get();
}

void UFormulaBenchmarkSubsystem::Tick(float DeltaTime)
{
	if (!IsTickable())
	{
		return;
	}

	// Optional synthetic CPU simulation workload (--cpu-sim-load 1) for cross-engine CPU headroom comparison
	if (Config.bCpuSimLoad && (Phase == EBenchmarkPhase::Warmup || Phase == EBenchmarkPhase::Capture))
	{
		ExecuteSyntheticCpuSimLoad();
	}

	if (Phase == EBenchmarkPhase::ScreenshotPrepare ||
		Phase == EBenchmarkPhase::ScreenshotSettle ||
		Phase == EBenchmarkPhase::ScreenshotFlush)
	{
		AdvanceScreenshotPipeline();
		return;
	}

	if (Phase == EBenchmarkPhase::InteractiveFreeRun)
	{
		PollInteractiveInput();
	}

	// Advance deterministic race simulation, track sector streaming, and camera rig
	if (RaceManager)
	{
		if (Phase == EBenchmarkPhase::Capture)
		{
			if (StartQpc == 0)
			{
				RaceManager->ResetReplay();
				StartQpc = FPlatformTime::Cycles64();
			}
			EndQpc = FPlatformTime::Cycles64();
			CaptureElapsedS = FPlatformTime::ToSeconds64(EndQpc - StartQpc);
			RaceManager->SeekReplay(CaptureElapsedS);
		}
		else
		{
			RaceManager->AdvanceSimulation(DeltaTime);
		}
	}
	if (TrackManager && RaceManager)
	{
		TrackManager->UpdateSectorStreaming(RaceManager->GetHeroTrackDistM());
	}
	if (CameraRig && RaceManager)
	{
		CameraRig->UpdateCameraRig(RaceManager->GetHeroCar(), TrackManager, DeltaTime);
	}

	if (Phase == EBenchmarkPhase::Warmup)
	{
		WarmupElapsedS = FPlatformTime::ToSeconds64(FPlatformTime::Cycles64() - ReadyQpc);
		if (WarmupElapsedS >= static_cast<double>(Config.WarmupSeconds))
		{
			UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaBenchmarkSubsystem: Warmup complete (%.2fs). Starting capture (%.1fs)..."),
				WarmupElapsedS, Config.DurationSeconds);
			CaptureElapsedS = 0.0;
			CapturedFrameCounter = 0;
			TelemetryFrames.Reserve(FMath::CeilToInt(Config.DurationSeconds * 180.0f));
			Phase = EBenchmarkPhase::Capture;
		}
	}
	else if (Phase == EBenchmarkPhase::Capture)
	{
		RecordFrameTelemetry(DeltaTime);

		if (CaptureElapsedS >= static_cast<double>(Config.DurationSeconds))
		{
			Phase = EBenchmarkPhase::Finalizing;
			const bool bSaved = FinalizeAndWriteOutputs();
			Phase = EBenchmarkPhase::Completed;

			if (bShouldAutoExit)
			{
				UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaBenchmarkSubsystem: Benchmark complete. Requesting clean exit."));
				FPlatformMisc::RequestExitWithStatus(false, bSaved ? 0 : 1);
			}
		}
	}
}

void UFormulaBenchmarkSubsystem::ExecuteSyntheticCpuSimLoad()
{
	// Deterministic fixed-cost 22-car 4-wheel Pacejka slip + aerodynamic downforce + pairwise slipstream wake solver.
	// Matches cross-engine synthetic CPU headroom workload specification.
	constexpr int32 SimCars = 22;
	constexpr int32 SubSteps = 8;
	double Acc = 0.0;

	for (int32 Step = 0; Step < SubSteps; ++Step)
	{
		const double StepPhase = static_cast<double>(Step) * 0.125 + CaptureElapsedS;
		for (int32 Car = 0; Car < SimCars; ++Car)
		{
			const double SpeedMps = 45.0 + 38.0 * FMath::Sin(StepPhase + static_cast<double>(Car) * 0.37);
			const double DynamicPressure = 0.5 * 1.225 * SpeedMps * SpeedMps;
			const double DownforceN = DynamicPressure * 3.45;
			const double DragN = DynamicPressure * 0.88;
			const double WheelLoadN = (798.0 * 9.81 + DownforceN) * 0.25;

			for (int32 Wheel = 0; Wheel < 4; ++Wheel)
			{
				const double SlipAngle = 0.06 * FMath::Cos(StepPhase * 1.7 + static_cast<double>(Car * 4 + Wheel));
				const double SlipRatio = 0.04 * FMath::Sin(StepPhase * 2.1 + static_cast<double>(Wheel));
				// Magic Formula tire forces
				const double Fy = WheelLoadN * 1.62 * FMath::Sin(1.35 * FMath::Atan(11.4 * SlipAngle - 0.97 * (11.4 * SlipAngle - FMath::Atan(11.4 * SlipAngle))));
				const double Fx = WheelLoadN * 1.75 * FMath::Sin(1.65 * FMath::Atan(10.2 * SlipRatio));
				Acc += (Fy + Fx) * 1e-6;
			}

			// Pairwise aero slipstream / dirty-air wake interaction across all 22 cars
			for (int32 Other = 0; Other < SimCars; ++Other)
			{
				if (Other == Car) continue;
				const double GapM = FMath::Abs(static_cast<double>(Car - Other)) * 9.5 + 1.0;
				const double WakeFactor = FMath::Exp(-GapM * 0.045) * DragN;
				Acc += WakeFactor * 1e-7;
			}
		}
	}

	CpuSimWorkloadSink = Acc;
}

void UFormulaBenchmarkSubsystem::RecordFrameTelemetry(float DeltaTime)
{
	FFormulaFrameTelemetry Row;
	Row.FrameIdx = CapturedFrameCounter++;
	Row.SimTimeS = CaptureElapsedS;
	Row.TrackDistM = RaceManager ? static_cast<double>(RaceManager->GetHeroTrackDistM()) : 0.0;
	Row.SpeedKmh = RaceManager ? static_cast<double>(RaceManager->GetHeroSpeedKmh()) : 0.0;

	// Official UE5 timing & RHI counters
	Row.FrameTimeMs = FApp::GetDeltaTime() * 1000.0;
	if (Row.FrameTimeMs <= 0.0)
	{
		Row.FrameTimeMs = static_cast<double>(DeltaTime) * 1000.0;
	}
	Row.CpuTimeMs = FPlatformTime::ToMilliseconds(GGameThreadTime);
	Row.RenderThreadMs = FPlatformTime::ToMilliseconds(GRenderThreadTime);
	Row.GpuTimeMs = FPlatformTime::ToMilliseconds(RHIGetGPUFrameCycles(0));
	Row.DrawCalls = ExtractRhiCounter(GNumDrawCallsRHI);
	Row.Triangles = ExtractRhiCounter(GNumPrimitivesDrawnRHI);

	const FPlatformMemoryStats MemStats = FPlatformMemory::GetStats();
	Row.RamMB = static_cast<double>(MemStats.UsedPhysical) / (1024.0 * 1024.0);
	Row.VramMB = QueryEngineVramUsageMB();

	TelemetryFrames.Add(Row);
}

void UFormulaBenchmarkSubsystem::AdvanceScreenshotPipeline()
{
	if (Phase == EBenchmarkPhase::ScreenshotPrepare)
	{
		if (!ScreenshotPlan.IsValidIndex(CurrentShotIndex))
		{
			Phase = EBenchmarkPhase::Finalizing;
			const bool bSaved = FinalizeAndWriteOutputs();
			Phase = EBenchmarkPhase::Completed;
			if (bShouldAutoExit)
			{
				FPlatformMisc::RequestExitWithStatus(false, bSaved ? 0 : 1);
			}
			return;
		}

		const FFormulaScreenshotShot& Shot = ScreenshotPlan[CurrentShotIndex];
		UE_LOG(LogFormulaBenchmark, Log, TEXT("Preparing screenshot [%d/%d]: %s (weather=%s, cam=%s, cars=%d, dist=%.1fm)"),
			CurrentShotIndex + 1, ScreenshotPlan.Num(), *Shot.Id,
			*FFormulaEnumUtils::WeatherToString(Shot.Weather),
			*FFormulaEnumUtils::CameraToString(Shot.Camera),
			Shot.CarCount, Shot.TrackDistM);

		if (EnvironmentManager)
		{
			EnvironmentManager->ApplyWeatherPreset(Shot.Weather);
		}

		const bool bStaticShowcase = (Shot.Camera == EFormulaCameraMode::Showcase);
		if (RaceManager && TrackManager)
		{
			RaceManager->TeleportPackToDistance(Shot.TrackDistM, Shot.CarCount, bStaticShowcase);
			const float Wetness = EnvironmentManager ? EnvironmentManager->GetCurrentWetness() : 0.0f;
			const bool bRainLights = (Shot.Weather == EFormulaWeatherPreset::OvercastWet || Shot.Weather == EFormulaWeatherPreset::NightRace);
			RaceManager->ApplyEnvironmentToAllCars(Wetness, bRainLights);

			const bool bMirrorOn = (Shot.Camera == EFormulaCameraMode::Cockpit || Shot.Camera == EFormulaCameraMode::TCam);
			RaceManager->ApplyQualityToAllCars(Config.Quality, bEffectiveClearCoat, bMirrorOn);
		}

		if (TrackManager)
		{
			TrackManager->SetMileageCullingEnabled(!bStaticShowcase && Shot.Camera != EFormulaCameraMode::Trackside);
			TrackManager->UpdateSectorStreaming(Shot.TrackDistM);
		}

		if (CameraRig && RaceManager)
		{
			CameraRig->SetCameraMode(Shot.Camera);
			CameraRig->SetShowcaseOrbitFrozen(bStaticShowcase, 38.0f);
			CameraRig->ActivateAsViewTarget();
			CameraRig->UpdateCameraRig(RaceManager->GetHeroCar(), TrackManager, 0.0f);
		}

		// Wait 24 frames so TSR history, Lumen surface cache, SkyLight recapture & exposure settle cleanly
		ShotFrameCountdown = 24;
		Phase = EBenchmarkPhase::ScreenshotSettle;
	}
	else if (Phase == EBenchmarkPhase::ScreenshotSettle)
	{
		if (CameraRig && RaceManager)
		{
			CameraRig->UpdateCameraRig(RaceManager->GetHeroCar(), TrackManager, 0.0f);
		}

		if (--ShotFrameCountdown <= 0)
		{
			const FFormulaScreenshotShot& Shot = ScreenshotPlan[CurrentShotIndex];
			const FString ShotsDir = FPaths::Combine(Config.OutputDir, TEXT("Screenshots"));
			IPlatformFile& PF = FPlatformFileManager::Get().GetPlatformFile();
			PF.CreateDirectoryTree(*ShotsDir);

			PendingScreenshotPath = FPaths::Combine(ShotsDir, Shot.Id + TEXT(".png"));
			FScreenshotRequest::RequestScreenshot(PendingScreenshotPath, false, false);
			CapturedScreenshotFiles.Add(PendingScreenshotPath);

			UE_LOG(LogFormulaBenchmark, Log, TEXT("Requested deterministic screenshot -> '%s'"), *PendingScreenshotPath);
			ShotFrameCountdown = 6; // Allow async screenshot writer to flush PNG
			Phase = EBenchmarkPhase::ScreenshotFlush;
		}
	}
	else if (Phase == EBenchmarkPhase::ScreenshotFlush)
	{
		if (--ShotFrameCountdown <= 0)
		{
			++CurrentShotIndex;
			Phase = EBenchmarkPhase::ScreenshotPrepare;
		}
	}
}

bool UFormulaBenchmarkSubsystem::FinalizeAndWriteOutputs()
{
	IPlatformFile& PF = FPlatformFileManager::Get().GetPlatformFile();
	PF.CreateDirectoryTree(*Config.OutputDir);

	bool bCsvSaved = Config.bCaptureShots;
	if (TelemetryFrames.Num() > 0)
	{
		const FString CsvPath = FPaths::Combine(Config.OutputDir, TEXT("engine_frames.csv"));
		bCsvSaved = WriteTelemetryCsv(CsvPath);
	}

	const FString SummaryPath = FPaths::Combine(Config.OutputDir, TEXT("run_summary.json"));
	return WriteRunSummaryJson(SummaryPath) && bCsvSaved;
}

bool UFormulaBenchmarkSubsystem::WriteTelemetryCsv(const FString& FilePath) const
{
	FString Csv;
	Csv.Reserve(TelemetryFrames.Num() * 110 + 256);

	// Exact 12 telemetry CSV columns required by Configs/benchmark_matrix.json
	Csv += TEXT("frame_idx,sim_time_s,track_dist_m,speed_kmh,frame_time_ms,cpu_time_ms,gpu_time_ms,render_thread_ms,draw_calls,triangles,ram_mb,vram_mb\n");

	for (const FFormulaFrameTelemetry& Row : TelemetryFrames)
	{
		Csv += FString::Printf(
			TEXT("%d,%.4f,%.3f,%.2f,%.4f,%.4f,%.4f,%.4f,%u,%u,%.2f,%.2f\n"),
			Row.FrameIdx,
			Row.SimTimeS,
			Row.TrackDistM,
			Row.SpeedKmh,
			Row.FrameTimeMs,
			Row.CpuTimeMs,
			Row.GpuTimeMs,
			Row.RenderThreadMs,
			Row.DrawCalls,
			Row.Triangles,
			Row.RamMB,
			Row.VramMB);
	}

	const bool bOk = FFileHelper::SaveStringToFile(Csv, *FilePath, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	UE_LOG(LogFormulaBenchmark, Log, TEXT("Wrote engine_frames.csv (%d rows, ok=%d) -> '%s'"),
		TelemetryFrames.Num(), bOk ? 1 : 0, *FilePath);
	return bOk;
}

bool UFormulaBenchmarkSubsystem::WriteRunSummaryJson(const FString& FilePath) const
{
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();

	Root->SetStringField(TEXT("engine"), TEXT("UnrealEngine5"));
	Root->SetStringField(TEXT("engine_version"), FEngineVersion::Current().ToString());
	Root->SetStringField(TEXT("rhi_name"), GDynamicRHI ? FString(GDynamicRHI->GetName()) : TEXT("Unknown"));
	Root->SetStringField(TEXT("gpu_adapter"), GRHIAdapterName);
	Root->SetStringField(TEXT("timestamp_utc"), FDateTime::UtcNow().ToIso8601());
	Root->SetNumberField(TEXT("scene_load_time_s"), SceneLoadTimeS);

	Root->SetNumberField(TEXT("ready_qpc"), static_cast<double>(ReadyQpc));
	Root->SetNumberField(TEXT("start_qpc"), static_cast<double>(StartQpc));
	Root->SetNumberField(TEXT("end_qpc"), static_cast<double>(EndQpc));
	Root->SetNumberField(TEXT("render_pid"), FPlatformProcess::GetCurrentProcessId());
	FViewport* Viewport = GEngine && GEngine->GameViewport ? GEngine->GameViewport->Viewport : nullptr;
	const FIntPoint Size = Viewport ? Viewport->GetSizeXY() : FIntPoint::ZeroValue;
	const TSharedPtr<SWindow> Window = Viewport ? GEngine->GameViewport->GetWindow() : TSharedPtr<SWindow>();
	Root->SetStringField(TEXT("presentation"), Window.IsValid() && Window->GetWindowMode() == EWindowMode::WindowedFullscreen
		? TEXT("FullScreenWindow") : TEXT("Other"));

	// CLI & Configuration block
	TSharedRef<FJsonObject> CfgObj = MakeShared<FJsonObject>();
	CfgObj->SetStringField(TEXT("scenario"), FFormulaEnumUtils::ScenarioToString(Config.Scenario));
	CfgObj->SetStringField(TEXT("weather"), FFormulaEnumUtils::WeatherToString(Config.Weather));
	CfgObj->SetNumberField(TEXT("cars"), Config.CarCount);
	CfgObj->SetStringField(TEXT("camera"), FFormulaEnumUtils::CameraToString(Config.Camera));
	CfgObj->SetStringField(TEXT("quality"), FFormulaEnumUtils::QualityToString(Config.Quality));
	CfgObj->SetStringField(TEXT("ablation"), FFormulaEnumUtils::AblationToString(Config.Ablation));
	CfgObj->SetBoolField(TEXT("ablation_coupled"), FFormulaEnumUtils::IsAblationCoupled(Config.Ablation));
	CfgObj->SetNumberField(TEXT("actual_width"), Size.X);
	CfgObj->SetNumberField(TEXT("actual_height"), Size.Y);
	CfgObj->SetNumberField(TEXT("width"), Config.Width);
	CfgObj->SetNumberField(TEXT("height"), Config.Height);
	CfgObj->SetNumberField(TEXT("warmup_s"), Config.WarmupSeconds);
	CfgObj->SetNumberField(TEXT("duration_s"), Config.DurationSeconds);
	CfgObj->SetNumberField(TEXT("seed"), Config.Seed);
	CfgObj->SetBoolField(TEXT("cpu_sim_load"), Config.bCpuSimLoad);
	CfgObj->SetBoolField(TEXT("capture_shots"), Config.bCaptureShots);
	if (CameraRig)
	{
		CfgObj->SetNumberField(TEXT("camera_vfov_deg"), CameraRig->GetCurrentVerticalFovDeg());
		CfgObj->SetNumberField(TEXT("camera_hfov_deg"), CameraRig->GetCurrentHorizontalFovDeg());
	}
	Root->SetObjectField(TEXT("config"), CfgObj);

	// Effective UE5 CVar / Renderer State block
	TSharedRef<FJsonObject> RenderObj = MakeShared<FJsonObject>();
	// A CVar readback is diagnostic evidence only. Missing CVars stay absent.
	auto RecordSetting = [&RenderObj](const TCHAR* Label, const TCHAR* Name, bool bBoolean)
	{
		if (IConsoleVariable* CVar = IConsoleManager::Get().FindConsoleVariable(Name))
		{
			if (bBoolean) { RenderObj->SetBoolField(Label, CVar->GetInt() != 0); }
			else { RenderObj->SetNumberField(Label, CVar->GetFloat()); }
		}
	};
	RecordSetting(TEXT("nanite_enabled"), TEXT("r.Nanite"), true);
	RecordSetting(TEXT("vsm_enabled"), TEXT("r.Shadow.Virtual.Enable"), true);
	RecordSetting(TEXT("dynamic_gi_method"), TEXT("r.DynamicGlobalIlluminationMethod"), false);
	RecordSetting(TEXT("reflection_method"), TEXT("r.ReflectionMethod"), false);
	RecordSetting(TEXT("lumen_hwrt_enabled"), TEXT("r.Lumen.HardwareRayTracing"), true);
	RecordSetting(TEXT("volumetric_clouds_enabled"), TEXT("r.VolumetricCloud"), true);
	RecordSetting(TEXT("volumetric_fog_enabled"), TEXT("r.VolumetricFog"), true);
	RecordSetting(TEXT("aa_method"), TEXT("r.AntiAliasingMethod"), false);
	RecordSetting(TEXT("streaming_pool_mb"), TEXT("r.Streaming.PoolSize"), false);
	RecordSetting(TEXT("screen_percentage"), TEXT("r.ScreenPercentage"), false);
	RecordSetting(TEXT("vsync"), TEXT("r.VSync"), true);
	RecordSetting(TEXT("fps_cap"), TEXT("t.MaxFPS"), false);
	RecordSetting(TEXT("dynamic_resolution"), TEXT("r.DynamicRes.OperationMode"), false);
	RenderObj->SetStringField(TEXT("primitive_count_semantics"),
		TEXT("RHI primitives include proxies and are not comparable to Unity triangle counts."));
	Root->SetObjectField(TEXT("renderer_state"), RenderObj);

	// Aggregate telemetry statistics (only populated from real captured frames)
	TSharedRef<FJsonObject> StatsObj = MakeShared<FJsonObject>();
	StatsObj->SetNumberField(TEXT("total_captured_frames"), TelemetryFrames.Num());

	if (TelemetryFrames.Num() > 0)
	{
		TArray<double> FrameTimes;
		FrameTimes.Reserve(TelemetryFrames.Num());

		double SumFrameMs = 0.0;
		double SumCpuMs = 0.0;
		double SumRenderMs = 0.0;
		double SumGpuMs = 0.0;
		double SumDrawCalls = 0.0;
		double SumTriangles = 0.0;
		double PeakRamMB = 0.0;
		double PeakVramMB = 0.0;

		for (const FFormulaFrameTelemetry& Row : TelemetryFrames)
		{
			FrameTimes.Add(Row.FrameTimeMs);
			SumFrameMs += Row.FrameTimeMs;
			SumCpuMs += Row.CpuTimeMs;
			SumRenderMs += Row.RenderThreadMs;
			SumGpuMs += Row.GpuTimeMs;
			SumDrawCalls += static_cast<double>(Row.DrawCalls);
			SumTriangles += static_cast<double>(Row.Triangles);
			PeakRamMB = FMath::Max(PeakRamMB, Row.RamMB);
			PeakVramMB = FMath::Max(PeakVramMB, Row.VramMB);
		}

		FrameTimes.Sort();

		const double CountD = static_cast<double>(TelemetryFrames.Num());
		const double AvgFrameMs = SumFrameMs / CountD;
		const double MedianFrameMs = ComputePercentileSorted(FrameTimes, 0.50);
		const double P95FrameMs = ComputePercentileSorted(FrameTimes, 0.95);
		const double P99FrameMs = ComputePercentileSorted(FrameTimes, 0.99);
		const double P999FrameMs = ComputePercentileSorted(FrameTimes, 0.999);

		// Stutter definition from Configs/benchmark_matrix.json: > 33.33ms OR > 2.0 * median
		const double StutterLimitMs = FMath::Min(33.33, MedianFrameMs * 2.0);
		int32 StutterCount = 0;
		for (double Ft : FrameTimes)
		{
			if (Ft > 33.33 || Ft > MedianFrameMs * 2.0)
			{
				++StutterCount;
			}
		}

		StatsObj->SetNumberField(TEXT("avg_fps"), AvgFrameMs > 0.0 ? (1000.0 / AvgFrameMs) : 0.0);
		StatsObj->SetNumberField(TEXT("p1_low_fps"), P99FrameMs > 0.0 ? (1000.0 / P99FrameMs) : 0.0);
		StatsObj->SetNumberField(TEXT("p01_low_fps"), P999FrameMs > 0.0 ? (1000.0 / P999FrameMs) : 0.0);
		StatsObj->SetNumberField(TEXT("avg_frame_time_ms"), AvgFrameMs);
		StatsObj->SetNumberField(TEXT("median_frame_time_ms"), MedianFrameMs);
		StatsObj->SetNumberField(TEXT("p95_frame_time_ms"), P95FrameMs);
		StatsObj->SetNumberField(TEXT("p99_frame_time_ms"), P99FrameMs);
		StatsObj->SetNumberField(TEXT("p999_frame_time_ms"), P999FrameMs);
		StatsObj->SetNumberField(TEXT("stutter_count"), StutterCount);
		StatsObj->SetNumberField(TEXT("stutter_reference_threshold_ms"), StutterLimitMs);
		StatsObj->SetNumberField(TEXT("avg_cpu_time_ms"), SumCpuMs / CountD);
		StatsObj->SetNumberField(TEXT("avg_render_thread_ms"), SumRenderMs / CountD);
		StatsObj->SetNumberField(TEXT("avg_gpu_time_ms"), SumGpuMs / CountD);
		StatsObj->SetNumberField(TEXT("avg_draw_calls_rhi"), SumDrawCalls / CountD);
		StatsObj->SetNumberField(TEXT("avg_primitives_rhi"), SumTriangles / CountD);
		StatsObj->SetNumberField(TEXT("peak_ram_mb"), PeakRamMB);
		StatsObj->SetNumberField(TEXT("peak_vram_mb"), PeakVramMB);
	}
	Root->SetObjectField(TEXT("metrics"), StatsObj);

	// Screenshots list
	TArray<TSharedPtr<FJsonValue>> ShotsJson;
	for (const FString& Path : CapturedScreenshotFiles)
	{
		ShotsJson.Add(MakeShared<FJsonValueString>(Path));
	}
	Root->SetArrayField(TEXT("screenshots"), ShotsJson);

	FString OutputJson;
	const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&OutputJson);
	FJsonSerializer::Serialize(Root, Writer);

	const bool bOk = FFileHelper::SaveStringToFile(OutputJson, *FilePath, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	UE_LOG(LogFormulaBenchmark, Log, TEXT("Wrote run_summary.json (ok=%d) -> '%s'"), bOk ? 1 : 0, *FilePath);
	return bOk;
}

void UFormulaBenchmarkSubsystem::CycleCameraInteractive()
{
	if (!CameraRig)
	{
		return;
	}
	const uint8 NextIdx = (static_cast<uint8>(CameraRig->GetCameraMode()) + 1) % 5;
	SetCameraInteractive(static_cast<EFormulaCameraMode>(NextIdx));
}

void UFormulaBenchmarkSubsystem::SetCameraInteractive(EFormulaCameraMode NewMode)
{
	if (!CameraRig)
	{
		return;
	}
	Config.Camera = NewMode;
	CameraRig->SetShowcaseOrbitFrozen(false, 38.0f);
	CameraRig->SetCameraMode(NewMode);
	CameraRig->ActivateAsViewTarget();
	if (TrackManager)
	{
		const bool bEnableCulling = (NewMode != EFormulaCameraMode::Showcase && NewMode != EFormulaCameraMode::Trackside);
		TrackManager->SetMileageCullingEnabled(bEnableCulling);
	}
	if (RaceManager)
	{
		const bool bMirrorOn = (NewMode == EFormulaCameraMode::Cockpit || NewMode == EFormulaCameraMode::TCam);
		RaceManager->ApplyQualityToAllCars(Config.Quality, bEffectiveClearCoat, bMirrorOn);
	}
}

void UFormulaBenchmarkSubsystem::CycleWeatherInteractive()
{
	if (!EnvironmentManager)
	{
		return;
	}
	const uint8 NextIdx = (static_cast<uint8>(EnvironmentManager->GetActiveWeatherPreset()) + 1) % 4;
	SetWeatherInteractive(static_cast<EFormulaWeatherPreset>(NextIdx));
}

void UFormulaBenchmarkSubsystem::SetWeatherInteractive(EFormulaWeatherPreset NewPreset)
{
	if (!EnvironmentManager)
	{
		return;
	}
	Config.Weather = NewPreset;
	EnvironmentManager->ApplyWeatherPreset(NewPreset);
	if (RaceManager)
	{
		const bool bRainLights = (NewPreset == EFormulaWeatherPreset::OvercastWet || NewPreset == EFormulaWeatherPreset::NightRace);
		RaceManager->ApplyEnvironmentToAllCars(EnvironmentManager->GetCurrentWetness(), bRainLights);
	}
}

void UFormulaBenchmarkSubsystem::SetQualityInteractive(EFormulaQualityTier NewTier)
{
	Config.Quality = NewTier;
	ApplyQualityTierAndAblationCVars();
	if (EnvironmentManager)
	{
		EnvironmentManager->ApplyShadowAndFogForTier(
			Config.Quality, bEffectiveVSM, bEffectiveVolFog, bEffectiveVolClouds);
		EnvironmentManager->ApplyWeatherPreset(Config.Weather);
	}
	if (RaceManager)
	{
		const bool bMirrorOn = (Config.Camera == EFormulaCameraMode::Cockpit || Config.Camera == EFormulaCameraMode::TCam);
		RaceManager->ApplyQualityToAllCars(Config.Quality, bEffectiveClearCoat, bMirrorOn);
	}
}

void UFormulaBenchmarkSubsystem::CycleCarCountInteractive()
{
	if (!RaceManager || !TrackManager)
	{
		return;
	}
	int32 NextCount = 1;
	if (Config.CarCount < 5) NextCount = 5;
	else if (Config.CarCount < 10) NextCount = 10;
	else if (Config.CarCount < 22) NextCount = 22;
	else NextCount = 1;

	Config.CarCount = NextCount;
	const float CurrentDist = RaceManager->GetHeroTrackDistM();
	RaceManager->TeleportPackToDistance(CurrentDist, NextCount, false);
	if (EnvironmentManager)
	{
		const bool bRainLights = (Config.Weather == EFormulaWeatherPreset::OvercastWet || Config.Weather == EFormulaWeatherPreset::NightRace);
		RaceManager->ApplyEnvironmentToAllCars(EnvironmentManager->GetCurrentWetness(), bRainLights);
	}
	const bool bMirrorOn = (Config.Camera == EFormulaCameraMode::Cockpit || Config.Camera == EFormulaCameraMode::TCam);
	RaceManager->ApplyQualityToAllCars(Config.Quality, bEffectiveClearCoat, bMirrorOn);
}

void UFormulaBenchmarkSubsystem::ToggleManualDriveInteractive()
{
	bInteractiveManualDrive = !bInteractiveManualDrive;
	if (RaceManager)
	{
		RaceManager->SetManualDriveEnabled(bInteractiveManualDrive);
		if (!bInteractiveManualDrive)
		{
			RaceManager->SetManualInputs(0.0f, 0.0f, 0.0f);
		}
	}
}

void UFormulaBenchmarkSubsystem::PollInteractiveInput()
{
	UWorld* World = ActiveWorld.Get();
	APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
	if (!PC)
	{
		return;
	}

	if (PC->WasInputKeyJustPressed(EKeys::Escape))
	{
		FPlatformMisc::RequestExit(false);
		return;
	}

	if (PC->WasInputKeyJustPressed(EKeys::One))        SetCameraInteractive(EFormulaCameraMode::TCam);
	else if (PC->WasInputKeyJustPressed(EKeys::Two))   SetCameraInteractive(EFormulaCameraMode::Cockpit);
	else if (PC->WasInputKeyJustPressed(EKeys::Three)) SetCameraInteractive(EFormulaCameraMode::Chase);
	else if (PC->WasInputKeyJustPressed(EKeys::Four))  SetCameraInteractive(EFormulaCameraMode::Trackside);
	else if (PC->WasInputKeyJustPressed(EKeys::Five))  SetCameraInteractive(EFormulaCameraMode::Showcase);
	else if (PC->WasInputKeyJustPressed(EKeys::C))     CycleCameraInteractive();

	if (PC->WasInputKeyJustPressed(EKeys::F1))         SetWeatherInteractive(EFormulaWeatherPreset::SunnyNoon);
	else if (PC->WasInputKeyJustPressed(EKeys::F2))    SetWeatherInteractive(EFormulaWeatherPreset::SunsetDusk);
	else if (PC->WasInputKeyJustPressed(EKeys::F3))    SetWeatherInteractive(EFormulaWeatherPreset::OvercastWet);
	else if (PC->WasInputKeyJustPressed(EKeys::F4))    SetWeatherInteractive(EFormulaWeatherPreset::NightRace);
	else if (PC->WasInputKeyJustPressed(EKeys::V))     CycleWeatherInteractive();

	if (PC->WasInputKeyJustPressed(EKeys::F5))         SetQualityInteractive(EFormulaQualityTier::Performance);
	else if (PC->WasInputKeyJustPressed(EKeys::F6))    SetQualityInteractive(EFormulaQualityTier::Balanced);
	else if (PC->WasInputKeyJustPressed(EKeys::F7))    SetQualityInteractive(EFormulaQualityTier::Quality);
	else if (PC->WasInputKeyJustPressed(EKeys::F8))    SetQualityInteractive(EFormulaQualityTier::Ultra);

	if (PC->WasInputKeyJustPressed(EKeys::N))          CycleCarCountInteractive();
	if (PC->WasInputKeyJustPressed(EKeys::M))          ToggleManualDriveInteractive();
	if (PC->WasInputKeyJustPressed(EKeys::H))          bInteractiveHudVisible = !bInteractiveHudVisible;

	if (bInteractiveManualDrive && RaceManager)
	{
		const float Throttle = (PC->IsInputKeyDown(EKeys::W) || PC->IsInputKeyDown(EKeys::Up)) ? 1.0f : 0.0f;
		const float Brake = (PC->IsInputKeyDown(EKeys::S) || PC->IsInputKeyDown(EKeys::Down)) ? 1.0f : 0.0f;
		float Steer = 0.0f;
		if (PC->IsInputKeyDown(EKeys::A) || PC->IsInputKeyDown(EKeys::Left))  Steer -= 1.0f;
		if (PC->IsInputKeyDown(EKeys::D) || PC->IsInputKeyDown(EKeys::Right)) Steer += 1.0f;
		RaceManager->SetManualInputs(Throttle, Brake, Steer);
	}
}

void UFormulaBenchmarkSubsystem::GetInteractiveHudLines(TArray<FString>& OutLines) const
{
	OutLines.Reset();
	const float SpeedKmh = RaceManager ? RaceManager->GetHeroSpeedKmh() : 0.0f;
	const float DistM = RaceManager ? RaceManager->GetHeroTrackDistM() : 0.0f;
	const int32 ActiveCars = RaceManager ? RaceManager->GetActiveCarCount() : Config.CarCount;

	OutLines.Add(TEXT("Project Slipstream — Unreal Engine 5.6 Sample (Apex Sovereign Circuit)"));
	OutLines.Add(FString::Printf(TEXT("Speed: %5.1f km/h  |  Dist: %6.1f m  |  Cars: %d  |  Drive: %s"),
		SpeedKmh, DistM, ActiveCars, bInteractiveManualDrive ? TEXT("MANUAL (WASD)") : TEXT("AUTO REPLAY")));
	OutLines.Add(FString::Printf(TEXT("Camera: %s  |  Weather: %s  |  Quality: %s"),
		*FFormulaEnumUtils::CameraToString(Config.Camera),
		*FFormulaEnumUtils::WeatherToString(Config.Weather),
		*FFormulaEnumUtils::QualityToString(Config.Quality)));
	OutLines.Add(TEXT("[1-5/C] Cam  [F1-F4/V] Weather  [F5-F8] Quality  [N] Cars  [M] Drive  [H] HUD  [Esc] Quit"));
}
