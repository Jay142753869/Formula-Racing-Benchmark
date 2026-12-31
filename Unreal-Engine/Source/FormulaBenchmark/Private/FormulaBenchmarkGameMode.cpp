// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaBenchmarkGameMode.h"
#include "FormulaBenchmarkHUD.h"
#include "FormulaBenchmarkSubsystem.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"

AFormulaBenchmarkGameMode::AFormulaBenchmarkGameMode()
{
	// No default spectator/character pawn; AFormulaCameraRig drives the benchmark camera
	DefaultPawnClass = nullptr;
	HUDClass = AFormulaBenchmarkHUD::StaticClass();
}

void AFormulaBenchmarkGameMode::StartPlay()
{
	Super::StartPlay();

	if (UWorld* World = GetWorld())
	{
		if (UGameInstance* GI = World->GetGameInstance())
		{
			if (UFormulaBenchmarkSubsystem* BenchmarkSub = GI->GetSubsystem<UFormulaBenchmarkSubsystem>())
			{
				BenchmarkSub->NotifyWorldStarted(World);
			}
		}
	}
}
