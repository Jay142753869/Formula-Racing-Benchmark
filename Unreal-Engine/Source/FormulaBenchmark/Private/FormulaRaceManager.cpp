// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaRaceManager.h"
#include "Algo/BinarySearch.h"
#include <cmath>
#include "FormulaBenchmarkModule.h"
#include "FormulaCarActor.h"
#include "FormulaCoordUtils.h"
#include "FormulaTrackManager.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Engine/World.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	FLinearColor ParseJsonRgb(const TSharedPtr<FJsonObject>& Obj, const TCHAR* FieldName, const FLinearColor& DefaultColor)
	{
		const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
		if (Obj.IsValid() && Obj->TryGetArrayField(FieldName, Arr) && Arr && Arr->Num() >= 3)
		{
			return FLinearColor(
				static_cast<float>((*Arr)[0]->AsNumber()),
				static_cast<float>((*Arr)[1]->AsNumber()),
				static_cast<float>((*Arr)[2]->AsNumber()),
				1.0f);
		}
		return DefaultColor;
	}
}

AFormulaRaceManager::AFormulaRaceManager()
{
	PrimaryActorTick.bCanEverTick = false;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("RaceManagerRoot"));
}

void AFormulaRaceManager::BeginPlay()
{
	Super::BeginPlay();
	if (!bLiveriesLoaded)
	{
		LoadTeamsLiveries();
	}
}

bool AFormulaRaceManager::LoadTeamsLiveries(const FString& OptionalOverridePath)
{
	const FString FilePath = OptionalOverridePath.IsEmpty()
		? FFormulaCoordUtils::ResolveBenchmarkDataFile(TEXT("Configs/teams_liveries.json"))
		: OptionalOverridePath;

	FString RawJson;
	if (!FFileHelper::LoadFileToString(RawJson, *FilePath))
	{
		UE_LOG(LogFormulaBenchmark, Warning,
			TEXT("FormulaRaceManager: Could not read teams_liveries.json at '%s'. Using embedded 11-team defaults."),
			*FilePath);
		BuildFallbackLiveries();
		return false;
	}

	TSharedPtr<FJsonObject> RootObj;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(RawJson);
	if (!FJsonSerializer::Deserialize(Reader, RootObj) || !RootObj.IsValid())
	{
		BuildFallbackLiveries();
		return false;
	}

	Teams.Reset();
	const TArray<TSharedPtr<FJsonValue>>* TeamsArr = nullptr;
	if (RootObj->TryGetArrayField(TEXT("teams"), TeamsArr) && TeamsArr)
	{
		for (const TSharedPtr<FJsonValue>& Val : *TeamsArr)
		{
			const TSharedPtr<FJsonObject>* TObjPtr = nullptr;
			if (!Val.IsValid() || !Val->TryGetObject(TObjPtr) || !TObjPtr || !(*TObjPtr).IsValid())
			{
				continue;
			}
			const TSharedPtr<FJsonObject>& TObj = *TObjPtr;

			FFormulaTeamLivery Livery;
			TObj->TryGetNumberField(TEXT("id"), Livery.TeamId);
			TObj->TryGetStringField(TEXT("name"), Livery.Name);
			Livery.PrimaryColor = ParseJsonRgb(TObj, TEXT("primary_rgb"), Livery.PrimaryColor);
			Livery.SecondaryColor = ParseJsonRgb(TObj, TEXT("secondary_rgb"), Livery.SecondaryColor);
			Livery.AccentColor = ParseJsonRgb(TObj, TEXT("accent_rgb"), Livery.AccentColor);
			double Gloss = 0.8;
			if (TObj->TryGetNumberField(TEXT("gloss_ratio"), Gloss))
			{
				Livery.GlossRatio = static_cast<float>(Gloss);
			}
			const TArray<TSharedPtr<FJsonValue>>* NumsArr = nullptr;
			if (TObj->TryGetArrayField(TEXT("numbers"), NumsArr) && NumsArr)
			{
				for (const TSharedPtr<FJsonValue>& NumVal : *NumsArr)
				{
					Livery.Numbers.Add(static_cast<int32>(NumVal->AsNumber()));
				}
			}
			Teams.Add(Livery);
		}
	}

	if (Teams.Num() == 0)
	{
		BuildFallbackLiveries();
		return false;
	}

	bLiveriesLoaded = true;
	UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaRaceManager: Loaded %d fictional team liveries from '%s'."), Teams.Num(), *FilePath);
	return true;
}

void AFormulaRaceManager::BuildFallbackLiveries()
{
	Teams.Reset();
	struct FSeedTeam
	{
		int32 Id;
		const TCHAR* Name;
		FLinearColor Pri;
		FLinearColor Sec;
		FLinearColor Acc;
		float Gloss;
		int32 NumA;
		int32 NumB;
	};

	// Exact 11 teams from Configs/teams_liveries.json
	static const FSeedTeam SeedTeams[11] =
	{
		{ 1,  TEXT("Apex Sovereign GP"),  FLinearColor(0.78f,0.08f,0.11f), FLinearColor(0.10f,0.11f,0.13f), FLinearColor(0.96f,0.80f,0.22f), 0.85f,  1, 11 },
		{ 2,  TEXT("Veloce Dynamics"),    FLinearColor(0.05f,0.24f,0.56f), FLinearColor(0.92f,0.94f,0.96f), FLinearColor(0.12f,0.80f,0.88f), 0.75f,  4, 24 },
		{ 3,  TEXT("Solaris Motorsport"), FLinearColor(0.94f,0.42f,0.04f), FLinearColor(0.09f,0.10f,0.12f), FLinearColor(0.14f,0.68f,0.92f), 0.70f,  7, 17 },
		{ 4,  TEXT("Silvercrest Works"),  FLinearColor(0.74f,0.77f,0.80f), FLinearColor(0.07f,0.09f,0.11f), FLinearColor(0.04f,0.76f,0.68f), 0.92f,  9, 19 },
		{ 5,  TEXT("Verdant Aero"),       FLinearColor(0.03f,0.34f,0.25f), FLinearColor(0.08f,0.10f,0.09f), FLinearColor(0.78f,0.90f,0.14f), 0.88f, 14, 28 },
		{ 6,  TEXT("Kronos Racing"),      FLinearColor(0.12f,0.14f,0.28f), FLinearColor(0.85f,0.12f,0.18f), FLinearColor(0.96f,0.72f,0.08f), 0.35f, 21, 33 },
		{ 7,  TEXT("Nordic Pulse"),       FLinearColor(0.91f,0.93f,0.96f), FLinearColor(0.08f,0.16f,0.36f), FLinearColor(0.88f,0.14f,0.24f), 0.80f, 27, 47 },
		{ 8,  TEXT("Obsidian Works"),     FLinearColor(0.11f,0.11f,0.12f), FLinearColor(0.22f,0.23f,0.25f), FLinearColor(0.95f,0.26f,0.42f), 0.25f, 44, 55 },
		{ 9,  TEXT("Aurelia Scuderia"),   FLinearColor(0.88f,0.68f,0.08f), FLinearColor(0.10f,0.10f,0.11f), FLinearColor(0.94f,0.94f,0.94f), 0.85f, 63, 73 },
		{ 10, TEXT("Cobalt Stratos"),     FLinearColor(0.10f,0.44f,0.82f), FLinearColor(0.90f,0.24f,0.56f), FLinearColor(0.96f,0.96f,0.98f), 0.78f, 77, 87 },
		{ 11, TEXT("Helios Prototype"),   FLinearColor(0.36f,0.12f,0.48f), FLinearColor(0.10f,0.11f,0.13f), FLinearColor(0.20f,0.92f,0.62f), 0.65f, 88, 99 }
	};

	for (const FSeedTeam& S : SeedTeams)
	{
		FFormulaTeamLivery L;
		L.TeamId = S.Id;
		L.Name = S.Name;
		L.PrimaryColor = S.Pri;
		L.SecondaryColor = S.Sec;
		L.AccentColor = S.Acc;
		L.GlossRatio = S.Gloss;
		L.Numbers = { S.NumA, S.NumB };
		Teams.Add(L);
	}
	bLiveriesLoaded = true;
}

const FFormulaTeamLivery& AFormulaRaceManager::GetLiveryForTeamId(int32 TeamId) const
{
	for (const FFormulaTeamLivery& Team : Teams)
	{
		if (Team.TeamId == TeamId)
		{
			return Team;
		}
	}
	if (Teams.Num() > 0)
	{
		return Teams[0];
	}
	static const FFormulaTeamLivery FallbackLivery;
	return FallbackLivery;
}

void AFormulaRaceManager::SetupRace(
	AFormulaTrackManager* InTrackManager,
	EFormulaScenario Scenario,
	int32 DesiredCarCount,
	int32 Seed)
{
	TrackManager = InTrackManager;
	ActiveScenario = Scenario;
	ActiveSeed = Seed;
	bStaticShowcaseMode = (Scenario == EFormulaScenario::Showcase);
	ElapsedRaceTimeS = 0.0f;

	if (!bLiveriesLoaded)
	{
		LoadTeamsLiveries();
	}

	const int32 ClampedCount = FMath::Clamp(DesiredCarCount, 1, 22);
	RebuildCarPool(ClampedCount);

	const float StartDistM = FFormulaEnumUtils::StartDistMForScenario(Scenario);
	TeleportPackToDistance(StartDistM, ClampedCount, bStaticShowcaseMode);
}

void AFormulaRaceManager::RebuildCarPool(int32 DesiredCarCount)
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	// Destroy excess cars if reducing count (e.g. during 10-shot screenshot plan)
	while (Cars.Num() > DesiredCarCount)
	{
		AFormulaCarActor* Tail = Cars.Pop();
		if (Tail)
		{
			Tail->Destroy();
		}
	}

	const TArray<FFormulaGridSlot>& Slots = TrackManager ? TrackManager->GetGridSlots() : TArray<FFormulaGridSlot>();

	// Spawn additional cars if needed
	while (Cars.Num() < DesiredCarCount)
	{
		const int32 Idx = Cars.Num();
		FActorSpawnParameters Params;
		Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		Params.Owner = this;

		AFormulaCarActor* Car = World->SpawnActor<AFormulaCarActor>(AFormulaCarActor::StaticClass(), FTransform::Identity, Params);
		if (!Car)
		{
			break;
		}

		const int32 TeamId = Slots.IsValidIndex(Idx) ? Slots[Idx].TeamId : ((Idx / 2) % FMath::Max(Teams.Num(), 1) + 1);
		const int32 CarNum = Slots.IsValidIndex(Idx) ? Slots[Idx].CarNumber : (Idx + 1);
		Car->InitializeCar(GetLiveryForTeamId(TeamId), CarNum, Idx == 0);
		Cars.Add(Car);
	}

	CarStates.SetNum(Cars.Num());
}

void AFormulaRaceManager::TeleportPackToDistance(float HeroDistM, int32 DesiredCarCount, bool bStaticShowcase)
{
	if (!TrackManager)
	{
		return;
	}

	bStaticShowcaseMode = bStaticShowcase;
	const int32 ClampedCount = FMath::Clamp(DesiredCarCount, 1, 22);
	if (Cars.Num() != ClampedCount)
	{
		RebuildCarPool(ClampedCount);
	}

	ReplayStartM = HeroDistM;
	BuildReplay();
	ResetReplay();
}

// Same closed-loop, constant-acceleration segments as PackReplay.cs in both Unity players.
void AFormulaRaceManager::BuildReplay()
{
	const double Length = TrackManager->GetTotalLengthM();
	const int32 N = FMath::Max(1, static_cast<int32>(std::ceil(Length / 2.0)));
	ReplayStepM = Length / N;
	ReplayTimes.SetNum(N + 1);
	ReplaySpeeds.SetNum(N + 1);
	for (int32 i = 0; i < N; ++i)
	{
		const float Dist = ReplayStartM + static_cast<float>(i * ReplayStepM);
		const double Kmh = TrackManager->SampleTrackAtDistance(Dist).TargetSpeedKmh;
		ReplaySpeeds[i] = FMath::Max(1.0, std::floor(Kmh * 100.0 + 0.5) / 360.0);
	}
	for (int32 i = 0; i < 2 * N; ++i)
	{
		const double V = ReplaySpeeds[i % N];
		const int32 Next = (i + 1) % N;
		ReplaySpeeds[Next] = FMath::Min(ReplaySpeeds[Next], std::sqrt(V * V + 2 * 14 * ReplayStepM));
	}
	for (int32 i = 2 * N; i > 0; --i)
	{
		const double V = ReplaySpeeds[i % N];
		const int32 Prev = (i - 1) % N;
		ReplaySpeeds[Prev] = FMath::Min(ReplaySpeeds[Prev], std::sqrt(V * V + 2 * 32 * ReplayStepM));
	}
	ReplaySpeeds[N] = ReplaySpeeds[0];
	ReplayTimes[0] = 0.0;
	for (int32 i = 0; i < N; ++i)
	{
		ReplayTimes[i + 1] = ReplayTimes[i] + 2 * ReplayStepM / (ReplaySpeeds[i] + ReplaySpeeds[i + 1]);
	}
}

void AFormulaRaceManager::SeekReplay(double ElapsedSeconds)
{
	ApplyReplay(ElapsedSeconds, false);
}

void AFormulaRaceManager::ApplyReplay(double ElapsedSeconds, bool bSkipHero)
{
	if (!TrackManager || ReplayTimes.Num() < 2 || ReplayTimes.Last() <= 0.0)
	{
		return;
	}

	ElapsedRaceTimeS = FMath::Max(0.0, ElapsedSeconds);
	const double Length = TrackManager->GetTotalLengthM();
	double Travel = 0.0;
	float Speed = 0.0f;
	float Accel = 0.0f;
	if (!bStaticShowcaseMode)
	{
		const double Lap = ReplayTimes.Last();
		const double Laps = std::floor(ElapsedRaceTimeS / Lap);
		const double Local = ElapsedRaceTimeS - Laps * Lap;
		const int32 J = FMath::Clamp(Algo::UpperBound(ReplayTimes, Local) - 1, 0, ReplayTimes.Num() - 2);
		const double Dt = Local - ReplayTimes[J];
		const double A = (ReplaySpeeds[J + 1] - ReplaySpeeds[J]) / (ReplayTimes[J + 1] - ReplayTimes[J]);
		Travel = Laps * Length + J * ReplayStepM + Dt * (ReplaySpeeds[J] + 0.5 * A * Dt);
		Speed = static_cast<float>(ReplaySpeeds[J] + A * Dt);
		Accel = static_cast<float>(A);
	}

	const float Hero = static_cast<float>(std::fmod(Travel, Length)) + ReplayStartM;
	const float Spin = static_cast<float>(std::fmod(Travel / 0.36 * 180.0 / 3.141592653589793, 360.0));
	for (int32 i = bSkipHero ? 1 : 0; i < Cars.Num(); ++i)
	{
		FCarSimState& State = CarStates[i];
		State.DistM = TrackManager->WrapDistanceM(Hero + i * 8.0f);
		State.SpeedMps = Speed;
		const FFormulaTrackSample Sample = TrackManager->SampleTrackAtDistance(State.DistM);
		const float Lane = (i % 2 == 0) ? -2.9f : 2.9f;
		const float Offset = Cars.Num() == 1 ? Sample.RacelineOffsetM : Lane + 0.45f * Sample.RacelineOffsetM;
		State.LateralOffsetM = bStaticShowcaseMode ? 0.0f : FMath::Clamp(Offset, -0.38f * Sample.WidthM, 0.38f * Sample.WidthM);
		if (AFormulaCarActor* Car = Cars[i])
		{
			Car->SetReplayWheelSpin(Spin);
			Car->UpdateCarKinematics(Sample, State.LateralOffsetM, Speed, 0.0f, Accel, Speed * Speed * Sample.Curvature);
		}
	}
}

void AFormulaRaceManager::AdvanceSimulation(float DeltaTime)
{
	if (!TrackManager || Cars.Num() == 0 || DeltaTime <= 0.0f)
	{
		return;
	}
	const bool bManual = bManualDriveEnabled && !bStaticShowcaseMode;
	ApplyReplay(ElapsedRaceTimeS + DeltaTime, bManual);
	if (bManual && Cars[0])
	{
		const float Dt = FMath::Min(DeltaTime, 0.1f);
		FCarSimState& State = CarStates[0];
		const float Accel = ManualThrottle * 14.5f - ManualBrake * 28.0f - 0.0018f * State.SpeedMps * State.SpeedMps;
		State.SpeedMps = FMath::Clamp(State.SpeedMps + Accel * Dt, 0.0f, 340.0f / 3.6f);
		State.DistM = TrackManager->WrapDistanceM(State.DistM + State.SpeedMps * Dt);
		const FFormulaTrackSample Sample = TrackManager->SampleTrackAtDistance(State.DistM);
		const float HalfRoad = Sample.WidthM * 0.42f;
		State.LateralOffsetM = FMath::Clamp(State.LateralOffsetM + ManualSteer * 7.5f * Dt, -HalfRoad, HalfRoad);
		Cars[0]->UpdateCarKinematics(Sample, State.LateralOffsetM, State.SpeedMps, Dt, Accel, State.SpeedMps * State.SpeedMps * Sample.Curvature);
	}
}

void AFormulaRaceManager::ApplyEnvironmentToAllCars(float Wetness, bool bRainLightsOn)
{
	for (AFormulaCarActor* Car : Cars)
	{
		if (Car)
		{
			Car->SetWetness(Wetness);
			Car->SetRainLightActive(bRainLightsOn);
		}
	}
}

void AFormulaRaceManager::ApplyQualityToAllCars(EFormulaQualityTier Tier, bool bClearCoatEnabled, bool bMirrorActive)
{
	for (int32 i = 0; i < Cars.Num(); ++i)
	{
		if (AFormulaCarActor* Car = Cars[i])
		{
			Car->SetClearCoatEnabled(bClearCoatEnabled);
			Car->ConfigureMirror(Tier, bMirrorActive && (i == 0));
		}
	}
}

void AFormulaRaceManager::SetManualInputs(float Throttle, float Brake, float Steer)
{
	ManualThrottle = FMath::Clamp(Throttle, 0.0f, 1.0f);
	ManualBrake = FMath::Clamp(Brake, 0.0f, 1.0f);
	ManualSteer = FMath::Clamp(Steer, -1.0f, 1.0f);
}

float AFormulaRaceManager::GetHeroTrackDistM() const
{
	return CarStates.Num() > 0 ? CarStates[0].DistM : 0.0f;
}

float AFormulaRaceManager::GetHeroSpeedKmh() const
{
	return CarStates.Num() > 0 ? (CarStates[0].SpeedMps * 3.6f) : 0.0f;
}
