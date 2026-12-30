// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "HAL/PlatformFileManager.h"
#include "Misc/Paths.h"

/**
 * Exact cross-engine coordinate, FOV, solar orientation, and data-path helpers
 * conforming to:
 *   - Configs/coordinate_and_asset_spec.json
 *   - Configs/cameras.json
 *   - Configs/weather_presets.json
 *
 * Canonical JSON frame (left-handed, meters): +X Right, +Y Up, +Z Forward
 * UE5 world frame      (left-handed, cm):     +X Forward, +Y Right, +Z Up
 * Cyclic permutation (det = +1, zero handedness flip / zero mirroring):
 *   X_ue = Z_canonical * 100.0
 *   Y_ue = X_canonical * 100.0
 *   Z_ue = Y_canonical * 100.0
 */
namespace FFormulaCoordUtils
{
	static constexpr double MetersToCmScale = 100.0;
	static constexpr double CmToMetersScale = 0.01;
	static constexpr float  WheelRadiusMeters = 0.36f;
	static constexpr float  NearClipPlaneCm = 8.0f; // 0.08m in cm (Configs/cameras.json)

	FORCEINLINE FVector CanonicalJsonToUE(double X, double Y, double Z)
	{
		return FVector(Z * MetersToCmScale, X * MetersToCmScale, Y * MetersToCmScale);
	}

	FORCEINLINE FVector CanonicalJsonToUE(const FVector& CanonicalMeters)
	{
		return CanonicalJsonToUE(CanonicalMeters.X, CanonicalMeters.Y, CanonicalMeters.Z);
	}

	FORCEINLINE FVector CanonicalJsonDirToUE(double X, double Y, double Z)
	{
		return FVector(Z, X, Y).GetSafeNormal();
	}

	FORCEINLINE FVector CanonicalJsonScaleToUE(double SX, double SY, double SZ)
	{
		return FVector(SZ, SX, SY);
	}

	FORCEINLINE FVector UEPosToCanonicalJsonMeters(const FVector& PosUE)
	{
		return FVector(PosUE.Y * CmToMetersScale, PosUE.Z * CmToMetersScale, PosUE.X * CmToMetersScale);
	}

	FORCEINLINE float MetersToCm(float Meters)
	{
		return Meters * 100.0f;
	}

	FORCEINLINE float CmToMeters(float Cm)
	{
		return Cm * 0.01f;
	}

	/**
	 * Converts canonical local Euler angles [PitchDownDeg, YawRightDeg, RollDeg] from Configs/cameras.json
	 * into UE5 FRotator(Pitch, Yaw, Roll).
	 * In canonical LH Y-up (+Z forward, +X right), positive pitch tilts forward downward;
	 * in UE5 LH Z-up (+X forward, +Y right), positive pitch tilts forward upward.
	 */
	FORCEINLINE FRotator CanonicalCameraEulerToUE(float PitchDownDeg, float YawRightDeg, float RollDeg)
	{
		return FRotator(-PitchDownDeg, YawRightDeg, RollDeg);
	}

	/**
	 * Converts canonical vertical FOV (source of truth in Configs/cameras.json) to UE5 horizontal FOV:
	 *   hfov_deg = 2.0 * atan(tan(vfov_deg * pi / 360.0) * aspect_ratio) * 180.0 / pi
	 */
	FORCEINLINE float ComputeHorizontalFovDeg(float VFovDeg, float AspectRatio)
	{
		const double SafeAspect = FMath::Max(static_cast<double>(AspectRatio), 0.25);
		const double HalfVFovRad = static_cast<double>(VFovDeg) * PI / 360.0;
		const double HFovRad = 2.0 * FMath::Atan(FMath::Tan(HalfVFovRad) * SafeAspect);
		return static_cast<float>(FMath::Clamp(HFovRad * 180.0 / PI, 5.0, 170.0));
	}

	/**
	 * Builds a right-handed-consistent UE5 world rotation (det = +1) from orthonormal
	 * UE5 Forward (+X), Right (+Y), and Up (+Z) basis vectors.
	 */
	FORCEINLINE FRotator BuildTrackBasisRotatorUE(const FVector& ForwardUE, const FVector& UpUE)
	{
		const FVector Fwd = ForwardUE.GetSafeNormal();
		const FVector Up = UpUE.GetSafeNormal();
		if (Fwd.IsNearlyZero() || Up.IsNearlyZero())
		{
			return FRotator::ZeroRotator;
		}
		return FRotationMatrix::MakeFromXZ(Fwd, Up).Rotator();
	}

	/**
	 * Computes UE5 ADirectionalLight world rotation directly from physical solar elevation and azimuth
	 * (Configs/weather_presets.json), removing any dependency on optional SunPosition plugins.
	 *
	 * SunElevationDeg: angle above horizon (+58 noon, +11.5 sunset, -12 night).
	 *   Light rays travel downward from sun to ground => Pitch = -SunElevationDeg.
	 * SunAzimuthDeg: compass azimuth of sun in sky (0 = +X North, 90 = +Y East, 252 = WSW).
	 *   Light rays travel away from the sun => Yaw = FMath::Fmod(SunAzimuthDeg + 180.0, 360.0).
	 */
	FORCEINLINE FRotator ComputeSunLightRotationUE(float SunElevationDeg, float SunAzimuthDeg)
	{
		const float Pitch = -SunElevationDeg;
		const float Yaw = FMath::Fmod(SunAzimuthDeg + 180.0f, 360.0f);
		return FRotator(Pitch, Yaw, 0.0f);
	}

	/**
	 * Resolves a benchmark JSON contract or shared track data file reliably across:
	 *   1. Staged standalone build folder: <ProjectContentDir>/BenchmarkData/<RelativeSubPath>
	 *   2. Repository root relative to Unreal-Engine/: <ProjectDir>/../<RelativeSubPath>
	 *   3. Parent walk from LaunchDir (handles Builds/Unreal-Engine/Windows/.../Binaries/Win64/)
	 */
	inline FString ResolveBenchmarkDataFile(const FString& RelativeSubPath)
	{
		IPlatformFile& PlatformFile = FPlatformFileManager::Get().GetPlatformFile();

		// 1. Staged Non-UFS content directory (standalone packaged builds)
		const FString StagedPath = FPaths::ConvertRelativePathToFull(
			FPaths::Combine(FPaths::ProjectContentDir(), TEXT("BenchmarkData"), RelativeSubPath));
		if (PlatformFile.FileExists(*StagedPath))
		{
			return StagedPath;
		}

		// Also check leaf filename directly inside Content/BenchmarkData/
		const FString LeafStagedPath = FPaths::ConvertRelativePathToFull(
			FPaths::Combine(FPaths::ProjectContentDir(), TEXT("BenchmarkData"), FPaths::GetCleanFilename(RelativeSubPath)));
		if (PlatformFile.FileExists(*LeafStagedPath))
		{
			return LeafStagedPath;
		}

		// 2. Repository root relative to Unreal-Engine/ project dir (Editor / PIE)
		const FString RepoFromProject = FPaths::ConvertRelativePathToFull(
			FPaths::Combine(FPaths::ProjectDir(), TEXT(".."), RelativeSubPath));
		if (PlatformFile.FileExists(*RepoFromProject))
		{
			return RepoFromProject;
		}

		// 3. Walk up from LaunchDir & ProjectDir to locate repo root
		TArray<FString> SearchBases;
		SearchBases.Add(FPaths::ConvertRelativePathToFull(FPaths::LaunchDir()));
		SearchBases.Add(FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()));

		for (const FString& BaseDir : SearchBases)
		{
			FString CurrentDir = BaseDir;
			for (int32 Depth = 0; Depth < 8; ++Depth)
			{
				const FString Candidate = FPaths::ConvertRelativePathToFull(FPaths::Combine(CurrentDir, RelativeSubPath));
				if (PlatformFile.FileExists(*Candidate))
				{
					return Candidate;
				}
				const FString ParentDir = FPaths::GetPath(FPaths::ConvertRelativePathToFull(CurrentDir));
				if (ParentDir.IsEmpty() || ParentDir == CurrentDir)
				{
					break;
				}
				CurrentDir = ParentDir;
			}
		}

		return RepoFromProject;
	}
}
