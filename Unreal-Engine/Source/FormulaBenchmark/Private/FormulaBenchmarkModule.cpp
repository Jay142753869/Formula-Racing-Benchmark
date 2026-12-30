// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaBenchmarkModule.h"

DEFINE_LOG_CATEGORY(LogFormulaBenchmark);

void FFormulaBenchmarkModule::StartupModule()
{
	UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaBenchmark runtime module initialized."));
}

void FFormulaBenchmarkModule::ShutdownModule()
{
	UE_LOG(LogFormulaBenchmark, Log, TEXT("FormulaBenchmark runtime module shutting down."));
}

IMPLEMENT_PRIMARY_GAME_MODULE(FFormulaBenchmarkModule, FormulaBenchmark, "FormulaBenchmark");
