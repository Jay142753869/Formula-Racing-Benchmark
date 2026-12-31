// Copyright Formula-Racing-Benchmark. All Rights Reserved.

using UnrealBuildTool;
using System.Collections.Generic;

public class FormulaBenchmarkTarget : TargetRules
{
	public FormulaBenchmarkTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.V5;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		if (Configuration == UnrealTargetConfiguration.Shipping)
		{
			// Avoid /DEBUG:FULL and /OPT:ICF multi-GB MSVC link RAM spikes on 16 GiB dev laptops
			WindowsPlatform.bNoLinkerDebugInfo = true;
			WindowsPlatform.bMergeIdenticalCOMDATs = false;
		}
		ExtraModuleNames.AddRange(new string[] { "FormulaBenchmark" });
	}
}
