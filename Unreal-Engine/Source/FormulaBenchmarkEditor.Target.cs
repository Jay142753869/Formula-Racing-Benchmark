// Copyright Formula-Racing-Benchmark. All Rights Reserved.

using UnrealBuildTool;
using System.Collections.Generic;

public class FormulaBenchmarkEditorTarget : TargetRules
{
	public FormulaBenchmarkEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.V5;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.AddRange(new string[] { "FormulaBenchmark" });
	}
}
