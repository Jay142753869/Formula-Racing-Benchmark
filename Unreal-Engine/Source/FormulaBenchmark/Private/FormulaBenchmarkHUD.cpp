// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaBenchmarkHUD.h"
#include "FormulaBenchmarkSubsystem.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/Font.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"

void AFormulaBenchmarkHUD::DrawHUD()
{
	Super::DrawHUD();

	if (!Canvas)
	{
		return;
	}

	UWorld* World = GetWorld();
	UGameInstance* GI = World ? World->GetGameInstance() : nullptr;
	UFormulaBenchmarkSubsystem* Sub = GI ? GI->GetSubsystem<UFormulaBenchmarkSubsystem>() : nullptr;
	if (!Sub || !Sub->IsInteractiveHudVisible())
	{
		return;
	}

	TArray<FString> Lines;
	Sub->GetInteractiveHudLines(Lines);
	if (Lines.Num() == 0)
	{
		return;
	}

	UFont* Font = GEngine ? GEngine->GetMediumFont() : nullptr;
	if (!Font)
	{
		Font = GEngine ? GEngine->GetSmallFont() : nullptr;
	}
	if (!Font)
	{
		return;
	}

	const float PaddingX = 14.0f;
	const float PaddingY = 10.0f;
	const float LineHeight = 20.0f;
	const float BoxX = 18.0f;
	const float BoxY = 18.0f;
	const float BoxW = 540.0f;
	const float BoxH = PaddingY * 2.0f + Lines.Num() * LineHeight;

	DrawRect(FLinearColor(0.03f, 0.04f, 0.06f, 0.72f), BoxX, BoxY, BoxW, BoxH);

	float CurY = BoxY + PaddingY;
	for (int32 i = 0; i < Lines.Num(); ++i)
	{
		const FLinearColor TextColor = (i == 0)
			? FLinearColor(0.98f, 0.84f, 0.28f, 1.0f)
			: ((i == Lines.Num() - 1) ? FLinearColor(0.75f, 0.82f, 0.90f, 1.0f) : FLinearColor::White);
		DrawText(Lines[i], TextColor, BoxX + PaddingX, CurY, Font, 1.0f, false);
		CurY += LineHeight;
	}
}
