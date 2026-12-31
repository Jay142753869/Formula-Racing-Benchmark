// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "FormulaBenchmarkHUD.generated.h"

/**
 * Lightweight native C++ Canvas HUD for interactive sample viewing.
 * Works cleanly in Shipping builds (where AddOnScreenDebugMessage is stripped)
 * and remains completely hidden during automated benchmark / screenshot runs.
 */
UCLASS()
class FORMULABENCHMARK_API AFormulaBenchmarkHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void DrawHUD() override;
};
