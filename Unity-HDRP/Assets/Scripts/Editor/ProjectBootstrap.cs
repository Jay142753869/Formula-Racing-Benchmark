using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;
using UnityEngine.SceneManagement;
using Debug = UnityEngine.Debug;

namespace FormulaBenchmark.HDRP.Editor
{
    /// <summary>
    /// Headless Unity 6 HDRP project bootstrap & standalone Windows 64-bit Release builder.
    ///
    /// CLI Entrypoints:
    ///   -executeMethod FormulaBenchmark.HDRP.Editor.ProjectBootstrap.SetupProject
    ///   -executeMethod FormulaBenchmark.HDRP.Editor.ProjectBootstrap.BuildWindowsRelease
    /// </summary>
    public static class ProjectBootstrap
    {
        private const string SettingsDir = "Assets/Settings";
        private const string MaterialsDir = "Assets/Materials";
        private const string PrefabsDir = "Assets/Prefabs";
        private const string ScenesDir = "Assets/Scenes";
        private const string ImportedAssetsDir = "Assets/ImportedSharedAssets";
        private const string StreamingConfigsDir = "Assets/StreamingAssets/Configs";

        private const string MainScenePath = "Assets/Scenes/FormulaCircuit_HDRP.unity";
        private const string CarPrefabPath = "Assets/Prefabs/FormulaCar_HDRP.prefab";
        private const string DefaultVolumeProfilePath = "Assets/Settings/DefaultVolumeProfile_HDRP.asset";

        [MenuItem("FormulaBenchmark/HDRP/1. Setup Project (Import + Materials + Scene)")]
        public static void SetupProject()
        {
            var sw = Stopwatch.StartNew();
            Debug.Log("[ProjectBootstrap-HDRP] Starting headless Unity 6 HDRP project setup...");

            EnsureProjectDirectories();
            SyncSharedConfigsAndAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

            // 1. Build HDRP Pipeline Assets & Quality Levels (Performance / Balanced / Quality / Ultra)
            HDRenderPipelineAsset perfAsset = CreateOrUpdateHdrpAsset("HDRP_Performance", 2048, false, false, false, false, false, false);
            HDRenderPipelineAsset balAsset = CreateOrUpdateHdrpAsset("HDRP_Balanced", 2048, true, true, false, true, false, false);
            HDRenderPipelineAsset qualAsset = CreateOrUpdateHdrpAsset("HDRP_Quality", 4096, true, true, true, true, true, false);
            HDRenderPipelineAsset ultraAsset = CreateOrUpdateHdrpAsset("HDRP_Ultra", 4096, true, true, true, true, true, true);

            GraphicsSettings.defaultRenderPipeline = balAsset;
            AssignQualityLevelPipelines(new[] { perfAsset, balAsset, qualAsset, ultraAsset });

            // 2. Build Default Volume Profile for HDRP
            VolumeProfile defaultProfile = CreateOrUpdateDefaultVolumeProfile();

            // 3. Build All Locked HDRP Materials (8 Car Slots + 18 Track Slots + Decals + Mirrors)
            Dictionary<string, Material> materials = CreateAllHdrpMaterials();
            AssetDatabase.SaveAssets();

            // Reimport meshes now that HDRP materials exist so OnAssignMaterialModel binds cleanly
            ReimportImportedMeshes();

            // 4. Build Hero Formula Car Prefab (LOD0-2 + 4 independent wheels + steering wheel + mirrors)
            GameObject carPrefabAsset = CreateFormulaCarPrefab(materials);

            // 5. Construct Complete FormulaCircuit_HDRP.unity Scene
            CircuitData circuitData = BenchmarkConfigLoader.LoadCircuitData();
            BuildMainHdrpScene(circuitData, defaultProfile, materials, carPrefabAsset);

            // 6. Register Scene in Build Settings & Save All
            EditorBuildSettings.scenes = new[]
            {
                new EditorBuildSettingsScene(MainScenePath, true)
            };

            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

            sw.Stop();
            Debug.Log($"[ProjectBootstrap-HDRP] SetupProject completed successfully in {sw.Elapsed.TotalSeconds:F2}s.");
        }

        [MenuItem("FormulaBenchmark/HDRP/2. Build Windows 64-bit Release")]
        public static void BuildWindowsRelease()
        {
            var sw = Stopwatch.StartNew();
            Debug.Log("[ProjectBootstrap-HDRP] Starting StandaloneWindows64 Release build...");

            if (!File.Exists(Path.Combine(Directory.GetCurrentDirectory(), MainScenePath)))
            {
                Debug.Log("[ProjectBootstrap-HDRP] Main scene not found; executing SetupProject first...");
                SetupProject();
            }

            string projectRoot = Directory.GetCurrentDirectory();
            string repoRoot = Path.GetFullPath(Path.Combine(projectRoot, ".."));
            string outputDir = Path.Combine(repoRoot, "Builds", "Unity-HDRP");
            string outputExe = Path.Combine(outputDir, "FormulaBenchmark_HDRP.exe");
            string metricsPath = Path.Combine(repoRoot, "Results", "Logs", "unity_hdrp_build_metrics.json");

            Directory.CreateDirectory(outputDir);
            Directory.CreateDirectory(Path.GetDirectoryName(metricsPath));

            // Enforce clean Release player configuration
            PlayerSettings.companyName = "FormulaBenchmark";
            PlayerSettings.productName = "FormulaBenchmark_HDRP";
            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.fullScreenMode = FullScreenMode.FullScreenWindow;
            PlayerSettings.defaultScreenWidth = 1920;
            PlayerSettings.defaultScreenHeight = 1200;
            PlayerSettings.runInBackground = true;
            PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.StandaloneWindows64, false);
            PlayerSettings.SetGraphicsAPIs(BuildTarget.StandaloneWindows64, new[]
            {
                GraphicsDeviceType.Direct3D12,
                GraphicsDeviceType.Direct3D11
            });

            // Optional CLI override --scripting-backend il2cpp|mono (Mono works without MSVC; IL2CPP requires VS2022 C++)
            ScriptingImplementation backend = ResolveRequestedScriptingBackend();
            PlayerSettings.SetScriptingBackend(NamedBuildTarget.Standalone, backend);

            var buildOptions = new BuildPlayerOptions
            {
                scenes = new[] { MainScenePath },
                locationPathName = outputExe,
                target = BuildTarget.StandaloneWindows64,
                targetGroup = BuildTargetGroup.Standalone,
                options = BuildOptions.None // Strict Release build (no Development / Profiler flags)
            };

            DateTime startUtc = DateTime.UtcNow;
            BuildReport report = BuildPipeline.BuildPlayer(buildOptions);
            sw.Stop();

            long buildDirBytes = ComputeDirectorySizeBytes(outputDir);
            long projectDiskBytes = ComputeDirectorySizeBytes(projectRoot);

            var metrics = new Dictionary<string, object>
            {
                ["schema_version"] = "1.0.0",
                ["engine"] = "Unity-HDRP",
                ["unity_version"] = Application.unityVersion,
                ["timestamp_start_utc"] = startUtc.ToString("o", CultureInfo.InvariantCulture),
                ["timestamp_end_utc"] = DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture),
                ["build_result"] = report.summary.result.ToString(),
                ["build_time_seconds"] = Math.Round(sw.Elapsed.TotalSeconds, 3),
                ["unity_reported_build_seconds"] = Math.Round(report.summary.totalTime.TotalSeconds, 3),
                ["total_errors"] = report.summary.totalErrors,
                ["total_warnings"] = report.summary.totalWarnings,
                ["scripting_backend"] = backend.ToString(),
                ["graphics_apis"] = new List<object> { "Direct3D12", "Direct3D11" },
                ["output_exe_path"] = outputExe,
                ["build_size_bytes"] = buildDirBytes,
                ["build_size_mb"] = Math.Round(buildDirBytes / (1024.0 * 1024.0), 2),
                ["project_disk_bytes"] = projectDiskBytes,
                ["project_disk_mb"] = Math.Round(projectDiskBytes / (1024.0 * 1024.0), 2)
            };

            File.WriteAllText(metricsPath, MiniJson.Serialize(metrics, true), new UTF8Encoding(false));
            Debug.Log($"[ProjectBootstrap-HDRP] Build finished: {report.summary.result} in {sw.Elapsed.TotalSeconds:F2}s ({metrics["build_size_mb"]} MB). Metrics logged to {metricsPath}.");

            if (report.summary.result != BuildResult.Succeeded)
            {
                throw new Exception($"Unity HDRP Windows Release build failed: {report.summary.result} (Errors={report.summary.totalErrors}).");
            }
        }

        // =====================================================================
        // Step 1: Sync SharedAssets & Configs
        // =====================================================================

        private static void EnsureProjectDirectories()
        {
            string[] dirs =
            {
                SettingsDir,
                MaterialsDir,
                PrefabsDir,
                ScenesDir,
                ImportedAssetsDir,
                "Assets/StreamingAssets",
                StreamingConfigsDir
            };

            foreach (string d in dirs)
            {
                Directory.CreateDirectory(d);
            }
        }

        private static void SyncSharedConfigsAndAssets()
        {
            string projectRoot = Directory.GetCurrentDirectory();
            string repoRoot = Path.GetFullPath(Path.Combine(projectRoot, ".."));

            // Copy Configs/*.json -> Assets/StreamingAssets/Configs/
            string srcConfigs = Path.Combine(repoRoot, "Configs");
            if (Directory.Exists(srcConfigs))
            {
                foreach (string file in Directory.GetFiles(srcConfigs, "*.json", SearchOption.TopDirectoryOnly))
                {
                    string dst = Path.Combine(projectRoot, StreamingConfigsDir, Path.GetFileName(file));
                    CopyIfNewer(file, dst);
                }
            }

            // Copy SharedAssets/Tracks/circuit_data.json -> Assets/StreamingAssets/circuit_data.json
            string srcCircuit = Path.Combine(repoRoot, "SharedAssets", "Tracks", "circuit_data.json");
            if (File.Exists(srcCircuit))
            {
                CopyIfNewer(srcCircuit, Path.Combine(projectRoot, "Assets", "StreamingAssets", "circuit_data.json"));
            }

            // Copy SharedAssets/{Cars,Tracks,Environment,Textures} -> Assets/ImportedSharedAssets/
            // Skip .glb (UE5-only), UE ORM textures, and Previews/ to keep Unity import fast and lean
            string srcShared = Path.Combine(repoRoot, "SharedAssets");
            string[] subFolders = { "Cars", "Tracks", "Environment", "Textures" };
            foreach (string sub in subFolders)
            {
                string srcSub = Path.Combine(srcShared, sub);
                if (!Directory.Exists(srcSub)) continue;

                string dstSub = Path.Combine(projectRoot, ImportedAssetsDir, sub);
                Directory.CreateDirectory(dstSub);

                foreach (string file in Directory.GetFiles(srcSub, "*.*", SearchOption.AllDirectories))
                {
                    string ext = Path.GetExtension(file).ToLowerInvariant();
                    string fname = Path.GetFileName(file).ToLowerInvariant();
                    if (ext == ".glb" || ext == ".gltf" || ext == ".blend" || ext == ".py" ||
                        fname.Contains("_ue_orm"))
                    {
                        continue;
                    }

                    string rel = file.Substring(srcSub.Length).TrimStart(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
                    string dst = Path.Combine(dstSub, rel);
                    Directory.CreateDirectory(Path.GetDirectoryName(dst));
                    CopyIfNewer(file, dst);
                }
            }
        }

        private static void CopyIfNewer(string src, string dst)
        {
            if (!File.Exists(dst) || File.GetLastWriteTimeUtc(src) > File.GetLastWriteTimeUtc(dst) ||
                new FileInfo(src).Length != new FileInfo(dst).Length)
            {
                File.Copy(src, dst, true);
            }
        }

        // =====================================================================
        // Step 2: HDRP Pipeline Assets, Quality Levels & Volume Profile
        // =====================================================================

        private static HDRenderPipelineAsset CreateOrUpdateHdrpAsset(
            string assetName,
            int shadowRes,
            bool supportSsao,
            bool supportSsr,
            bool supportSsgi,
            bool supportVolumetrics,
            bool supportVolumetricClouds,
            bool supportRayTracing)
        {
            string assetPath = $"{SettingsDir}/{assetName}.asset";
            HDRenderPipelineAsset asset = AssetDatabase.LoadAssetAtPath<HDRenderPipelineAsset>(assetPath);
            if (asset == null)
            {
                asset = ScriptableObject.CreateInstance<HDRenderPipelineAsset>();
                AssetDatabase.CreateAsset(asset, assetPath);
            }

            // Configure verified HDRP RenderPipelineSettings struct via SerializedObject for version safety
            var so = new SerializedObject(asset);
            SerializedProperty rps = so.FindProperty("m_RenderPipelineSettings");
            if (rps != null)
            {
                SetBoolProp(rps, "supportSSAO", supportSsao);
                SetBoolProp(rps, "supportSSR", supportSsr);
                SetBoolProp(rps, "supportSSGI", supportSsgi);
                SetBoolProp(rps, "supportVolumetrics", supportVolumetrics);
                SetBoolProp(rps, "supportVolumetricClouds", supportVolumetricClouds);
                SetBoolProp(rps, "supportDecals", true);
                SetBoolProp(rps, "supportMotionVectors", true);
                SetBoolProp(rps, "supportRayTracing", supportRayTracing);
                SetBoolProp(rps, "supportPlanarReflection", true);

                // Configure directional & punctual shadow atlas resolution cleanly
                SerializedProperty shadowParams = rps.FindPropertyRelative("hdShadowInitParams");
                if (shadowParams != null)
                {
                    SetIntProp(shadowParams, "maxDirectionalShadowMapResolution", shadowRes);
                    SetIntProp(shadowParams, "directionalShadowsDepthBits", 32);
                    SerializedProperty punctualAtlas = shadowParams.FindPropertyRelative("punctualLightShadowAtlas");
                    if (punctualAtlas != null)
                    {
                        SetIntProp(punctualAtlas, "shadowAtlasResolution", shadowRes);
                    }
                    SerializedProperty areaAtlas = shadowParams.FindPropertyRelative("areaLightShadowAtlas");
                    if (areaAtlas != null)
                    {
                        SetIntProp(areaAtlas, "shadowAtlasResolution", 2048);
                    }
                }

                // Lock dynamic resolution OFF in pipeline asset per benchmark fairness rules
                SerializedProperty dynRes = rps.FindPropertyRelative("dynamicResolutionSettings");
                if (dynRes != null)
                {
                    SetBoolProp(dynRes, "enabled", false);
                }
            }

            so.ApplyModifiedPropertiesWithoutUndo();
            EditorUtility.SetDirty(asset);
            return asset;
        }

        private static void AssignQualityLevelPipelines(HDRenderPipelineAsset[] tierAssets)
        {
            UnityEngine.Object[] qualityAssets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/QualitySettings.asset");
            if (qualityAssets == null || qualityAssets.Length == 0)
            {
                return;
            }

            var so = new SerializedObject(qualityAssets[0]);
            SerializedProperty list = so.FindProperty("m_QualitySettings");
            if (list != null && list.isArray)
            {
                int count = Mathf.Min(list.arraySize, tierAssets.Length);
                for (int i = 0; i < count; i++)
                {
                    SerializedProperty elem = list.GetArrayElementAtIndex(i);
                    SerializedProperty rpProp = elem.FindPropertyRelative("customRenderPipeline");
                    if (rpProp != null)
                    {
                        rpProp.objectReferenceValue = tierAssets[i];
                    }
                }
            }

            so.ApplyModifiedPropertiesWithoutUndo();
            AssetDatabase.SaveAssets();
        }

        private static VolumeProfile CreateOrUpdateDefaultVolumeProfile()
        {
            VolumeProfile profile = AssetDatabase.LoadAssetAtPath<VolumeProfile>(DefaultVolumeProfilePath);
            if (profile == null)
            {
                profile = ScriptableObject.CreateInstance<VolumeProfile>();
                AssetDatabase.CreateAsset(profile, DefaultVolumeProfilePath);
            }

            var visualEnv = GetOrAddVolumeComponent<VisualEnvironment>(profile);
            visualEnv.skyType.overrideState = true;
            visualEnv.skyType.value = (int)SkyType.PhysicallyBased;

            var pbsSky = GetOrAddVolumeComponent<PhysicallyBasedSky>(profile);
            pbsSky.skyIntensityMode.overrideState = true;
            pbsSky.skyIntensityMode.value = SkyIntensityMode.Multiplier;
            pbsSky.multiplier.overrideState = true;
            pbsSky.multiplier.value = 1.0f;

            var hdriSky = GetOrAddVolumeComponent<HDRISky>(profile);
            hdriSky.active = false;

            var clouds = GetOrAddVolumeComponent<VolumetricClouds>(profile);
            clouds.enable.overrideState = true;
            clouds.enable.value = false;
            clouds.cloudPreset.overrideState = true;
            clouds.cloudPreset.value = VolumetricClouds.CloudPresets.Sparse;

            var fog = GetOrAddVolumeComponent<Fog>(profile);
            fog.enabled.overrideState = true;
            fog.enabled.value = true;
            fog.enableVolumetricFog.overrideState = true;
            fog.enableVolumetricFog.value = true;
            fog.meanFreePath.overrideState = true;
            fog.meanFreePath.value = 4000.0f;
            fog.colorMode.overrideState = true;
            fog.colorMode.value = FogColorMode.ConstantColor;
            fog.color.overrideState = true;
            fog.color.value = new Color(0.72f, 0.82f, 0.94f);

            var exposure = GetOrAddVolumeComponent<Exposure>(profile);
            exposure.mode.overrideState = true;
            exposure.mode.value = ExposureMode.Fixed;
            exposure.fixedExposure.overrideState = true;
            exposure.fixedExposure.value = 14.5f;

            var tonemapping = GetOrAddVolumeComponent<Tonemapping>(profile);
            tonemapping.mode.overrideState = true;
            tonemapping.mode.value = TonemappingMode.ACES;

            var bloom = GetOrAddVolumeComponent<Bloom>(profile);
            bloom.threshold.overrideState = true;
            bloom.threshold.value = 1.0f;
            bloom.intensity.overrideState = true;
            bloom.intensity.value = 0.16f;

            var ssr = GetOrAddVolumeComponent<ScreenSpaceReflection>(profile);
            ssr.enabled.overrideState = true;
            ssr.enabled.value = true;
            ssr.reflectSky.overrideState = true;
            ssr.reflectSky.value = true;

            var gi = GetOrAddVolumeComponent<GlobalIllumination>(profile);
            gi.enable.overrideState = true;
            gi.enable.value = false;

            var ssao = GetOrAddVolumeComponent<ScreenSpaceAmbientOcclusion>(profile);
            ssao.intensity.overrideState = true;
            ssao.intensity.value = 0.65f;
            ssao.radius.overrideState = true;
            ssao.radius.value = 1.6f;

            var contact = GetOrAddVolumeComponent<ContactShadows>(profile);
            contact.enable.overrideState = true;
            contact.enable.value = true;
            contact.length.overrideState = true;
            contact.length.value = 0.22f;
            contact.maxDistance.overrideState = true;
            contact.maxDistance.value = 65.0f;

            var shadows = GetOrAddVolumeComponent<HDShadowSettings>(profile);
            shadows.maxShadowDistance.overrideState = true;
            shadows.maxShadowDistance.value = 160.0f;
            shadows.cascadeShadowSplitCount.overrideState = true;
            shadows.cascadeShadowSplitCount.value = 4;

            EditorUtility.SetDirty(profile);
            return profile;
        }

        // =====================================================================
        // Step 3: HDRP Material Library (100% Slot Parity with Configs)
        // =====================================================================

        private static Dictionary<string, Material> CreateAllHdrpMaterials()
        {
            var map = new Dictionary<string, Material>(StringComparer.Ordinal);
            Shader hdrpLit = Shader.Find("HDRP/Lit");
            Shader hdrpLayered = Shader.Find("HDRP/LayeredLit");
            Shader hdrpDecal = Shader.Find("HDRP/Decal");
            Shader hdrpUnlit = Shader.Find("HDRP/Unlit");
            Shader customAsphalt = Shader.Find("FormulaBenchmark/HDRP/FormulaAsphalt");

            // --- Formula Car Material Slots (8) ---
            map["MAT_CarPaint_Gloss"] = CreateHdrpLitMaterial("MAT_CarPaint_Gloss", hdrpLit, new Color(0.78f, 0.08f, 0.11f), 0.35f, 0.88f, "car_paint", clearCoat: 1.0f, specAA: true);
            map["MAT_CarPaint_Matte"] = CreateHdrpLitMaterial("MAT_CarPaint_Matte", hdrpLit, new Color(0.11f, 0.12f, 0.14f), 0.10f, 0.32f, "car_paint", clearCoat: 0.0f, specAA: true);
            map["MAT_CarbonFiber"] = CreateHdrpLitMaterial("MAT_CarbonFiber", hdrpLit, new Color(0.12f, 0.125f, 0.135f), 0.25f, 0.62f, "carbon_fiber", clearCoat: 0.45f, specAA: true);
            map["MAT_Metal_Dark"] = CreateHdrpLitMaterial("MAT_Metal_Dark", hdrpLit, new Color(0.22f, 0.23f, 0.25f), 0.88f, 0.52f, "metal_dark", clearCoat: 0.0f, specAA: true);
            map["MAT_Rim_Alloy"] = CreateHdrpLitMaterial("MAT_Rim_Alloy", hdrpLit, new Color(0.72f, 0.74f, 0.77f), 0.92f, 0.76f, "rim_alloy", clearCoat: 0.25f, specAA: true);
            map["MAT_Rubber_Tire"] = CreateHdrpLitMaterial("MAT_Rubber_Tire", hdrpLit, new Color(0.08f, 0.082f, 0.088f), 0.0f, 0.26f, "rubber_tire", clearCoat: 0.0f, specAA: true);
            map["MAT_Glass_Visor"] = CreateHdrpLitMaterial("MAT_Glass_Visor", hdrpLit, new Color(0.06f, 0.08f, 0.11f, 0.55f), 0.05f, 0.96f, "glass", clearCoat: 1.0f, transparent: true);
            map["MAT_Emissive_RainLight"] = CreateHdrpLitMaterial("MAT_Emissive_RainLight", hdrpLit, new Color(0.85f, 0.04f, 0.02f), 0.0f, 0.80f, "emissive", emissiveColor: new Color(1.0f, 0.03f, 0.01f) * 1800.0f);

            // --- Track & Environment Material Slots (18) ---
            map["MAT_Asphalt"] = CreateAsphaltMaterial("MAT_Asphalt", hdrpLayered != null ? hdrpLayered : hdrpLit);
            if (customAsphalt != null)
            {
                map["MAT_Asphalt_CustomShader"] = CreateCustomAsphaltShaderMaterial("MAT_Asphalt_CustomShader", customAsphalt);
            }

            map["MAT_Kerb_RedWhite"] = CreateHdrpLitMaterial("MAT_Kerb_RedWhite", hdrpLit, Color.white, 0.0f, 0.36f, "kerb", specAA: true);
            map["MAT_Grass"] = CreateHdrpLitMaterial("MAT_Grass", hdrpLit, new Color(0.24f, 0.38f, 0.16f), 0.0f, 0.15f, "grass", specAA: true);
            map["MAT_Gravel"] = CreateHdrpLitMaterial("MAT_Gravel", hdrpLit, new Color(0.56f, 0.53f, 0.47f), 0.0f, 0.12f, "gravel", specAA: true);
            map["MAT_Concrete_Wall"] = CreateHdrpLitMaterial("MAT_Concrete_Wall", hdrpLit, new Color(0.62f, 0.62f, 0.60f), 0.0f, 0.22f, "concrete", specAA: true);
            map["MAT_Metal_Guardrail"] = CreateHdrpLitMaterial("MAT_Metal_Guardrail", hdrpLit, new Color(0.65f, 0.67f, 0.70f), 0.85f, 0.55f, "guardrail", specAA: true);
            map["MAT_CatchFence"] = CreateHdrpLitMaterial("MAT_CatchFence", hdrpLit, new Color(0.32f, 0.34f, 0.36f), 0.75f, 0.45f, "catchfence", alphaClip: true, doubleSided: true);
            map["MAT_PitBuilding"] = CreateHdrpLitMaterial("MAT_PitBuilding", hdrpLit, new Color(0.76f, 0.78f, 0.81f), 0.15f, 0.42f, "pit_building", specAA: true);
            map["MAT_Grandstand"] = CreateHdrpLitMaterial("MAT_Grandstand", hdrpLit, new Color(0.48f, 0.50f, 0.54f), 0.10f, 0.34f, "grandstand", specAA: true);
            map["MAT_Gantry"] = CreateHdrpLitMaterial("MAT_Gantry", hdrpLit, new Color(0.18f, 0.20f, 0.24f), 0.65f, 0.50f, "gantry", specAA: true);
            map["MAT_Floodlight"] = CreateHdrpLitMaterial("MAT_Floodlight", hdrpLit, new Color(0.75f, 0.77f, 0.80f), 0.80f, 0.55f, "floodlight", emissiveColor: new Color(0.95f, 0.97f, 1.0f) * 300.0f);
            map["MAT_Tree_Bark"] = CreateHdrpLitMaterial("MAT_Tree_Bark", hdrpLit, new Color(0.28f, 0.21f, 0.15f), 0.0f, 0.14f, "bark", specAA: true);
            map["MAT_Tree_Foliage"] = CreateHdrpLitMaterial("MAT_Tree_Foliage", hdrpLit, new Color(0.20f, 0.34f, 0.15f), 0.0f, 0.22f, "foliage", alphaClip: true, doubleSided: true);
            map["MAT_BrakeBoard_50"] = CreateHdrpLitMaterial("MAT_BrakeBoard_50", hdrpLit, Color.white, 0.0f, 0.45f, "brake_50");
            map["MAT_BrakeBoard_100"] = CreateHdrpLitMaterial("MAT_BrakeBoard_100", hdrpLit, Color.white, 0.0f, 0.45f, "brake_100");
            map["MAT_BrakeBoard_150"] = CreateHdrpLitMaterial("MAT_BrakeBoard_150", hdrpLit, Color.white, 0.0f, 0.45f, "brake_150");
            map["MAT_SponsorBoard"] = CreateHdrpLitMaterial("MAT_SponsorBoard", hdrpLit, new Color(0.14f, 0.22f, 0.42f), 0.05f, 0.48f, "sponsor");
            map["MAT_Terrain_Distant"] = CreateHdrpLitMaterial("MAT_Terrain_Distant", hdrpLit, new Color(0.28f, 0.33f, 0.22f), 0.0f, 0.12f, "terrain");

            // --- HDRP Decals (Braking Skidmarks & Localized Puddles) ---
            map["MAT_Decal_Skidmark"] = CreateHdrpDecalMaterial("MAT_Decal_Skidmark", hdrpDecal, new Color(0.07f, 0.07f, 0.075f, 0.72f), 0.42f, true);
            map["MAT_Decal_Puddle"] = CreateHdrpDecalMaterial("MAT_Decal_Puddle", hdrpDecal, new Color(0.08f, 0.09f, 0.11f, 0.55f), 0.97f, false);

            // --- Wing Mirror Unlit RT Materials ---
            map["MAT_Mirror_Left"] = CreateHdrpUnlitMaterial("MAT_Mirror_Left", hdrpUnlit);
            map["MAT_Mirror_Right"] = CreateHdrpUnlitMaterial("MAT_Mirror_Right", hdrpUnlit);

            return map;
        }

        private static Material CreateHdrpLitMaterial(
            string matName,
            Shader shader,
            Color baseColor,
            float metallic,
            float smoothness,
            string texturePrefix,
            float clearCoat = 0.0f,
            bool alphaClip = false,
            bool doubleSided = false,
            bool transparent = false,
            bool specAA = false,
            Color? emissiveColor = null)
        {
            Material mat = LoadOrCreateMaterial(matName, shader);
            mat.SetColor("_BaseColor", baseColor);
            if (mat.HasProperty("_Metallic")) mat.SetFloat("_Metallic", metallic);
            if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", smoothness);
            if (mat.HasProperty("_SmoothnessRemapMax")) mat.SetFloat("_SmoothnessRemapMax", smoothness);

            BindStandardPbrTextures(mat, texturePrefix);

            if (clearCoat > 0.01f)
            {
                mat.EnableKeyword("_MATERIAL_FEATURE_CLEAR_COAT");
                if (mat.HasProperty("_CoatMask")) mat.SetFloat("_CoatMask", clearCoat);
            }
            else
            {
                mat.DisableKeyword("_MATERIAL_FEATURE_CLEAR_COAT");
                if (mat.HasProperty("_CoatMask")) mat.SetFloat("_CoatMask", 0.0f);
            }

            if (specAA)
            {
                if (mat.HasProperty("_EnableGeometricSpecularAA")) mat.SetFloat("_EnableGeometricSpecularAA", 1.0f);
                if (mat.HasProperty("_SpecularAAScreenSpaceVariance")) mat.SetFloat("_SpecularAAScreenSpaceVariance", 0.30f);
                if (mat.HasProperty("_SpecularAAThreshold")) mat.SetFloat("_SpecularAAThreshold", 0.22f);
            }

            if (transparent)
            {
                HDMaterial.SetSurfaceType(mat, true);
            }
            else
            {
                HDMaterial.SetSurfaceType(mat, false);
            }

            if (alphaClip)
            {
                HDMaterial.SetAlphaClipping(mat, true);
                if (mat.HasProperty("_AlphaCutoff")) mat.SetFloat("_AlphaCutoff", 0.45f);
            }

            if (doubleSided && mat.HasProperty("_DoubleSidedEnable"))
            {
                mat.SetFloat("_DoubleSidedEnable", 1.0f);
            }

            if (emissiveColor.HasValue)
            {
                if (mat.HasProperty("_EmissiveColor")) mat.SetColor("_EmissiveColor", emissiveColor.Value);
                if (mat.HasProperty("_EmissiveColorLDR")) mat.SetColor("_EmissiveColorLDR", emissiveColor.Value);
                mat.globalIlluminationFlags = MaterialGlobalIlluminationFlags.RealtimeEmissive;
            }

            HDMaterial.ValidateMaterial(mat);
            EditorUtility.SetDirty(mat);
            return mat;
        }

        private static Material CreateAsphaltMaterial(string matName, Shader shader)
        {
            Material mat = LoadOrCreateMaterial(matName, shader);
            Texture2D albedo = FindImportedTexture("asphalt", "_albedo");
            Texture2D normal = FindImportedTexture("asphalt", "_normal");
            Texture2D maskMap = FindImportedTexture("asphalt", "maskmap");

            if (shader != null && shader.name.Contains("LayeredLit"))
            {
                // 4-Layer HDRP LayeredLit matching Configs/coordinate_and_asset_spec.json vertex RGBA channels:
                // Layer 0 = Base Asphalt, Layer 1 = Racing Line Rubber (R), Layer 2 = Braking Wear (G), Layer 3 = Puddle Basins (B)
                if (mat.HasProperty("_LayerCount")) mat.SetFloat("_LayerCount", 4.0f);
                if (mat.HasProperty("_VertexColorMode")) mat.SetFloat("_VertexColorMode", 1.0f); // Multiply

                if (mat.HasProperty("_BaseColor0")) mat.SetColor("_BaseColor0", new Color(0.32f, 0.33f, 0.35f));
                if (mat.HasProperty("_BaseColor1")) mat.SetColor("_BaseColor1", new Color(0.14f, 0.145f, 0.155f));
                if (mat.HasProperty("_BaseColor2")) mat.SetColor("_BaseColor2", new Color(0.18f, 0.185f, 0.195f));
                if (mat.HasProperty("_BaseColor3")) mat.SetColor("_BaseColor3", new Color(0.12f, 0.13f, 0.15f));

                if (mat.HasProperty("_Smoothness0")) mat.SetFloat("_Smoothness0", 0.28f);
                if (mat.HasProperty("_Smoothness1")) mat.SetFloat("_Smoothness1", 0.54f);
                if (mat.HasProperty("_Smoothness2")) mat.SetFloat("_Smoothness2", 0.34f);
                if (mat.HasProperty("_Smoothness3")) mat.SetFloat("_Smoothness3", 0.92f);

                for (int layer = 0; layer < 4; layer++)
                {
                    if (albedo != null && mat.HasProperty($"_BaseColorMap{layer}")) mat.SetTexture($"_BaseColorMap{layer}", albedo);
                    if (normal != null && mat.HasProperty($"_NormalMap{layer}")) mat.SetTexture($"_NormalMap{layer}", normal);
                    if (maskMap != null && mat.HasProperty($"_MaskMap{layer}")) mat.SetTexture($"_MaskMap{layer}", maskMap);
                }

                if (mat.HasProperty("_EnableGeometricSpecularAA")) mat.SetFloat("_EnableGeometricSpecularAA", 1.0f);
                if (mat.HasProperty("_SpecularAAScreenSpaceVariance")) mat.SetFloat("_SpecularAAScreenSpaceVariance", 0.35f);
                if (mat.HasProperty("_SpecularAAThreshold")) mat.SetFloat("_SpecularAAThreshold", 0.25f);
            }
            else
            {
                if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", new Color(0.30f, 0.31f, 0.33f));
                if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", 0.30f);
                BindStandardPbrTextures(mat, "asphalt");
            }

            HDMaterial.ValidateMaterial(mat);
            EditorUtility.SetDirty(mat);
            return mat;
        }

        private static Material CreateCustomAsphaltShaderMaterial(string matName, Shader shader)
        {
            Material mat = LoadOrCreateMaterial(matName, shader);
            Texture2D albedo = FindImportedTexture("asphalt", "_albedo");
            Texture2D normal = FindImportedTexture("asphalt", "_normal");
            Texture2D maskMap = FindImportedTexture("asphalt", "maskmap");
            if (albedo != null) mat.SetTexture("_BaseColorMap", albedo);
            if (normal != null) mat.SetTexture("_NormalMap", normal);
            if (maskMap != null) mat.SetTexture("_MaskMap", maskMap);
            EditorUtility.SetDirty(mat);
            return mat;
        }

        private static Material CreateHdrpDecalMaterial(string matName, Shader shader, Color color, float smoothness, bool affectAlbedo)
        {
            Material mat = LoadOrCreateMaterial(matName, shader);
            if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", color);
            if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", smoothness);
            if (mat.HasProperty("_AffectAlbedo")) mat.SetFloat("_AffectAlbedo", affectAlbedo ? 1.0f : 0.35f);
            if (mat.HasProperty("_AffectSmoothness")) mat.SetFloat("_AffectSmoothness", 1.0f);
            if (mat.HasProperty("_AffectNormal")) mat.SetFloat("_AffectNormal", affectAlbedo ? 0.0f : 1.0f);
            HDMaterial.ValidateMaterial(mat);
            EditorUtility.SetDirty(mat);
            return mat;
        }

        private static Material CreateHdrpUnlitMaterial(string matName, Shader shader)
        {
            Material mat = LoadOrCreateMaterial(matName, shader);
            if (mat.HasProperty("_UnlitColor")) mat.SetColor("_UnlitColor", Color.white);
            HDMaterial.ValidateMaterial(mat);
            EditorUtility.SetDirty(mat);
            return mat;
        }

        private static Material LoadOrCreateMaterial(string matName, Shader shader)
        {
            string matPath = $"{MaterialsDir}/{matName}.mat";
            Material mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
            if (mat == null)
            {
                mat = new Material(shader != null ? shader : Shader.Find("HDRP/Lit"));
                AssetDatabase.CreateAsset(mat, matPath);
            }
            else if (shader != null && mat.shader != shader)
            {
                mat.shader = shader;
            }

            return mat;
        }

        private static void BindStandardPbrTextures(Material mat, string prefix)
        {
            if (string.IsNullOrEmpty(prefix)) return;

            Texture2D albedo = FindImportedTexture(prefix, "_albedo") ?? FindImportedTexture(prefix, "_basecolor");
            Texture2D normal = FindImportedTexture(prefix, "_normal");
            Texture2D maskMap = FindImportedTexture(prefix, "maskmap");

            if (albedo != null && mat.HasProperty("_BaseColorMap"))
            {
                mat.SetTexture("_BaseColorMap", albedo);
            }

            if (normal != null && mat.HasProperty("_NormalMap"))
            {
                mat.SetTexture("_NormalMap", normal);
                mat.EnableKeyword("_NORMALMAP");
            }

            if (maskMap != null && mat.HasProperty("_MaskMap"))
            {
                mat.SetTexture("_MaskMap", maskMap);
                mat.EnableKeyword("_MASKMAP");
            }
        }

        private static Texture2D FindImportedTexture(string keywordA, string keywordB)
        {
            string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { ImportedAssetsDir });
            for (int i = 0; i < guids.Length; i++)
            {
                string path = AssetDatabase.GUIDToAssetPath(guids[i]);
                string fname = Path.GetFileNameWithoutExtension(path).ToLowerInvariant();
                if (fname.Contains(keywordA.ToLowerInvariant()) && fname.Contains(keywordB.ToLowerInvariant()))
                {
                    return AssetDatabase.LoadAssetAtPath<Texture2D>(path);
                }
            }

            return null;
        }

        private static Cubemap FindImportedSkyCubemap(string weatherKey)
        {
            string[] guids = AssetDatabase.FindAssets("t:Cubemap", new[] { ImportedAssetsDir });
            for (int i = 0; i < guids.Length; i++)
            {
                string path = AssetDatabase.GUIDToAssetPath(guids[i]);
                if (Path.GetFileNameWithoutExtension(path).IndexOf(weatherKey, StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    return AssetDatabase.LoadAssetAtPath<Cubemap>(path);
                }
            }

            return null;
        }

        private static void ReimportImportedMeshes()
        {
            string[] guids = AssetDatabase.FindAssets("t:Model", new[] { ImportedAssetsDir });
            for (int i = 0; i < guids.Length; i++)
            {
                string path = AssetDatabase.GUIDToAssetPath(guids[i]);
                AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate);
            }
        }

        // =====================================================================
        // Step 4: Hero Formula Car Prefab (3 LODs + 4 Wheels + Mirrors)
        // =====================================================================

        private static GameObject CreateFormulaCarPrefab(Dictionary<string, Material> materials)
        {
            var root = new GameObject("FormulaCar_HDRP");
            root.tag = "FormulaCar";
            int carLayer = LayerMask.NameToLayer("FormulaCar");
            if (carLayer >= 0) root.layer = carLayer;

            var ctrl = root.AddComponent<FormulaCarController>();

            var chassisRoot = new GameObject("ChassisVisual");
            chassisRoot.transform.SetParent(root.transform, false);
            ctrl.chassisVisualRoot = chassisRoot.transform;

            // Body LOD0 / LOD1 / LOD2 matching Configs/coordinate_and_asset_spec.json thresholds (0.35 / 0.12 / 0.02)
            GameObject bodyLod0 = InstantiateMeshOrFallback("Cars/formula_car_body_lod0.obj", "Body_LOD0", chassisRoot.transform, materials["MAT_CarPaint_Gloss"], new Vector3(1.85f, 0.72f, 5.40f), new Vector3(0f, 0.42f, 0f));
            GameObject bodyLod1 = InstantiateMeshOrFallback("Cars/formula_car_body_lod1.obj", "Body_LOD1", chassisRoot.transform, materials["MAT_CarPaint_Gloss"], new Vector3(1.85f, 0.72f, 5.40f), new Vector3(0f, 0.42f, 0f));
            GameObject bodyLod2 = InstantiateMeshOrFallback("Cars/formula_car_body_lod2.obj", "Body_LOD2", chassisRoot.transform, materials["MAT_CarPaint_Gloss"], new Vector3(1.85f, 0.72f, 5.40f), new Vector3(0f, 0.42f, 0f));

            // Steering wheel pivot inside cockpit
            var steerPivot = new GameObject("SteeringWheelPivot");
            steerPivot.transform.SetParent(chassisRoot.transform, false);
            steerPivot.transform.localPosition = new Vector3(0.0f, 0.56f, 0.58f);
            steerPivot.transform.localRotation = Quaternion.Euler(18.0f, 0.0f, 0.0f);
            ctrl.steeringWheelPivot = steerPivot.transform;
            InstantiateMeshOrFallback("Cars/formula_steering_wheel.obj", "SteeringWheel", steerPivot.transform, materials["MAT_CarbonFiber"], new Vector3(0.28f, 0.16f, 0.04f), Vector3.zero);

            // Wing mirror mounts & quad reflectors
            ctrl.mirrorLeftMount = CreateMirrorAssembly(chassisRoot.transform, "Mirror_Left", new Vector3(-0.66f, 0.58f, 0.52f), 168.0f, materials["MAT_Mirror_Left"]);
            ctrl.mirrorRightMount = CreateMirrorAssembly(chassisRoot.transform, "Mirror_Right", new Vector3(0.66f, 0.58f, 0.52f), -168.0f, materials["MAT_Mirror_Right"]);

            // FIA Rear Rain Light
            var rainLight = GameObject.CreatePrimitive(PrimitiveType.Cube);
            rainLight.name = "FIA_RainLight";
            rainLight.transform.SetParent(chassisRoot.transform, false);
            rainLight.transform.localPosition = new Vector3(0.0f, 0.34f, -2.58f);
            rainLight.transform.localScale = new Vector3(0.065f, 0.11f, 0.03f);
            UnityEngine.Object.DestroyImmediate(rainLight.GetComponent<Collider>());
            rainLight.GetComponent<Renderer>().sharedMaterial = materials["MAT_Emissive_RainLight"];
            ctrl.rainLightRenderer = rainLight.GetComponent<Renderer>();

            // 4 Independent Wheels (Front track 1.56m @ Z=+1.70m, Rear track 1.56m @ Z=-1.70m, radius 0.36m)
            float halfTrack = FormulaCarController.TrackWidthM * 0.5f;
            float wheelY = FormulaCarController.WheelRadiusM;
            ctrl.wheelSteerFL = CreateWheelAssembly(root.transform, "FL", new Vector3(-halfTrack, wheelY, FormulaCarController.FrontAxleZ), true, materials, out ctrl.wheelSpinFL);
            ctrl.wheelSteerFR = CreateWheelAssembly(root.transform, "FR", new Vector3(halfTrack, wheelY, FormulaCarController.FrontAxleZ), true, materials, out ctrl.wheelSpinFR);
            CreateWheelAssembly(root.transform, "RL", new Vector3(-halfTrack, wheelY, FormulaCarController.RearAxleZ), false, materials, out ctrl.wheelSpinRL);
            CreateWheelAssembly(root.transform, "RR", new Vector3(halfTrack, wheelY, FormulaCarController.RearAxleZ), false, materials, out ctrl.wheelSpinRR);

            // Configure LODGroup on chassis body
            var lodGroup = root.AddComponent<LODGroup>();
            lodGroup.fadeMode = LODFadeMode.CrossFade;
            lodGroup.animateCrossFading = true;
            lodGroup.SetLODs(new[]
            {
                new LOD(0.35f, bodyLod0.GetComponentsInChildren<Renderer>(true)),
                new LOD(0.12f, bodyLod1.GetComponentsInChildren<Renderer>(true)),
                new LOD(0.02f, bodyLod2.GetComponentsInChildren<Renderer>(true))
            });
            lodGroup.RecalculateBounds();
            ctrl.carLodGroup = lodGroup;

            GameObject prefab = PrefabUtility.SaveAsPrefabAsset(root, CarPrefabPath);
            UnityEngine.Object.DestroyImmediate(root);
            return prefab;
        }

        private static Transform CreateWheelAssembly(
            Transform carRoot,
            string corner,
            Vector3 localPos,
            bool isFront,
            Dictionary<string, Material> materials,
            out Transform spinPivot)
        {
            var steerGo = new GameObject($"WheelSteer_{corner}");
            steerGo.transform.SetParent(carRoot, false);
            steerGo.transform.localPosition = localPos;

            var spinGo = new GameObject($"WheelSpin_{corner}");
            spinGo.transform.SetParent(steerGo.transform, false);
            spinPivot = spinGo.transform;

            string baseMesh = isFront ? "Cars/formula_wheel_front" : "Cars/formula_wheel_rear";
            float tireW = isFront ? 0.305f : 0.375f;

            GameObject w0 = InstantiateMeshOrFallback($"{baseMesh}_lod0.obj", $"Wheel_{corner}_LOD0", spinGo.transform, materials["MAT_Rubber_Tire"], new Vector3(tireW, 0.72f, 0.72f), Vector3.zero);
            GameObject w1 = InstantiateMeshOrFallback($"{baseMesh}_lod1.obj", $"Wheel_{corner}_LOD1", spinGo.transform, materials["MAT_Rubber_Tire"], new Vector3(tireW, 0.72f, 0.72f), Vector3.zero);
            GameObject w2 = InstantiateMeshOrFallback($"{baseMesh}_lod2.obj", $"Wheel_{corner}_LOD2", spinGo.transform, materials["MAT_Rubber_Tire"], new Vector3(tireW, 0.72f, 0.72f), Vector3.zero);

            var lg = spinGo.AddComponent<LODGroup>();
            lg.SetLODs(new[]
            {
                new LOD(0.35f, w0.GetComponentsInChildren<Renderer>(true)),
                new LOD(0.12f, w1.GetComponentsInChildren<Renderer>(true)),
                new LOD(0.02f, w2.GetComponentsInChildren<Renderer>(true))
            });
            lg.RecalculateBounds();
            return steerGo.transform;
        }

        private static Transform CreateMirrorAssembly(Transform parent, string name, Vector3 localPos, float cameraYaw, Material mirrorMat)
        {
            var mount = new GameObject(name);
            mount.transform.SetParent(parent, false);
            mount.transform.localPosition = localPos;
            mount.transform.localRotation = Quaternion.Euler(2.0f, cameraYaw, 0.0f);

            var quad = GameObject.CreatePrimitive(PrimitiveType.Quad);
            quad.name = $"{name}_Glass";
            quad.transform.SetParent(parent, false);
            quad.transform.localPosition = localPos + new Vector3(0.0f, 0.0f, -0.02f);
            quad.transform.localRotation = Quaternion.Euler(0.0f, cameraYaw > 0 ? 15.0f : -15.0f, 0.0f);
            quad.transform.localScale = new Vector3(0.14f, 0.055f, 1.0f);
            UnityEngine.Object.DestroyImmediate(quad.GetComponent<Collider>());
            int mirrorHiddenLayer = LayerMask.NameToLayer("MirrorHidden");
            if (mirrorHiddenLayer >= 0) quad.layer = mirrorHiddenLayer;
            quad.GetComponent<Renderer>().sharedMaterial = mirrorMat;

            return mount.transform;
        }

        // =====================================================================
        // Step 5: Construct FormulaCircuit_HDRP.unity Scene
        // =====================================================================

        private static void BuildMainHdrpScene(
            CircuitData circuitData,
            VolumeProfile defaultProfile,
            Dictionary<string, Material> materials,
            GameObject carPrefabAsset)
        {
            Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

            // 1. Global HDRP Volume
            var volGo = new GameObject("HDRP_GlobalVolume");
            var volume = volGo.AddComponent<Volume>();
            volume.isGlobal = true;
            volume.priority = 10.0f;
            volume.sharedProfile = defaultProfile;

            // 2. Physical Sun Directional Light
            var sunGo = new GameObject("SunDirectionalLight");
            sunGo.transform.rotation = Quaternion.Euler(58.0f, 145.0f, 0.0f);
            var sunLight = sunGo.AddComponent<Light>();
            sunLight.type = LightType.Directional;
            sunLight.shadows = LightShadows.Soft;
            sunLight.useColorTemperature = true;
            sunLight.colorTemperature = 5800.0f;
            var hdSun = sunGo.AddComponent<HDAdditionalLightData>();
            hdSun.SetShadowResolution(2048);
            hdSun.useContactShadow.useOverride = true;
            hdSun.useContactShadow.@override = true;
            HdrpEnvironmentController.SetLightPhysicalIntensity(sunLight, 95000.0f, LightUnit.Lux);

            // 3. Build 6 Circuit Sectors & Props
            var circuitRoot = new GameObject("ApexSovereignCircuit");
            var sectorGroups = new List<TrackSectorOptimizer.SectorRuntimeGroup>();
            var allFloodlights = new List<Light>();
            var allPitAreaLights = new List<Light>();
            var allReflectionProbes = new List<ReflectionProbe>();
            var allPuddleDecals = new List<DecalProjector>();
            var allSkidmarkDecals = new List<DecalProjector>();

            var sectorTransformMap = new Dictionary<int, Transform>();
            int sectorCount = Mathf.Max(circuitData.sectorCount, 6);
            for (int s = 0; s < sectorCount; s++)
            {
                var secGo = new GameObject($"Sector_{s}");
                secGo.tag = "TrackSector";
                secGo.transform.SetParent(circuitRoot.transform, false);
                sectorTransformMap[s] = secGo.transform;

                var grp = new TrackSectorOptimizer.SectorRuntimeGroup
                {
                    sectorId = s,
                    rootObject = secGo
                };
                sectorGroups.Add(grp);

                SectorData secData = (s < circuitData.sectors.Count) ? circuitData.sectors[s] : null;
                if (secData != null)
                {
                    InstantiateTrackMesh(secData.asphaltMesh, $"Asphalt_S{s}", secGo.transform, materials["MAT_Asphalt"], "TrackSurface");
                    InstantiateTrackMesh(secData.kerbsMesh, $"Kerbs_S{s}", secGo.transform, materials["MAT_Kerb_RedWhite"], "TrackSurface");
                    InstantiateTrackMesh(secData.runoffMesh, $"Runoff_S{s}", secGo.transform, materials["MAT_Grass"], "TrackSurface");
                    InstantiateTrackMesh(secData.barriersMesh, $"Barriers_S{s}", secGo.transform, materials["MAT_Concrete_Wall"], "TrackProp");
                }
            }

            // Distant terrain backdrop
            InstantiateTrackMesh("SharedAssets/Tracks/terrain_distant.obj", "Terrain_Distant", circuitRoot.transform, materials["MAT_Terrain_Distant"], "TrackProp");

            // Props: Pit Buildings, Grandstands, Gantries, Floodlights, Trees (LOD0-2), Brake Boards, Billboards
            SpawnPropGroup(circuitData.props.pitBuildings, "PitBuilding", sectorTransformMap, materials["MAT_PitBuilding"]);
            SpawnPropGroup(circuitData.props.grandstands, "Grandstand", sectorTransformMap, materials["MAT_Grandstand"]);
            SpawnPropGroup(circuitData.props.gantries, "Gantry", sectorTransformMap, materials["MAT_Gantry"]);

            // Night Floodlights (Mesh + HDRP Physical Lumen SpotLight)
            for (int i = 0; i < circuitData.props.floodlights.Count; i++)
            {
                FloodlightPlacement fl = circuitData.props.floodlights[i];
                Transform parent = GetSectorParent(sectorTransformMap, fl.sectorId, circuitRoot.transform);
                InstantiatePropMesh(fl.mesh, $"Floodlight_{i:D2}", parent, fl.pos, fl.yawDeg, Vector3.one, materials["MAT_Floodlight"]);

                var lightGo = new GameObject($"Floodlight_Spot_{i:D2}");
                lightGo.tag = "TrackFloodlight";
                lightGo.transform.SetParent(parent, false);
                lightGo.transform.position = fl.lightPos;
                Vector3 dir = fl.lightDir.sqrMagnitude > 1e-4f ? fl.lightDir.normalized : new Vector3(0f, -0.85f, 0.52f).normalized;
                lightGo.transform.rotation = Quaternion.LookRotation(dir, Vector3.up);

                var spot = lightGo.AddComponent<Light>();
                spot.type = LightType.Spot;
                spot.range = 65.0f;
                spot.spotAngle = 78.0f;
                spot.useColorTemperature = true;
                spot.colorTemperature = 5600.0f;
                spot.shadows = (i % 2 == 0) ? LightShadows.Soft : LightShadows.None;
                spot.enabled = false;
                var hdSpot = lightGo.AddComponent<HDAdditionalLightData>();
                hdSpot.SetShadowResolution(512);
                HdrpEnvironmentController.SetLightPhysicalIntensity(spot, 180000.0f, LightUnit.Lumen);

                allFloodlights.Add(spot);
                if (fl.sectorId >= 0 && fl.sectorId < sectorGroups.Count)
                {
                    sectorGroups[fl.sectorId].floodlights.Add(spot);
                }
            }

            // Trees with 3-level LODGroup
            for (int i = 0; i < circuitData.props.trees.Count; i++)
            {
                TreePlacement tr = circuitData.props.trees[i];
                Transform parent = GetSectorParent(sectorTransformMap, tr.sectorId, circuitRoot.transform);
                var treeRoot = new GameObject($"Tree_{tr.variant}_{i:D3}");
                treeRoot.tag = "TrackProp";
                treeRoot.transform.SetParent(parent, false);
                treeRoot.transform.position = tr.pos;
                treeRoot.transform.rotation = Quaternion.Euler(0f, tr.yawDeg, 0f);
                treeRoot.transform.localScale = Vector3.one * Mathf.Max(tr.scale, 0.2f);

                GameObject t0 = InstantiateTrackMesh(tr.meshLod0, "LOD0", treeRoot.transform, materials["MAT_Tree_Foliage"], "TrackProp");
                GameObject t1 = InstantiateTrackMesh(tr.meshLod1, "LOD1", treeRoot.transform, materials["MAT_Tree_Foliage"], "TrackProp");
                GameObject t2 = InstantiateTrackMesh(tr.meshLod2, "LOD2", treeRoot.transform, materials["MAT_Tree_Foliage"], "TrackProp");

                if (t0 != null && t1 != null && t2 != null)
                {
                    var lg = treeRoot.AddComponent<LODGroup>();
                    lg.SetLODs(new[]
                    {
                        new LOD(0.28f, t0.GetComponentsInChildren<Renderer>(true)),
                        new LOD(0.08f, t1.GetComponentsInChildren<Renderer>(true)),
                        new LOD(0.015f, t2.GetComponentsInChildren<Renderer>(true))
                    });
                    lg.RecalculateBounds();
                }
            }

            // Brake Boards (50 / 100 / 150)
            for (int i = 0; i < circuitData.props.brakeBoards.Count; i++)
            {
                BrakeBoardPlacement bb = circuitData.props.brakeBoards[i];
                Transform parent = GetSectorParent(sectorTransformMap, bb.sectorId, circuitRoot.transform);
                string matKey = $"MAT_BrakeBoard_{bb.distanceLabel}";
                Material mat = materials.TryGetValue(matKey, out Material m) ? m : materials["MAT_BrakeBoard_100"];
                InstantiatePropMesh(bb.mesh, $"BrakeBoard_{bb.distanceLabel}_{i:D2}", parent, bb.pos, bb.yawDeg, Vector3.one, mat);
            }

            // Sponsor Billboards
            for (int i = 0; i < circuitData.props.billboards.Count; i++)
            {
                BillboardPlacement bi = circuitData.props.billboards[i];
                Transform parent = GetSectorParent(sectorTransformMap, bi.sectorId, circuitRoot.transform);
                InstantiatePropMesh(bi.mesh, $"Billboard_{bi.sponsorIdx}_{i:D2}", parent, bi.pos, bi.yawDeg, Vector3.one, materials["MAT_SponsorBoard"]);
            }

            // 4. Pit Lane HDRP Rectangular Area Lights (along main straight pit complex)
            var pitLightsRoot = new GameObject("PitLane_AreaLights");
            pitLightsRoot.transform.SetParent(circuitRoot.transform, false);
            for (int i = 0; i < 6; i++)
            {
                float dist = Mathf.Repeat(40.0f + i * 55.0f, circuitData.totalLengthM);
                TrackSample sample = GetNearestSample(circuitData, dist);
                Vector3 pos = sample.pos + sample.right * 13.5f + Vector3.up * 5.2f;

                var areaGo = new GameObject($"PitAreaLight_{i:D2}");
                areaGo.transform.SetParent(pitLightsRoot.transform, false);
                areaGo.transform.position = pos;
                areaGo.transform.rotation = Quaternion.Euler(90.0f, 0.0f, 0.0f);

                var areaLight = areaGo.AddComponent<Light>();
                areaLight.type = LightType.Rectangle;
                areaLight.range = 32.0f;
                areaLight.useColorTemperature = true;
                areaLight.colorTemperature = 5200.0f;
                areaLight.shadows = LightShadows.None;
                areaLight.enabled = false;

                var hdArea = areaGo.AddComponent<HDAdditionalLightData>();
                hdArea.shapeWidth = 8.0f;
                hdArea.shapeHeight = 2.4f;
                HdrpEnvironmentController.SetLightPhysicalIntensity(areaLight, 48000.0f, LightUnit.Lumen);
                allPitAreaLights.Add(areaLight);
            }

            // 5. Localized HDRP Decals: Braking Skidmarks & Wet Puddle Basins along Track
            SpawnTrackDecals(circuitData, sectorTransformMap, sectorGroups, materials, allSkidmarkDecals, allPuddleDecals);

            // 6. Main-Straight HDRP PlanarReflectionProbe (crisp wet-asphalt reflections!)
            TrackSample straightMid = GetNearestSample(circuitData, 220.0f);
            var planarGo = new GameObject("HDRP_MainStraight_PlanarReflectionProbe");
            planarGo.transform.SetParent(circuitRoot.transform, false);
            planarGo.transform.position = straightMid.pos + Vector3.up * 0.02f;
            planarGo.transform.rotation = Quaternion.LookRotation(straightMid.tangent, Vector3.up);

            var planarProbe = planarGo.AddComponent<PlanarReflectionProbe>();
            planarProbe.mode = ProbeSettings.Mode.Realtime;
            planarProbe.realtimeMode = ProbeSettings.RealtimeMode.EveryFrame;
            planarProbe.influenceVolume.shape = InfluenceShape.Box;
            planarProbe.influenceVolume.boxSize = new Vector3(45.0f, 18.0f, 720.0f);

            // 7. Track-Spline Reflection Probes
            if (circuitData.props.reflectionProbes.Count > 0)
            {
                for (int i = 0; i < circuitData.props.reflectionProbes.Count; i++)
                {
                    ReflectionProbePlacement rpData = circuitData.props.reflectionProbes[i];
                    Transform parent = GetSectorParent(sectorTransformMap, rpData.sectorId, circuitRoot.transform);
                    ReflectionProbe rp = CreateHdrpReflectionProbe(rpData.id, parent, rpData.pos, rpData.boxSize);
                    allReflectionProbes.Add(rp);
                    if (rpData.sectorId >= 0 && rpData.sectorId < sectorGroups.Count)
                    {
                        sectorGroups[rpData.sectorId].probes.Add(rp);
                    }
                }
            }
            else
            {
                // Ensure 6 spline reflection probes exist (1 per sector) even on fallback circuits
                for (int s = 0; s < 6; s++)
                {
                    float dist = (s + 0.5f) * (circuitData.totalLengthM / 6.0f);
                    TrackSample sm = GetNearestSample(circuitData, dist);
                    Transform parent = GetSectorParent(sectorTransformMap, s, circuitRoot.transform);
                    ReflectionProbe rp = CreateHdrpReflectionProbe($"TrackProbe_S{s}", parent, sm.pos + Vector3.up * 3.5f, new Vector3(55f, 20f, 260f));
                    allReflectionProbes.Add(rp);
                    sectorGroups[s].probes.Add(rp);
                }
            }

            // Collect prop renderers for TrackSectorOptimizer
            for (int s = 0; s < sectorGroups.Count; s++)
            {
                var renderers = sectorGroups[s].rootObject.GetComponentsInChildren<Renderer>(true);
                for (int r = 0; r < renderers.Length; r++)
                {
                    if (!renderers[r].CompareTag("TrackSurface"))
                    {
                        sectorGroups[s].propRenderers.Add(renderers[r]);
                    }
                }
            }

            // 8. Main Benchmark Camera (HDRP Physical Camera)
            var camGo = new GameObject("MainCamera");
            camGo.tag = "MainCamera";
            var cam = camGo.AddComponent<Camera>();
            cam.nearClipPlane = 0.08f;
            cam.farClipPlane = 2500.0f;
            cam.usePhysicalProperties = true;
            cam.sensorSize = new Vector2(36.0f, 24.0f);
            cam.gateFit = Camera.GateFitMode.Vertical;
            cam.fieldOfView = 48.0f;
            cam.allowDynamicResolution = false;

            var hdCam = camGo.AddComponent<HDAdditionalCameraData>();
            hdCam.antialiasing = HDAdditionalCameraData.AntialiasingMode.TemporalAntialiasing;
            hdCam.TAAQuality = HDAdditionalCameraData.TAAQualityLevel.Medium;
            hdCam.allowDynamicResolution = false;
            var cameraRig = camGo.AddComponent<CameraRigController>();
            cameraRig.targetCamera = cam;
            cameraRig.hdCameraData = hdCam;

            // 9. BenchmarkSystem Orchestrator Root (wires every subsystem cleanly)
            var sysGo = new GameObject("BenchmarkSystem");
            var spline = sysGo.AddComponent<TrackSpline>();
            var gridMgr = sysGo.AddComponent<RaceGridManager>();
            var asphaltCtrl = sysGo.AddComponent<HdrpAsphaltMaterialController>();
            var envCtrl = sysGo.AddComponent<HdrpEnvironmentController>();
            var mirrorCtrl = sysGo.AddComponent<AdaptiveMirrorController>();
            var sectorOpt = sysGo.AddComponent<TrackSectorOptimizer>();
            var cpuLoad = sysGo.AddComponent<CpuSimulationLoad>();
            var qualCtrl = sysGo.AddComponent<HdrpQualityAndAblationController>();
            var runner = sysGo.AddComponent<BenchmarkRunner>();

            cameraRig.trackSpline = spline;

            gridMgr.trackSpline = spline;
            if (carPrefabAsset != null)
            {
                gridMgr.carPrefab = carPrefabAsset.GetComponent<FormulaCarController>();
            }

            asphaltCtrl.asphaltMaterials.Add(materials["MAT_Asphalt"]);
            if (materials.TryGetValue("MAT_Asphalt_CustomShader", out Material customAspMat))
            {
                asphaltCtrl.asphaltMaterials.Add(customAspMat);
            }
            asphaltCtrl.puddleDecals.AddRange(allPuddleDecals);
            asphaltCtrl.skidmarkDecals.AddRange(allSkidmarkDecals);

            envCtrl.globalVolume = volume;
            envCtrl.sunLight = sunLight;
            envCtrl.nightFloodlights.AddRange(allFloodlights);
            envCtrl.pitAreaLights.AddRange(allPitAreaLights);
            envCtrl.mainStraightPlanarProbe = planarProbe;
            envCtrl.trackReflectionProbes.AddRange(allReflectionProbes);
            envCtrl.asphaltController = asphaltCtrl;
            envCtrl.skyCubemapSunnyNoon = FindImportedSkyCubemap("sunny_noon");
            envCtrl.skyCubemapSunsetDusk = FindImportedSkyCubemap("sunset_dusk");
            envCtrl.skyCubemapOvercastWet = FindImportedSkyCubemap("overcast_wet");
            envCtrl.skyCubemapNightRace = FindImportedSkyCubemap("night_race");

            mirrorCtrl.leftMirrorMaterial = materials["MAT_Mirror_Left"];
            mirrorCtrl.rightMirrorMaterial = materials["MAT_Mirror_Right"];

            sectorOpt.trackSpline = spline;
            sectorOpt.raceGridManager = gridMgr;
            sectorOpt.mainStraightPlanarProbe = planarProbe;
            sectorOpt.sectors.AddRange(sectorGroups);

            qualCtrl.cameraRig = cameraRig;
            qualCtrl.environmentController = envCtrl;
            qualCtrl.raceGridManager = gridMgr;
            qualCtrl.mirrorController = mirrorCtrl;
            qualCtrl.sectorOptimizer = sectorOpt;

            runner.trackSpline = spline;
            runner.raceGridManager = gridMgr;
            runner.cameraRig = cameraRig;
            runner.environmentController = envCtrl;
            runner.qualityAblationController = qualCtrl;
            runner.sectorOptimizer = sectorOpt;
            runner.mirrorController = mirrorCtrl;
            runner.cpuSimulationLoad = cpuLoad;

            EditorSceneManager.SaveScene(scene, MainScenePath);
            Debug.Log($"[ProjectBootstrap-HDRP] Saved scene: {MainScenePath}");
        }

        private static void SpawnTrackDecals(
            CircuitData circuitData,
            Dictionary<int, Transform> sectorMap,
            List<TrackSectorOptimizer.SectorRuntimeGroup> sectorGroups,
            Dictionary<string, Material> materials,
            List<DecalProjector> skidmarksOut,
            List<DecalProjector> puddlesOut)
        {
            if (circuitData.samples == null || circuitData.samples.Count == 0)
            {
                return;
            }

            // Braking-zone skidmarks before heavy corners
            float[] skidDistances = { 620f, 1480f, 1980f };
            for (int i = 0; i < skidDistances.Length; i++)
            {
                TrackSample sm = GetNearestSample(circuitData, skidDistances[i]);
                Transform parent = GetSectorParent(sectorMap, sm.sectorId, null);
                var go = new GameObject($"Decal_Skidmark_{i:D2}");
                go.transform.SetParent(parent, false);
                go.transform.position = sm.pos + sm.right * sm.racelineOffsetM + Vector3.up * 0.25f;
                go.transform.rotation = Quaternion.LookRotation(Vector3.down, sm.tangent);

                var dp = go.AddComponent<DecalProjector>();
                dp.material = materials["MAT_Decal_Skidmark"];
                dp.size = new Vector3(3.2f, 26.0f, 1.2f);
                dp.drawDistance = 260.0f;
                dp.fadeFactor = 0.85f;

                skidmarksOut.Add(dp);
                if (sm.sectorId >= 0 && sm.sectorId < sectorGroups.Count) sectorGroups[sm.sectorId].decals.Add(dp);
            }

            // Localized puddle depressions on main straight & apex exits
            float[] puddleDistances = { 165f, 240f, 380f, 960f, 1590f, 2110f };
            for (int i = 0; i < puddleDistances.Length; i++)
            {
                TrackSample sm = GetNearestSample(circuitData, puddleDistances[i]);
                Transform parent = GetSectorParent(sectorMap, sm.sectorId, null);
                var go = new GameObject($"Decal_Puddle_{i:D2}");
                go.transform.SetParent(parent, false);
                float lat = (i % 2 == 0) ? -1.8f : 1.6f;
                go.transform.position = sm.pos + sm.right * lat + Vector3.up * 0.25f;
                go.transform.rotation = Quaternion.LookRotation(Vector3.down, sm.tangent);

                var dp = go.AddComponent<DecalProjector>();
                dp.material = materials["MAT_Decal_Puddle"];
                dp.size = new Vector3(5.5f, 18.0f, 1.2f);
                dp.drawDistance = 320.0f;
                dp.fadeFactor = 0.0f;
                dp.enabled = false;

                puddlesOut.Add(dp);
                if (sm.sectorId >= 0 && sm.sectorId < sectorGroups.Count) sectorGroups[sm.sectorId].decals.Add(dp);
            }
        }

        private static ReflectionProbe CreateHdrpReflectionProbe(string probeName, Transform parent, Vector3 pos, Vector3 boxSize)
        {
            var go = new GameObject(probeName);
            go.transform.SetParent(parent, false);
            go.transform.position = pos;

            var rp = go.AddComponent<ReflectionProbe>();
            rp.mode = ReflectionProbeMode.Realtime;
            rp.refreshMode = ReflectionProbeRefreshMode.ViaScripting;
            rp.boxProjection = true;
            rp.size = boxSize;
            rp.resolution = 256;

            var hdRefl = go.AddComponent<HDAdditionalReflectionData>();
            hdRefl.mode = ProbeSettings.Mode.Realtime;
            hdRefl.realtimeMode = ProbeSettings.RealtimeMode.OnDemand;
            hdRefl.influenceVolume.shape = InfluenceShape.Box;
            hdRefl.influenceVolume.boxSize = boxSize;

            return rp;
        }

        // =====================================================================
        // Asset Instantiation Helpers
        // =====================================================================

        private static GameObject InstantiateMeshOrFallback(
            string relSharedPath,
            string instanceName,
            Transform parent,
            Material fallbackMat,
            Vector3 fallbackScale,
            Vector3 fallbackLocalPos)
        {
            string unityAssetPath = ResolveImportedAssetPath(relSharedPath);
            GameObject imported = !string.IsNullOrEmpty(unityAssetPath)
                ? AssetDatabase.LoadAssetAtPath<GameObject>(unityAssetPath)
                : null;

            if (imported != null)
            {
                GameObject inst = (GameObject)PrefabUtility.InstantiatePrefab(imported, parent);
                inst.name = instanceName;
                inst.transform.localPosition = Vector3.zero;
                inst.transform.localRotation = Quaternion.identity;
                inst.transform.localScale = Vector3.one;
                EnsureValidHdrpMaterials(inst, fallbackMat);
                return inst;
            }

            var primitive = GameObject.CreatePrimitive(PrimitiveType.Cube);
            primitive.name = $"{instanceName}_Fallback";
            primitive.transform.SetParent(parent, false);
            primitive.transform.localPosition = fallbackLocalPos;
            primitive.transform.localScale = fallbackScale;
            UnityEngine.Object.DestroyImmediate(primitive.GetComponent<Collider>());
            if (fallbackMat != null)
            {
                primitive.GetComponent<Renderer>().sharedMaterial = fallbackMat;
            }
            return primitive;
        }

        private static GameObject InstantiateTrackMesh(string sharedRelPath, string objName, Transform parent, Material fallbackMat, string tag)
        {
            string unityAssetPath = ResolveImportedAssetPath(sharedRelPath);
            if (string.IsNullOrEmpty(unityAssetPath))
            {
                return null;
            }

            GameObject model = AssetDatabase.LoadAssetAtPath<GameObject>(unityAssetPath);
            if (model == null)
            {
                return null;
            }

            GameObject inst = (GameObject)PrefabUtility.InstantiatePrefab(model, parent);
            inst.name = objName;
            inst.tag = tag;
            EnsureValidHdrpMaterials(inst, fallbackMat);
            ApplyTagRecursively(inst.transform, tag);
            return inst;
        }

        private static void SpawnPropGroup(
            List<PropPlacement> list,
            string prefix,
            Dictionary<int, Transform> sectorMap,
            Material fallbackMat)
        {
            for (int i = 0; i < list.Count; i++)
            {
                PropPlacement p = list[i];
                Transform parent = GetSectorParent(sectorMap, p.sectorId, null);
                InstantiatePropMesh(p.mesh, $"{prefix}_{i:D2}", parent, p.pos, p.yawDeg, p.scale, fallbackMat);
            }
        }

        private static GameObject InstantiatePropMesh(
            string sharedRelPath,
            string objName,
            Transform parent,
            Vector3 pos,
            float yawDeg,
            Vector3 scale,
            Material fallbackMat)
        {
            GameObject inst = InstantiateTrackMesh(sharedRelPath, objName, parent, fallbackMat, "TrackProp");
            if (inst == null)
            {
                inst = new GameObject($"{objName}_Placeholder");
                inst.tag = "TrackProp";
                inst.transform.SetParent(parent, false);
            }

            inst.transform.position = pos;
            inst.transform.rotation = Quaternion.Euler(0.0f, yawDeg, 0.0f);
            inst.transform.localScale = scale.sqrMagnitude > 1e-4f ? scale : Vector3.one;
            return inst;
        }

        private static string ResolveImportedAssetPath(string sharedPath)
        {
            if (string.IsNullOrWhiteSpace(sharedPath))
            {
                return null;
            }

            string normalized = sharedPath.Replace('\\', '/').TrimStart('/');
            if (normalized.StartsWith("SharedAssets/", StringComparison.OrdinalIgnoreCase))
            {
                normalized = normalized.Substring("SharedAssets/".Length);
            }

            string candidate = $"{ImportedAssetsDir}/{normalized}";
            if (File.Exists(Path.Combine(Directory.GetCurrentDirectory(), candidate)))
            {
                return candidate;
            }

            return null;
        }

        private static void EnsureValidHdrpMaterials(GameObject root, Material fallbackMat)
        {
            if (root == null || fallbackMat == null)
            {
                return;
            }

            var renderers = root.GetComponentsInChildren<Renderer>(true);
            for (int i = 0; i < renderers.Length; i++)
            {
                Material[] mats = renderers[i].sharedMaterials;
                bool changed = false;
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] == null || mats[m].shader == null || !mats[m].shader.name.Contains("HDRP"))
                    {
                        // Check if a curated HDRP material exists matching the slot name
                        Material mapped = mats[m] != null
                            ? AssetDatabase.LoadAssetAtPath<Material>($"{MaterialsDir}/{mats[m].name}.mat")
                            : null;
                        mats[m] = mapped != null ? mapped : fallbackMat;
                        changed = true;
                    }
                }

                if (changed)
                {
                    renderers[i].sharedMaterials = mats;
                }
            }
        }

        private static void ApplyTagRecursively(Transform root, string tag)
        {
            if (root == null || string.IsNullOrEmpty(tag)) return;
            root.gameObject.tag = tag;
            for (int i = 0; i < root.childCount; i++)
            {
                ApplyTagRecursively(root.GetChild(i), tag);
            }
        }

        private static Transform GetSectorParent(Dictionary<int, Transform> map, int sectorId, Transform fallback)
        {
            if (map != null && map.TryGetValue(sectorId, out Transform t)) return t;
            if (map != null && map.TryGetValue(0, out Transform t0)) return t0;
            return fallback;
        }

        private static TrackSample GetNearestSample(CircuitData data, float distM)
        {
            if (data == null || data.samples == null || data.samples.Count == 0)
            {
                return new TrackSample { pos = Vector3.zero, tangent = Vector3.forward, normal = Vector3.up, right = Vector3.right };
            }

            float target = distM % Mathf.Max(data.totalLengthM, 1.0f);
            if (target < 0f) target += data.totalLengthM;

            TrackSample best = data.samples[0];
            float bestDiff = Mathf.Abs(best.distM - target);
            for (int i = 1; i < data.samples.Count; i++)
            {
                float diff = Mathf.Abs(data.samples[i].distM - target);
                if (diff < bestDiff)
                {
                    bestDiff = diff;
                    best = data.samples[i];
                }
            }

            return best;
        }

        private static T GetOrAddVolumeComponent<T>(VolumeProfile profile) where T : VolumeComponent
        {
            if (!profile.TryGet(out T comp))
            {
                comp = profile.Add<T>(true);
            }

            return comp;
        }

        private static void SetBoolProp(SerializedProperty parent, string relName, bool value)
        {
            SerializedProperty prop = parent.FindPropertyRelative(relName);
            if (prop != null && prop.propertyType == SerializedPropertyType.Boolean)
            {
                prop.boolValue = value;
            }
        }

        private static void SetIntProp(SerializedProperty parent, string relName, int value)
        {
            SerializedProperty prop = parent.FindPropertyRelative(relName);
            if (prop != null && (prop.propertyType == SerializedPropertyType.Integer || prop.propertyType == SerializedPropertyType.Enum))
            {
                prop.intValue = value;
            }
        }

        private static ScriptingImplementation ResolveRequestedScriptingBackend()
        {
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i].Equals("--scripting-backend", StringComparison.OrdinalIgnoreCase))
                {
                    string v = args[i + 1];
                    if (v.Equals("il2cpp", StringComparison.OrdinalIgnoreCase))
                    {
                        return ScriptingImplementation.IL2CPP;
                    }

                    if (v.Equals("mono", StringComparison.OrdinalIgnoreCase))
                    {
                        return ScriptingImplementation.Mono2x;
                    }
                }
            }

            // Default to Mono2x so Windows Release builds succeed cleanly even before VS2022 C++ is installed
            return ScriptingImplementation.Mono2x;
        }

        private static long ComputeDirectorySizeBytes(string dirPath)
        {
            if (!Directory.Exists(dirPath)) return 0L;
            long total = 0L;
            foreach (string file in Directory.GetFiles(dirPath, "*.*", SearchOption.AllDirectories))
            {
                try
                {
                    total += new FileInfo(file).Length;
                }
                catch
                {
                    // Ignore transient locked files
                }
            }

            return total;
        }
    }
}
