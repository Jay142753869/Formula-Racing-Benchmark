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
		ExtraModuleNames.AddRange(new string[] { "FormulaBenchmark" });
	}
}
