// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "FormulaBenchmarkGameMode.generated.h"

/**
 * Lightweight GameMode for FormulaCircuit map:
 * disables default pawn spawning so AFormulaCameraRig owns the viewport cleanly
 * and notifies UFormulaBenchmarkSubsystem when the world begins play.
 */
UCLASS()
class FORMULABENCHMARK_API AFormulaBenchmarkGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	AFormulaBenchmarkGameMode();

	virtual void StartPlay() override;
};
