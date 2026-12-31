using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.SceneManagement;
using Debug = UnityEngine.Debug;

namespace FormulaBenchmark.URP.Editor
{
    /// <summary>
    /// Headless Unity 6 URP automation bootstrapper invoked via -batchmode -executeMethod:
    /// - FormulaBenchmark.URP.Editor.ProjectBootstrap.SetupProject
    /// - FormulaBenchmark.URP.Editor.ProjectBootstrap.BuildWindowsRelease
    /// Syncs SharedAssets and Configs, creates all 4 URP Forward+ / GPU Resident Drawer pipeline
    /// tiers, generates all locked PBR & custom shader materials, builds the 3-LOD Formula Car
    /// prefab, constructs Assets/Scenes/FormulaCircuit_URP.unity with 6 sectors & Reflection Probes,
    /// computes Occlusion Culling, and builds StandaloneWindows64 Release with real build metrics logging.
    /// </summary>
    public static class ProjectBootstrap
    {
        private const string UrpPackagePath = "Packages/com.unity.render-pipelines.universal";
        private const string SharedImportRoot = "Assets/SharedAssets_Imported";
        private const string SettingsRoot = "Assets/Settings/URP";
        private const string VolumeRoot = "Assets/Settings/Volumes";
        private const string MaterialsRoot = "Assets/Materials";
        private const string PrefabsRoot = "Assets/Prefabs";
        private const string ScenesRoot = "Assets/Scenes";
        private const string MainScenePath = "Assets/Scenes/FormulaCircuit_URP.unity";
        private const string CarPrefabPath = "Assets/Prefabs/FormulaCar_URP.prefab";

        private struct UrpTierAssets
        {
            public UniversalRenderPipelineAsset pipelineAsset;
            public UniversalRendererData rendererData;
        }

        [MenuItem("FormulaBenchmark/URP/1. Setup Project & Build Scene")]
        public static void SetupProject()
        {
            var sw = Stopwatch.StartNew();
            Debug.Log("[ProjectBootstrap] Starting Unity 6 URP SetupProject...");

            try
            {
                EnsureProjectDirectories();
                ConfigurePlayerAndGraphicsSettings();
                SyncConfigsAndSharedAssets();

                AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

                QualityTiersConfigData qualityCfg = QualityTiersConfigData.LoadDefaultOrFile();
                var tierMap = CreateAndWireUrpPipelineAssets(qualityCfg);
                var materials = CreateAllContractMaterials();
                FormulaCarController carPrefab = BuildFormulaCarPrefab(materials);
                BuildFormulaCircuitScene(tierMap, materials, carPrefab);

                AssetDatabase.SaveAssets();
                AssetDatabase.Refresh();

                sw.Stop();
                Debug.Log($"[ProjectBootstrap] SetupProject completed successfully in {sw.Elapsed.TotalSeconds:F2}s.");
            }
            catch (Exception ex)
            {
                Debug.LogError($"[ProjectBootstrap] SetupProject FAILED: {ex}");
                if (Application.isBatchMode)
                {
                    EditorApplication.Exit(1);
                }
                throw;
            }
        }

        [MenuItem("FormulaBenchmark/URP/2. Build Windows x64 Release")]
        public static void BuildWindowsRelease()
        {
            var totalSw = Stopwatch.StartNew();
            Debug.Log("[ProjectBootstrap] Starting Unity 6 URP BuildWindowsRelease...");

            try
            {
                bool forceSetup = HasCommandLineArg("-forceSetup");
                if (forceSetup || !File.Exists(MainScenePath) || !File.Exists(CarPrefabPath) || !File.Exists($"{SettingsRoot}/URP_Balanced.asset"))
                {
                    SetupProject();
                }
                else
                {
                    SanitizeAssetsForReleaseBuild();
                }

                string repoRoot = Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));
                string buildDir = Path.Combine(repoRoot, "Builds", "Unity-URP");
                string exePath = Path.Combine(buildDir, "FormulaBenchmark_URP.exe");
                Directory.CreateDirectory(buildDir);

                if (HasCommandLineArg("-il2cpp"))
                {
                    PlayerSettings.SetScriptingBackend(NamedBuildTarget.Standalone, ScriptingImplementation.IL2CPP);
                }

                // Strictly Standalone Release (NOT Development Build) per Configs/benchmark_matrix.json
                var buildOptions = new BuildPlayerOptions
                {
                    scenes = new[] { MainScenePath },
                    locationPathName = exePath,
                    target = BuildTarget.StandaloneWindows64,
                    targetGroup = BuildTargetGroup.Standalone,
                    options = BuildOptions.DetailedBuildReport
                };

                var buildSw = Stopwatch.StartNew();
                BuildReport report = BuildPipeline.BuildPlayer(buildOptions);
                buildSw.Stop();
                totalSw.Stop();

                bool succeeded = report.summary.result == BuildResult.Succeeded;
                double shaderCompileSeconds = ExtractShaderCompileSeconds(report);
                double buildSizeMb = ComputeDirectorySizeBytes(buildDir) / (1024.0 * 1024.0);
                string unityProjectRoot = Path.GetFullPath(Path.Combine(Application.dataPath, ".."));
                double projectDiskMb = ComputeDirectorySizeBytes(unityProjectRoot) / (1024.0 * 1024.0);
                double libraryDiskMb = ComputeDirectorySizeBytes(Path.Combine(unityProjectRoot, "Library")) / (1024.0 * 1024.0);

                WriteBuildMetricsLog(repoRoot, report, succeeded, buildSw.Elapsed.TotalSeconds, totalSw.Elapsed.TotalSeconds,
                    shaderCompileSeconds, buildSizeMb, projectDiskMb, libraryDiskMb, exePath);

                if (!succeeded)
                {
                    Debug.LogError($"[ProjectBootstrap] BuildWindowsRelease FAILED with result={report.summary.result}, errors={report.summary.totalErrors}");
                    if (Application.isBatchMode)
                    {
                        EditorApplication.Exit(1);
                    }
                    return;
                }

                Debug.Log($"[ProjectBootstrap] BuildWindowsRelease SUCCEEDED: {exePath} ({buildSizeMb:F1} MB, build={buildSw.Elapsed.TotalSeconds:F1}s, shader={shaderCompileSeconds:F1}s)");
                if (Application.isBatchMode)
                {
                    EditorApplication.Exit(0);
                }
            }
            catch (Exception ex)
            {
                Debug.LogError($"[ProjectBootstrap] BuildWindowsRelease EXCEPTION: {ex}");
                if (Application.isBatchMode)
                {
                    EditorApplication.Exit(1);
                }
                throw;
            }
        }

        // ---------------------------------------------------------------------
        // 1. Project Settings & Graphics Configuration
        // ---------------------------------------------------------------------
        private static void EnsureProjectDirectories()
        {
            string[] folders =
            {
                SharedImportRoot,
                "Assets/StreamingAssets",
                "Assets/StreamingAssets/Configs",
                "Assets/StreamingAssets/Tracks",
                "Assets/Settings",
                SettingsRoot,
                VolumeRoot,
                MaterialsRoot,
                PrefabsRoot,
                ScenesRoot
            };
            foreach (string folder in folders)
            {
                Directory.CreateDirectory(folder);
            }
        }

        private static void ConfigurePlayerAndGraphicsSettings()
        {
            PlayerSettings.companyName = "FormulaBenchmark";
            PlayerSettings.productName = "FormulaBenchmark_URP";
            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.runInBackground = true;
            PlayerSettings.defaultScreenWidth = 1920;
            PlayerSettings.defaultScreenHeight = 1200;
            PlayerSettings.fullScreenMode = FullScreenMode.FullScreenWindow;
            PlayerSettings.enableFrameTimingStats = true; // Critical for Release GPU timing telemetry!
            PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.StandaloneWindows64, false);
            PlayerSettings.SetGraphicsAPIs(BuildTarget.StandaloneWindows64, new[]
            {
                GraphicsDeviceType.Direct3D12,
                GraphicsDeviceType.Direct3D11
            });

            // Disable Static Batching so Unity 6 GPU Resident Drawer handles static + dynamic instancing cleanly
            UnityEngine.Object[] playerAssets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/ProjectSettings.asset");
            if (playerAssets != null && playerAssets.Length > 0)
            {
                var so = new SerializedObject(playerAssets[0]);
                SerializedProperty staticBatch = so.FindProperty("m_StaticBatching");
                if (staticBatch != null) staticBatch.intValue = 0;
                SerializedProperty dynBatch = so.FindProperty("m_DynamicBatching");
                if (dynBatch != null) dynBatch.intValue = 0;
                so.ApplyModifiedPropertiesWithoutUndo();
            }

            // Configure GraphicsSettings: BatchRendererGroup Variants = Keep All + AlwaysIncluded custom shaders
            UnityEngine.Object[] gfxAssets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/GraphicsSettings.asset");
            if (gfxAssets != null && gfxAssets.Length > 0)
            {
                var gfxSo = new SerializedObject(gfxAssets[0]);
                SerializedProperty brgProp = gfxSo.FindProperty("m_BrgStripping");
                if (brgProp != null)
                {
                    int keepAllIdx = FindEnumIndexContaining(brgProp, "Keep All", 2);
                    brgProp.enumValueIndex = keepAllIdx;
                }

                SerializedProperty instProp = gfxSo.FindProperty("m_InstancingStripping");
                if (instProp != null)
                {
                    int keepAllIdx = FindEnumIndexContaining(instProp, "Keep All", 2);
                    instProp.enumValueIndex = keepAllIdx;
                }

                // Never put "Universal Render Pipeline/Lit" in AlwaysIncludedShaders:
                // Unity 6 rejects builds with >7M unstripped URP/Lit variants. Scene materials already pull stripped URP/Lit variants.
                RemoveAlwaysIncludedShader(gfxSo, "Universal Render Pipeline/Lit");
                EnsureAlwaysIncludedShaders(gfxSo, new[]
                {
                    "FormulaBenchmark/AsphaltURP",
                    "FormulaBenchmark/CarPaintURP",
                    "FormulaBenchmark/CarbonURP",
                    "Skybox/Panoramic",
                    "Hidden/CubeCopy",
                    "Hidden/CubeBlur",
                    "Hidden/CubeBlend"
                });

                gfxSo.ApplyModifiedPropertiesWithoutUndo();
            }
        }

        private static void SanitizeAssetsForReleaseBuild()
        {
            // Ensure URP/Lit is not in AlwaysIncludedShaders, include built-in CubeCopy/Blur/Blend for Reflection Probes,
            // and strip unused URP asset variant flags.
            UnityEngine.Object[] gfxAssets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/GraphicsSettings.asset");
            if (gfxAssets != null && gfxAssets.Length > 0)
            {
                var gfxSo = new SerializedObject(gfxAssets[0]);
                RemoveAlwaysIncludedShader(gfxSo, "Universal Render Pipeline/Lit");
                EnsureAlwaysIncludedShaders(gfxSo, new[]
                {
                    "Hidden/CubeCopy",
                    "Hidden/CubeBlur",
                    "Hidden/CubeBlend"
                });
                gfxSo.ApplyModifiedPropertiesWithoutUndo();
            }

            // Ensure Both Input Handlers (Legacy + Input System) so interactive double-click hotkeys work in Unity 6
            UnityEngine.Object[] psAssets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/ProjectSettings.asset");
            if (psAssets != null && psAssets.Length > 0)
            {
                var psSo = new SerializedObject(psAssets[0]);
                SerializedProperty inputProp = psSo.FindProperty("activeInputHandler");
                if (inputProp != null && inputProp.propertyType == SerializedPropertyType.Integer)
                {
                    inputProp.intValue = 2; // Both
                }
                psSo.ApplyModifiedPropertiesWithoutUndo();
            }

            string[] urpAssets =
            {
                $"{SettingsRoot}/URP_Performance.asset",
                $"{SettingsRoot}/URP_Balanced.asset",
                $"{SettingsRoot}/URP_Quality.asset",
                $"{SettingsRoot}/URP_Ultra.asset"
            };
            foreach (string assetPath in urpAssets)
            {
                UniversalRenderPipelineAsset urpAsset = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(assetPath);
                if (urpAsset == null) continue;
                var so = new SerializedObject(urpAsset);
                SetBoolProp(so, "m_SupportsLightCookies", false);
                SetBoolProp(so, "m_SupportsTerrainHoles", false);
                SetBoolProp(so, "m_MixedLightingSupported", false);
                SetBoolProp(so, "m_EnableLODCrossFade", false);
                so.ApplyModifiedPropertiesWithoutUndo();
                EditorUtility.SetDirty(urpAsset);
            }

            // Ensure CatchFence & TreeFoliage use double-sided AlphaClip cutout, GlassVisor uses transparency,
            // and 50/100/150m brake boards bind their crisp generated textures.
            ConfigureAlphaClipMaterial($"{MaterialsRoot}/MAT_CatchFence.mat", 0.45f);
            ConfigureAlphaClipMaterial($"{MaterialsRoot}/MAT_Tree_Foliage.mat", 0.45f);
            ConfigureTransparentGlassMaterial($"{MaterialsRoot}/MAT_Glass_Visor.mat");
            BindBrakeBoardTexture($"{MaterialsRoot}/MAT_BrakeBoard_50.mat", "brake_board_50");
            BindBrakeBoardTexture($"{MaterialsRoot}/MAT_BrakeBoard_100.mat", "brake_board_100");
            BindBrakeBoardTexture($"{MaterialsRoot}/MAT_BrakeBoard_150.mat", "brake_board_150");

            // Fix steering wheel mount (asset_manifest.json: [0, 0.50, 0.54], -14 deg) and left-wheel 180-deg outward mirroring
            SanitizeCarPrefab();

            // Create / update dedicated URP_Optimized pipeline & renderer assets and wire them into FormulaCircuit_URP.unity
            EnsureOptimizedUrpAssetsAndWireScene();

            AssetDatabase.SaveAssets();
        }

        private static void EnsureOptimizedUrpAssetsAndWireScene()
        {
            string optRendererPath = $"{SettingsRoot}/URP_Renderer_Optimized.asset";
            string optPipelinePath = $"{SettingsRoot}/URP_Optimized.asset";

            if (File.Exists(optPipelinePath)) AssetDatabase.DeleteAsset(optPipelinePath);
            if (File.Exists(optRendererPath)) AssetDatabase.DeleteAsset(optRendererPath);

            var optCfg = new UrpQualityTierData
            {
                tier_id = "optimized",
                render_path = "ForwardPlus",
                render_scale = 1.0f,
                anti_aliasing = "TAA_Balanced",
                shadow_resolution = 2048,
                shadow_cascades = 4,
                shadow_distance_m = 160.0f,
                ssao = true,
                ssr = false,
                clear_coat = true,
                gpu_resident_drawer = true,
                lod_bias = 1.0f,
                mirror_resolution = 384,
                mirror_refresh_hz = 30
            };

            var optRenderer = ScriptableObject.CreateInstance<UniversalRendererData>();
            optRenderer.name = "URP_Renderer_Optimized";
            ResourceReloader.ReloadAllNullIn(optRenderer, UrpPackagePath);
            EnsurePostProcessDataBound(optRenderer);
            AssetDatabase.CreateAsset(optRenderer, optRendererPath);
            ConfigureUniversalRendererData(optRenderer, optCfg);

            // Configure SSAO feature on URP_Renderer_Optimized for half-res Downsample & medium blur
            if (optRenderer.rendererFeatures != null)
            {
                for (int i = 0; i < optRenderer.rendererFeatures.Count; i++)
                {
                    ScriptableRendererFeature feat = optRenderer.rendererFeatures[i];
                    if (feat == null || feat.GetType().Name.IndexOf("AmbientOcclusion", StringComparison.OrdinalIgnoreCase) < 0)
                        continue;
                    var featSo = new SerializedObject(feat);
                    SerializedProperty settingsProp = featSo.FindProperty("m_Settings");
                    if (settingsProp != null)
                    {
                        SerializedProperty ds = settingsProp.FindPropertyRelative("Downsample");
                        if (ds != null && ds.propertyType == SerializedPropertyType.Boolean) ds.boolValue = true;
                        SerializedProperty bq = settingsProp.FindPropertyRelative("BlurQuality");
                        if (bq != null && bq.propertyType == SerializedPropertyType.Enum) bq.enumValueIndex = 1; // Medium
                    }
                    featSo.ApplyModifiedPropertiesWithoutUndo();
                    EditorUtility.SetDirty(feat);
                }
            }
            EditorUtility.SetDirty(optRenderer);

            UniversalRenderPipelineAsset optUrp = UniversalRenderPipelineAsset.Create(optRenderer);
            optUrp.name = "URP_Optimized";
            ResourceReloader.ReloadAllNullIn(optUrp, UrpPackagePath);
            ConfigureUrpPipelineAsset(optUrp, optCfg);

            // Targeted racing optimizations while preserving full visual parity:
            // - Disable unused _CameraOpaqueTexture full-screen copy pass
            // - Enable Unity 6 GPU Resident Drawer occlusion culling
            // - Keep SRP Batcher ON, 2048px 4-cascade 160m Soft Shadows (Medium), Reflection Probes ON, RenderScale=1.0
            var so = new SerializedObject(optUrp);
            SetBoolProp(so, "m_RequireOpaqueTexture", false);
            SetBoolProp(so, "m_GPUResidentDrawerEnableOcclusionCullingInCameras", true);
            SetBoolProp(so, "m_SupportsLightCookies", false);
            SetBoolProp(so, "m_SupportsTerrainHoles", false);
            SetBoolProp(so, "m_MixedLightingSupported", false);
            SetBoolProp(so, "m_EnableLODCrossFade", false);
            SetSerializedInt(so, "m_SoftShadowQuality", 1); // Medium PCF
            so.ApplyModifiedPropertiesWithoutUndo();

            AssetDatabase.CreateAsset(optUrp, optPipelinePath);
            EditorUtility.SetDirty(optUrp);
            AssetDatabase.SaveAssets();

            // Wire into existing FormulaCircuit_URP.unity without recreating the scene
            if (File.Exists(MainScenePath))
            {
                Scene scene = EditorSceneManager.OpenScene(MainScenePath, OpenSceneMode.Single);
                UrpQualityAndAblationController qualCtrl = UnityEngine.Object.FindFirstObjectByType<UrpQualityAndAblationController>();
                if (qualCtrl != null)
                {
                    qualCtrl.urpOptimizedAsset = optUrp;
                    qualCtrl.rendererOptimized = optRenderer;
                    EditorUtility.SetDirty(qualCtrl);
                    EditorSceneManager.MarkSceneDirty(scene);
                    EditorSceneManager.SaveScene(scene, MainScenePath);
                    Debug.Log("[ProjectBootstrap] Wired URP_Optimized & URP_Renderer_Optimized into FormulaCircuit_URP.unity.");
                }
            }
        }

        private static void BindBrakeBoardTexture(string matPath, string key)
        {
            Material mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
            if (mat == null) return;
            Texture2D tex = FindImportedTexture(key, "albedo");
            if (tex == null) tex = FindImportedTexture(key);
            if (tex != null && mat.HasProperty("_BaseMap"))
            {
                mat.SetTexture("_BaseMap", tex);
                mat.SetColor("_BaseColor", Color.white);
                EditorUtility.SetDirty(mat);
            }
        }

        private static void SanitizeCarPrefab()
        {
            if (!File.Exists(CarPrefabPath)) return;
            GameObject prefabRoot = PrefabUtility.LoadPrefabContents(CarPrefabPath);
            if (prefabRoot == null) return;
            try
            {
                FormulaCarController ctrl = prefabRoot.GetComponent<FormulaCarController>();
                if (ctrl != null)
                {
                    if (ctrl.steeringWheelTransform != null)
                    {
                        ctrl.steeringWheelTransform.localPosition = new Vector3(0.0f, 0.50f, 0.54f);
                        ctrl.steeringWheelTransform.localRotation = Quaternion.Euler(-14.0f, 0.0f, 0.0f);
                    }
                    MirrorLeftWheelChildren(ctrl.frontLeftWheelMesh);
                    MirrorLeftWheelChildren(ctrl.rearLeftWheelMesh);
                }

                LODGroup lg = prefabRoot.GetComponent<LODGroup>();
                if (lg != null)
                {
                    lg.fadeMode = LODFadeMode.None;
                    lg.animateCrossFading = false;
                }

                PrefabUtility.SaveAsPrefabAsset(prefabRoot, CarPrefabPath);
            }
            finally
            {
                PrefabUtility.UnloadPrefabContents(prefabRoot);
            }
        }

        private static void MirrorLeftWheelChildren(Transform spinRoot)
        {
            if (spinRoot == null) return;
            for (int i = 0; i < spinRoot.childCount; i++)
            {
                Transform child = spinRoot.GetChild(i);
                child.localRotation = Quaternion.Euler(0.0f, 180.0f, 0.0f);
            }
        }

        private static void SetBoolProp(SerializedObject so, string propName, bool val)
        {
            SerializedProperty p = so.FindProperty(propName);
            if (p != null && p.propertyType == SerializedPropertyType.Boolean)
            {
                p.boolValue = val;
            }
        }

        private static void ConfigureAlphaClipMaterial(string matPath, float cutoff)
        {
            Material mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
            if (mat == null) return;
            if (mat.HasProperty("_AlphaClip")) mat.SetFloat("_AlphaClip", 1f);
            if (mat.HasProperty("_Cutoff")) mat.SetFloat("_Cutoff", cutoff);
            if (mat.HasProperty("_Cull")) mat.SetFloat("_Cull", 0f);
            mat.EnableKeyword("_ALPHATEST_ON");
            mat.SetOverrideTag("RenderType", "TransparentCutout");
            mat.renderQueue = (int)RenderQueue.AlphaTest;
            EditorUtility.SetDirty(mat);
        }

        private static void ConfigureTransparentGlassMaterial(string matPath)
        {
            Material mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
            if (mat == null) return;
            if (mat.HasProperty("_Surface")) mat.SetFloat("_Surface", 1f);
            if (mat.HasProperty("_Blend")) mat.SetFloat("_Blend", 0f);
            if (mat.HasProperty("_SrcBlend")) mat.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha);
            if (mat.HasProperty("_DstBlend")) mat.SetFloat("_DstBlend", (float)BlendMode.OneMinusSrcAlpha);
            if (mat.HasProperty("_ZWrite")) mat.SetFloat("_ZWrite", 0f);
            if (mat.HasProperty("_BaseColor"))
            {
                Color c = mat.GetColor("_BaseColor");
                c.a = Mathf.Clamp(c.a, 0.25f, 0.55f);
                mat.SetColor("_BaseColor", c);
            }
            mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            mat.SetOverrideTag("RenderType", "Transparent");
            mat.renderQueue = (int)RenderQueue.Transparent;
            EditorUtility.SetDirty(mat);
        }

        private static void RemoveAlwaysIncludedShader(SerializedObject gfxSo, string shaderName)
        {
            SerializedProperty prop = gfxSo.FindProperty("m_AlwaysIncludedShaders");
            if (prop == null || !prop.isArray) return;
            for (int i = prop.arraySize - 1; i >= 0; i--)
            {
                Shader s = prop.GetArrayElementAtIndex(i).objectReferenceValue as Shader;
                if (s != null && string.Equals(s.name, shaderName, StringComparison.Ordinal))
                {
                    prop.DeleteArrayElementAtIndex(i);
                }
            }
        }

        private static void EnsureAlwaysIncludedShaders(SerializedObject gfxSo, string[] shaderNames)
        {
            SerializedProperty prop = gfxSo.FindProperty("m_AlwaysIncludedShaders");
            if (prop == null || !prop.isArray) return;

            var existing = new HashSet<string>();
            for (int i = 0; i < prop.arraySize; i++)
            {
                Shader s = prop.GetArrayElementAtIndex(i).objectReferenceValue as Shader;
                if (s != null) existing.Add(s.name);
            }

            foreach (string shaderName in shaderNames)
            {
                if (existing.Contains(shaderName)) continue;
                Shader shader = Shader.Find(shaderName);
                if (shader == null) continue;
                int idx = prop.arraySize;
                prop.InsertArrayElementAtIndex(idx);
                prop.GetArrayElementAtIndex(idx).objectReferenceValue = shader;
            }
        }

        private static int FindEnumIndexContaining(SerializedProperty prop, string needle, int fallback)
        {
            string[] names = prop.enumDisplayNames;
            if (names != null)
            {
                for (int i = 0; i < names.Length; i++)
                {
                    if (names[i].IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        return i;
                    }
                }
            }
            return fallback;
        }

        // ---------------------------------------------------------------------
        // 2. Sync Configs & SharedAssets into Unity project
        // ---------------------------------------------------------------------
        private static void SyncConfigsAndSharedAssets()
        {
            string repoRoot = Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));

            // Copy Configs/*.json -> Assets/StreamingAssets/Configs/
            string srcConfigs = Path.Combine(repoRoot, "Configs");
            string dstConfigs = Path.Combine(Application.dataPath, "StreamingAssets", "Configs");
            CopyDirectoryFiltered(srcConfigs, dstConfigs, new[] { ".json" }, false);

            // Copy SharedAssets/Tracks/circuit_data.json -> Assets/StreamingAssets/Tracks/
            string srcCircuit = Path.Combine(repoRoot, "SharedAssets", "Tracks", "circuit_data.json");
            string dstCircuit = Path.Combine(Application.dataPath, "StreamingAssets", "Tracks", "circuit_data.json");
            if (File.Exists(srcCircuit))
            {
                Directory.CreateDirectory(Path.GetDirectoryName(dstCircuit));
                CopyIfNewer(srcCircuit, dstCircuit);
            }

            // Copy SharedAssets meshes, companion vertex-color sidecars, & textures -> Assets/SharedAssets_Imported/
            string srcShared = Path.Combine(repoRoot, "SharedAssets");
            string dstShared = Path.Combine(Application.dataPath, "SharedAssets_Imported");
            string[] importExts = { ".obj", ".mtl", ".png", ".jpg", ".jpeg", ".tga", ".hdr", ".exr", ".json" };
            string[] subDirs = { "Cars", "Tracks", "Environment", "Textures" };

            foreach (string sub in subDirs)
            {
                string s = Path.Combine(srcShared, sub);
                string d = Path.Combine(dstShared, sub);
                if (Directory.Exists(s))
                {
                    CopyDirectoryFiltered(s, d, importExts, true);
                }
            }
        }

        private static void CopyDirectoryFiltered(string srcDir, string dstDir, string[] extensions, bool recursive)
        {
            if (!Directory.Exists(srcDir)) return;
            Directory.CreateDirectory(dstDir);

            var extSet = new HashSet<string>(extensions, StringComparer.OrdinalIgnoreCase);
            SearchOption opt = recursive ? SearchOption.AllDirectories : SearchOption.TopDirectoryOnly;

            foreach (string file in Directory.GetFiles(srcDir, "*.*", opt))
            {
                string ext = Path.GetExtension(file);
                if (!extSet.Contains(ext)) continue;

                string rel = file.Substring(srcDir.Length).TrimStart(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
                string target = Path.Combine(dstDir, rel);
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                CopyIfNewer(file, target);
            }
        }

        private static void CopyIfNewer(string src, string dst)
        {
            if (!File.Exists(dst) || File.GetLastWriteTimeUtc(src) > File.GetLastWriteTimeUtc(dst) || new FileInfo(src).Length != new FileInfo(dst).Length)
            {
                File.Copy(src, dst, true);
            }
        }

        // ---------------------------------------------------------------------
        // 3. Programmatic Unity 6 URP Pipeline & Renderer Data Asset Creation
        // ---------------------------------------------------------------------
        private static Dictionary<string, UrpTierAssets> CreateAndWireUrpPipelineAssets(QualityTiersConfigData qualityCfg)
        {
            var result = new Dictionary<string, UrpTierAssets>(StringComparer.OrdinalIgnoreCase);
            string[] tierOrder = { "performance", "balanced", "quality", "ultra" };
            string[] displayNames = { "Performance", "Balanced", "Quality", "Ultra" };

            for (int i = 0; i < tierOrder.Length; i++)
            {
                string tierId = tierOrder[i];
                string capName = displayNames[i];
                UrpQualityTierData cfg = qualityCfg.tiers.ContainsKey(tierId)
                    ? qualityCfg.tiers[tierId]
                    : QualityTiersConfigData.CreateContractDefaults().tiers[tierId];

                string rendererPath = $"{SettingsRoot}/URP_Renderer_{capName}.asset";
                string pipelinePath = $"{SettingsRoot}/URP_{capName}.asset";

                // Always recreate cleanly so settings match locked quality_tiers.json 100%
                if (File.Exists(pipelinePath)) AssetDatabase.DeleteAsset(pipelinePath);
                if (File.Exists(rendererPath)) AssetDatabase.DeleteAsset(rendererPath);

                var rendererData = ScriptableObject.CreateInstance<UniversalRendererData>();
                rendererData.name = $"URP_Renderer_{capName}";
                ResourceReloader.ReloadAllNullIn(rendererData, UrpPackagePath);
                EnsurePostProcessDataBound(rendererData);

                AssetDatabase.CreateAsset(rendererData, rendererPath);
                ConfigureUniversalRendererData(rendererData, cfg);
                EditorUtility.SetDirty(rendererData);

                UniversalRenderPipelineAsset urpAsset = UniversalRenderPipelineAsset.Create(rendererData);
                urpAsset.name = $"URP_{capName}";
                ResourceReloader.ReloadAllNullIn(urpAsset, UrpPackagePath);
                ConfigureUrpPipelineAsset(urpAsset, cfg);

                AssetDatabase.CreateAsset(urpAsset, pipelinePath);
                EditorUtility.SetDirty(urpAsset);

                result[tierId] = new UrpTierAssets { pipelineAsset = urpAsset, rendererData = rendererData };
            }

            AssetDatabase.SaveAssets();

            // Wire URP assets into ProjectSettings/QualitySettings.asset (levels 0..3) & GraphicsSettings
            GraphicsSettings.defaultRenderPipeline = result["balanced"].pipelineAsset;
            WireQualitySettingsPipelines(new[]
            {
                result["performance"].pipelineAsset,
                result["balanced"].pipelineAsset,
                result["quality"].pipelineAsset,
                result["ultra"].pipelineAsset
            });

            return result;
        }

        private static void EnsurePostProcessDataBound(UniversalRendererData rendererData)
        {
            if (rendererData.postProcessData != null) return;
            PostProcessData ppd = AssetDatabase.LoadAssetAtPath<PostProcessData>($"{UrpPackagePath}/Runtime/Data/PostProcessData.asset");
            if (ppd == null)
            {
                string[] guids = AssetDatabase.FindAssets("t:PostProcessData");
                if (guids != null && guids.Length > 0)
                {
                    ppd = AssetDatabase.LoadAssetAtPath<PostProcessData>(AssetDatabase.GUIDToAssetPath(guids[0]));
                }
            }
            if (ppd != null)
            {
                rendererData.postProcessData = ppd;
            }
        }

        private static void ConfigureUniversalRendererData(UniversalRendererData rendererData, UrpQualityTierData cfg)
        {
            var so = new SerializedObject(rendererData);

            // Set Rendering Path = Forward+ (required for GPU Resident Drawer + Night Race floodlights)
            SerializedProperty modeProp = so.FindProperty("m_RenderingMode");
            if (modeProp != null)
            {
                int fpIdx = FindEnumIndexContaining(modeProp, "Forward+", -1);
                if (fpIdx < 0) fpIdx = FindEnumIndexContaining(modeProp, "ForwardPlus", 2);
                modeProp.enumValueIndex = fpIdx;
            }

            // Set Depth Priming = Auto (recommended with Forward+ & GPU Resident Drawer)
            SerializedProperty depthPrimeProp = so.FindProperty("m_DepthPrimingMode");
            if (depthPrimeProp != null)
            {
                int autoIdx = FindEnumIndexContaining(depthPrimeProp, "Auto", 1);
                depthPrimeProp.enumValueIndex = autoIdx;
            }

            SerializedProperty copyDepthMode = so.FindProperty("m_CopyDepthMode");
            if (copyDepthMode != null)
            {
                copyDepthMode.enumValueIndex = 1; // After Opaques
            }

            so.ApplyModifiedPropertiesWithoutUndo();

            // Add SSAO Renderer Feature via reflection so both public & internal URP 17 minor builds compile cleanly
            Type ssaoType = FindTypeInAssemblies("ScreenSpaceAmbientOcclusion");
            if (ssaoType != null && typeof(ScriptableRendererFeature).IsAssignableFrom(ssaoType))
            {
                AddRendererFeatureByType(rendererData, ssaoType, "SSAO_FormulaURP", cfg.ssao);
            }

            // Add Unity 6.1+ native ScreenSpaceReflection Renderer Feature via reflection if available in this Unity 6 build
            Type ssrType = FindTypeInAssemblies("ScreenSpaceReflection") ?? FindTypeInAssemblies("ScreenSpaceReflections");
            if (ssrType != null && typeof(ScriptableRendererFeature).IsAssignableFrom(ssrType))
            {
                AddRendererFeatureByType(rendererData, ssrType, "SSR_FormulaURP", cfg.ssr);
            }
            else
            {
                Debug.Log("[ProjectBootstrap] Native URP ScreenSpaceReflection RendererFeature type not found in this Unity 6 minor version (URP 17.0 uses Reflection Probes + Clear Coat; Unity 6.1+/URP 17.1+ enables native SSR automatically).");
            }
        }

        private static void AddRendererFeatureByType(UniversalRendererData rendererData, Type featureType, string featureName, bool active)
        {
            if (featureType == null || !typeof(ScriptableRendererFeature).IsAssignableFrom(featureType))
            {
                return;
            }

            var feature = ScriptableObject.CreateInstance(featureType) as ScriptableRendererFeature;
            if (feature == null) return;

            feature.name = featureName;
            feature.SetActive(active);
            AssetDatabase.AddObjectToAsset(feature, rendererData);
            AssetDatabase.SaveAssets();

            var so = new SerializedObject(rendererData);
            SerializedProperty featuresProp = so.FindProperty("m_RendererFeatures");
            SerializedProperty mapProp = so.FindProperty("m_RendererFeatureMap");

            if (featuresProp != null && featuresProp.isArray)
            {
                int idx = featuresProp.arraySize;
                featuresProp.InsertArrayElementAtIndex(idx);
                featuresProp.GetArrayElementAtIndex(idx).objectReferenceValue = feature;

                if (mapProp != null && mapProp.isArray)
                {
                    AssetDatabase.TryGetGUIDAndLocalFileIdentifier(feature, out _, out long localId);
                    mapProp.InsertArrayElementAtIndex(idx);
                    mapProp.GetArrayElementAtIndex(idx).longValue = localId;
                }
            }

            so.ApplyModifiedPropertiesWithoutUndo();
            rendererData.SetDirty();
            EditorUtility.SetDirty(feature);
        }

        private static void ConfigureUrpPipelineAsset(UniversalRenderPipelineAsset urpAsset, UrpQualityTierData cfg)
        {
            urpAsset.renderScale = cfg.render_scale;
            urpAsset.shadowDistance = cfg.shadow_distance_m;
            urpAsset.shadowCascadeCount = Mathf.Clamp(cfg.shadow_cascades, 1, 4);
            urpAsset.gpuResidentDrawerMode = cfg.gpu_resident_drawer
                ? GPUResidentDrawerMode.InstancedDrawing
                : GPUResidentDrawerMode.Disabled;

            if (cfg.anti_aliasing != null && cfg.anti_aliasing.StartsWith("STP", StringComparison.OrdinalIgnoreCase) &&
                Enum.TryParse("STP", true, out UpscalingFilterSelection stpEnum))
            {
                urpAsset.upscalingFilter = stpEnum;
            }
            else
            {
                urpAsset.upscalingFilter = UpscalingFilterSelection.Auto;
            }

            var so = new SerializedObject(urpAsset);
            SetSerializedBool(so, "m_SupportsHDR", true);
            SetSerializedBool(so, "m_RequireDepthTexture", true);
            SetSerializedBool(so, "m_RequireOpaqueTexture", true);
            SetSerializedBool(so, "m_UseSRPBatcher", true);
            SetSerializedBool(so, "m_SupportsDynamicBatching", false);
            SetSerializedBool(so, "m_MainLightShadowsSupported", true);
            SetSerializedBool(so, "m_AdditionalLightShadowsSupported", true);
            SetSerializedBool(so, "m_SoftShadowsSupported", true);
            SetSerializedBool(so, "m_EnableLODCrossFade", true);
            SetSerializedBool(so, "m_ReflectionProbeBlending", true);
            SetSerializedBool(so, "m_ReflectionProbeBoxProjection", true);
            SetSerializedInt(so, "m_MSAA", 1); // MSAA off because post-AA (SMAA/TAA/STP) is active
            SetSerializedInt(so, "m_MainLightShadowmapResolution", cfg.shadow_resolution);
            SetSerializedInt(so, "m_AdditionalLightsShadowmapResolution", 2048);
            SetSerializedInt(so, "m_AdditionalLightsPerObjectLimit", 8);

            SerializedProperty mainMode = so.FindProperty("m_MainLightRenderingMode");
            if (mainMode != null) mainMode.intValue = (int)LightRenderingMode.PerPixel;
            SerializedProperty addMode = so.FindProperty("m_AdditionalLightsRenderingMode");
            if (addMode != null) addMode.intValue = (int)LightRenderingMode.PerPixel;

            so.ApplyModifiedPropertiesWithoutUndo();
        }

        private static void WireQualitySettingsPipelines(UniversalRenderPipelineAsset[] orderedAssets)
        {
            UnityEngine.Object[] qualAssets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/QualitySettings.asset");
            if (qualAssets == null || qualAssets.Length == 0) return;

            var so = new SerializedObject(qualAssets[0]);
            SerializedProperty list = so.FindProperty("m_QualitySettings");
            if (list != null && list.isArray)
            {
                int count = Mathf.Min(list.arraySize, orderedAssets.Length);
                for (int i = 0; i < count; i++)
                {
                    SerializedProperty elem = list.GetArrayElementAtIndex(i);
                    SerializedProperty rp = elem.FindPropertyRelative("customRenderPipeline");
                    if (rp != null)
                    {
                        rp.objectReferenceValue = orderedAssets[i];
                    }
                }
            }
            so.ApplyModifiedPropertiesWithoutUndo();
        }

        // ---------------------------------------------------------------------
        // 4. Shared PBR & Custom Shader Materials (All Contract Slots)
        // ---------------------------------------------------------------------
        private static Dictionary<string, Material> CreateAllContractMaterials()
        {
            var mats = new Dictionary<string, Material>(StringComparer.OrdinalIgnoreCase);

            Shader urpLit = Shader.Find("Universal Render Pipeline/Lit");
            Shader asphaltShader = Shader.Find("FormulaBenchmark/AsphaltURP");
            if (asphaltShader == null || ShaderUtil.ShaderHasError(asphaltShader))
                throw new InvalidOperationException("AsphaltURP shader missing or invalid.");
            Shader carPaintShader = Shader.Find("FormulaBenchmark/CarPaintURP") ?? urpLit;
            Shader carbonShader = Shader.Find("FormulaBenchmark/CarbonURP") ?? urpLit;
            Shader skyShader = Shader.Find("Skybox/Panoramic") ?? Shader.Find("Skybox/Procedural");

            // -- Track Asphalt (Custom Shader)
            Material asphalt = CreateOrReplaceMaterial("MAT_Asphalt", asphaltShader);
            asphalt.SetColor("_BaseColor", new Color(0.32f, 0.33f, 0.35f, 1f));
            asphalt.SetFloat("_MicroTiling", 1.0f);
            asphalt.SetFloat("_MacroTiling", 0.08f);
            asphalt.SetFloat("_Smoothness", 0.30f);
            asphalt.EnableKeyword("_CLEARCOAT");
            if (!AssignTextureIfFound(asphalt, "_BaseMap", "asphalt", "albedo", "basecolor") ||
                !AssignTextureIfFound(asphalt, "_MacroMap", "asphalt", "_ao") ||
                !AssignTextureIfFound(asphalt, "_BumpMap", "asphalt", "normal", "nrm") ||
                !AssignTextureIfFound(asphalt, "_MaskMap", "asphalt", "unity_maskmap", "maskmap"))
                throw new InvalidDataException("Incomplete asphalt PBR textures.");
            mats["MAT_Asphalt"] = asphalt;

            // -- Car Paint Gloss & Matte (Custom Clear Coat Shader)
            Material carGloss = CreateOrReplaceMaterial("MAT_CarPaint_Gloss", carPaintShader);
            carGloss.SetColor("_BaseColor", new Color(0.78f, 0.08f, 0.11f, 1f));
            carGloss.SetColor("_SecondaryColor", new Color(0.10f, 0.11f, 0.13f, 1f));
            carGloss.SetColor("_AccentColor", new Color(0.96f, 0.80f, 0.22f, 1f));
            carGloss.SetFloat("_GlossRatio", 0.85f);
            carGloss.SetFloat("_ClearCoatMask", 0.92f);
            carGloss.SetFloat("_ClearCoatSmoothness", 0.96f);
            carGloss.EnableKeyword("_CLEARCOAT");
            AssignTextureIfFound(carGloss, "_FlakeNormalMap", "flake", "normal");
            mats["MAT_CarPaint_Gloss"] = carGloss;

            Material carMatte = CreateOrReplaceMaterial("MAT_CarPaint_Matte", carPaintShader);
            carMatte.SetColor("_BaseColor", new Color(0.12f, 0.14f, 0.28f, 1f));
            carMatte.SetColor("_SecondaryColor", new Color(0.85f, 0.12f, 0.18f, 1f));
            carMatte.SetColor("_AccentColor", new Color(0.96f, 0.72f, 0.08f, 1f));
            carMatte.SetFloat("_GlossRatio", 0.28f);
            carMatte.SetFloat("_ClearCoatMask", 0.22f);
            carMatte.SetFloat("_ClearCoatSmoothness", 0.55f);
            carMatte.EnableKeyword("_CLEARCOAT");
            mats["MAT_CarPaint_Matte"] = carMatte;

            // -- Carbon Fiber (Custom 2x2 Twill Anisotropic Shader)
            Material carbon = CreateOrReplaceMaterial("MAT_CarbonFiber", carbonShader);
            carbon.SetColor("_BaseColor", new Color(0.11f, 0.115f, 0.125f, 1f));
            carbon.SetFloat("_WeaveTiling", 42f);
            carbon.SetFloat("_ClearCoatMask", 0.72f);
            carbon.EnableKeyword("_CLEARCOAT");
            AssignTextureIfFound(carbon, "_BaseMap", "carbon", "albedo");
            AssignTextureIfFound(carbon, "_BumpMap", "carbon", "normal");
            AssignTextureIfFound(carbon, "_MaskMap", "carbon", "unity_maskmap", "maskmap");
            mats["MAT_CarbonFiber"] = carbon;

            // -- Remaining Car Material Slots (coordinate_and_asset_spec.json)
            mats["MAT_Metal_Dark"] = CreateStandardUrpLit("MAT_Metal_Dark", urpLit, new Color(0.16f, 0.17f, 0.19f), 0.85f, 0.55f, "metal");
            mats["MAT_Rim_Alloy"] = CreateStandardUrpLit("MAT_Rim_Alloy", urpLit, new Color(0.68f, 0.70f, 0.74f), 0.90f, 0.72f, "rim");
            mats["MAT_Rubber_Tire"] = CreateStandardUrpLit("MAT_Rubber_Tire", urpLit, new Color(0.08f, 0.08f, 0.085f), 0.02f, 0.22f, "tire");
            mats["MAT_Glass_Visor"] = CreateStandardUrpLit("MAT_Glass_Visor", urpLit, new Color(0.04f, 0.06f, 0.10f), 0.15f, 0.95f, null);

            Material rainLight = CreateStandardUrpLit("MAT_Emissive_RainLight", urpLit, new Color(0.35f, 0.02f, 0.02f), 0.0f, 0.8f, null);
            rainLight.EnableKeyword("_EMISSION");
            rainLight.SetColor("_EmissionColor", Color.black);
            mats["MAT_Emissive_RainLight"] = rainLight;

            mats["MAT_Mirror_Surface"] = CreateStandardUrpLit("MAT_Mirror_Surface", urpLit, Color.white, 0.0f, 0.95f, null);

            // -- Track & Environment Material Slots (coordinate_and_asset_spec.json)
            mats["MAT_Kerb_RedWhite"] = CreateStandardUrpLit("MAT_Kerb_RedWhite", urpLit, new Color(0.85f, 0.85f, 0.85f), 0.0f, 0.35f, "kerb");
            mats["MAT_Grass"] = CreateStandardUrpLit("MAT_Grass", urpLit, new Color(0.24f, 0.40f, 0.17f), 0.0f, 0.18f, "grass");
            mats["MAT_Gravel"] = CreateStandardUrpLit("MAT_Gravel", urpLit, new Color(0.56f, 0.52f, 0.45f), 0.0f, 0.12f, "gravel");
            mats["MAT_Concrete_Wall"] = CreateStandardUrpLit("MAT_Concrete_Wall", urpLit, new Color(0.75f, 0.76f, 0.77f), 0.0f, 0.25f, "concrete_wall");
            mats["MAT_Metal_Guardrail"] = CreateStandardUrpLit("MAT_Metal_Guardrail", urpLit, new Color(0.78f, 0.80f, 0.82f), 0.82f, 0.55f, "guardrail");
            mats["MAT_CatchFence"] = CreateStandardUrpLit("MAT_CatchFence", urpLit, new Color(0.35f, 0.37f, 0.40f), 0.75f, 0.45f, "fence");
            mats["MAT_PitBuilding"] = CreateStandardUrpLit("MAT_PitBuilding", urpLit, new Color(0.76f, 0.78f, 0.81f), 0.18f, 0.45f, "pit");
            mats["MAT_Grandstand"] = CreateStandardUrpLit("MAT_Grandstand", urpLit, new Color(0.55f, 0.58f, 0.62f), 0.12f, 0.35f, "grandstand");
            mats["MAT_Gantry"] = CreateStandardUrpLit("MAT_Gantry", urpLit, new Color(0.20f, 0.22f, 0.26f), 0.75f, 0.50f, "gantry");

            Material floodlight = CreateStandardUrpLit("MAT_Floodlight", urpLit, new Color(0.85f, 0.88f, 0.92f), 0.4f, 0.7f, null);
            floodlight.EnableKeyword("_EMISSION");
            floodlight.SetColor("_EmissionColor", Color.black);
            mats["MAT_Floodlight"] = floodlight;

            mats["MAT_Tree_Bark"] = CreateStandardUrpLit("MAT_Tree_Bark", urpLit, new Color(0.28f, 0.21f, 0.15f), 0.0f, 0.12f, "bark");
            mats["MAT_Tree_Foliage"] = CreateStandardUrpLit("MAT_Tree_Foliage", urpLit, new Color(0.18f, 0.34f, 0.14f), 0.0f, 0.22f, "foliage");
            mats["MAT_BrakeBoard_50"] = CreateStandardUrpLit("MAT_BrakeBoard_50", urpLit, Color.white, 0.0f, 0.35f, "brake_50");
            mats["MAT_BrakeBoard_100"] = CreateStandardUrpLit("MAT_BrakeBoard_100", urpLit, Color.white, 0.0f, 0.35f, "brake_100");
            mats["MAT_BrakeBoard_150"] = CreateStandardUrpLit("MAT_BrakeBoard_150", urpLit, Color.white, 0.0f, 0.35f, "brake_150");
            mats["MAT_SponsorBoard"] = CreateStandardUrpLit("MAT_SponsorBoard", urpLit, Color.white, 0.0f, 0.45f, "sponsor");
            mats["MAT_Terrain_Distant"] = CreateStandardUrpLit("MAT_Terrain_Distant", urpLit, new Color(0.29f, 0.37f, 0.22f), 0.0f, 0.10f, "terrain");

            // -- 4 Weather HDRI Skybox Materials
            mats["MAT_Sky_SunnyNoon"] = CreateSkyboxMaterial("MAT_Sky_SunnyNoon", skyShader, "sky_sunny_noon", new Color(0.45f, 0.68f, 0.96f), 1.0f);
            mats["MAT_Sky_SunsetDusk"] = CreateSkyboxMaterial("MAT_Sky_SunsetDusk", skyShader, "sky_sunset_dusk", new Color(0.85f, 0.48f, 0.28f), 0.72f);
            mats["MAT_Sky_OvercastWet"] = CreateSkyboxMaterial("MAT_Sky_OvercastWet", skyShader, "sky_overcast_wet", new Color(0.58f, 0.62f, 0.67f), 0.85f);
            mats["MAT_Sky_NightRace"] = CreateSkyboxMaterial("MAT_Sky_NightRace", skyShader, "sky_night_race", new Color(0.04f, 0.06f, 0.12f), 0.25f);

            AssetDatabase.SaveAssets();
            return mats;
        }

        private static Material CreateOrReplaceMaterial(string matName, Shader shader)
        {
            string path = $"{MaterialsRoot}/{matName}.mat";
            Material existing = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (existing != null)
            {
                existing.shader = shader;
                existing.enableInstancing = true;
                EditorUtility.SetDirty(existing);
                return existing;
            }
            var mat = new Material(shader)
            {
                name = matName,
                enableInstancing = true
            };
            AssetDatabase.CreateAsset(mat, path);
            return mat;
        }

        private static Material CreateStandardUrpLit(string matName, Shader urpLit, Color tint, float metallic, float smoothness, string texKeyword)
        {
            Material mat = CreateOrReplaceMaterial(matName, urpLit);
            mat.SetColor("_BaseColor", tint);
            mat.SetFloat("_Metallic", metallic);
            mat.SetFloat("_Smoothness", smoothness);
            if (!string.IsNullOrEmpty(texKeyword))
            {
                AssignTextureIfFound(mat, "_BaseMap", texKeyword, "albedo", "basecolor", "diffuse", "");
                if (AssignTextureIfFound(mat, "_BumpMap", texKeyword, "normal", "nrm"))
                {
                    mat.EnableKeyword("_NORMALMAP");
                }
            }
            EditorUtility.SetDirty(mat);
            return mat;
        }

        private static Material CreateSkyboxMaterial(string matName, Shader skyShader, string hdrFileStem, Color fallbackTint, float exposure)
        {
            Material mat = CreateOrReplaceMaterial(matName, skyShader);
            Texture2D hdr = FindImportedTexture(hdrFileStem);
            if (hdr != null && mat.HasProperty("_MainTex"))
            {
                mat.SetTexture("_MainTex", hdr);
                mat.SetFloat("_Exposure", exposure);
                mat.SetColor("_Tint", Color.gray); // Panoramic Skybox neutral tint = 0.5 gray
            }
            else if (mat.HasProperty("_Tint"))
            {
                mat.SetColor("_Tint", fallbackTint);
                mat.SetFloat("_Exposure", exposure);
            }
            EditorUtility.SetDirty(mat);
            return mat;
        }

        private static bool AssignTextureIfFound(Material mat, string shaderProp, string primaryKey, params string[] secondaryKeys)
        {
            if (mat == null || !mat.HasProperty(shaderProp)) return false;
            Texture2D tex = FindImportedTexture(primaryKey, secondaryKeys);
            if (tex != null)
            {
                mat.SetTexture(shaderProp, tex);
                return true;
            }
            return false;
        }

        private static Texture2D FindImportedTexture(string primaryKey, params string[] secondaryKeys)
        {
            string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { SharedImportRoot });
            if (guids == null || guids.Length == 0) return null;

            foreach (string sec in (secondaryKeys != null && secondaryKeys.Length > 0 ? secondaryKeys : new[] { "" }))
            {
                for (int i = 0; i < guids.Length; i++)
                {
                    string p = AssetDatabase.GUIDToAssetPath(guids[i]);
                    string fname = Path.GetFileNameWithoutExtension(p).ToLowerInvariant();
                    if (!fname.Contains(primaryKey.ToLowerInvariant())) continue;
                    if (!string.IsNullOrEmpty(sec) && !fname.Contains(sec.ToLowerInvariant())) continue;
                    return AssetDatabase.LoadAssetAtPath<Texture2D>(p);
                }
            }
            return null;
        }

        // ---------------------------------------------------------------------
        // 5. Build 3-LOD Formula Car Prefab (Exact coordinate_and_asset_spec.json)
        // ---------------------------------------------------------------------
        private static FormulaCarController BuildFormulaCarPrefab(Dictionary<string, Material> materials)
        {
            var root = new GameObject("FormulaCar_URP");
            var controller = root.AddComponent<FormulaCarController>();
            var lodGroup = root.AddComponent<LODGroup>();
            controller.carLodGroup = lodGroup;

            var visualRoot = new GameObject("ChassisVisual");
            visualRoot.transform.SetParent(root.transform, false);
            controller.chassisVisualRoot = visualRoot.transform;

            var lod0Renderers = new List<Renderer>();
            var lod1Renderers = new List<Renderer>();
            var lod2Renderers = new List<Renderer>();
            var paintRenderers = new List<Renderer>();

            // Body LOD0 / LOD1 / LOD2
            InstantiateCarPartLod(visualRoot.transform, "Body_LOD0", "SharedAssets/Cars/formula_car_body_lod0.obj", materials, lod0Renderers, paintRenderers, true, new Vector3(1.18f, 0.46f, 4.95f), new Vector3(0f, 0.40f, 0f));
            InstantiateCarPartLod(visualRoot.transform, "Body_LOD1", "SharedAssets/Cars/formula_car_body_lod1.obj", materials, lod1Renderers, paintRenderers, true, new Vector3(1.18f, 0.46f, 4.95f), new Vector3(0f, 0.40f, 0f));
            InstantiateCarPartLod(visualRoot.transform, "Body_LOD2", "SharedAssets/Cars/formula_car_body_lod2.obj", materials, lod2Renderers, paintRenderers, true, new Vector3(1.18f, 0.46f, 4.95f), new Vector3(0f, 0.40f, 0f));

            // Steering Wheel inside cockpit
            GameObject steerObj = InstantiateImportedMeshOrPrimitive(visualRoot.transform, "SteeringWheel", "SharedAssets/Cars/formula_steering_wheel.obj", materials, PrimitiveType.Cube, new Vector3(0.28f, 0.16f, 0.06f), new Vector3(0f, 0.56f, 0.52f), "MAT_CarbonFiber");
            controller.steeringWheelTransform = steerObj.transform;
            lod0Renderers.AddRange(steerObj.GetComponentsInChildren<Renderer>(true));

            // Rear Rain Light: reuse imported MAT_Emissive_RainLight renderer on Body_LOD0 if present, else create dedicated cube
            Renderer rainRend = FindRendererUsingMaterial(visualRoot.transform, "MAT_Emissive_RainLight");
            if (rainRend == null)
            {
                GameObject rainLight = GameObject.CreatePrimitive(PrimitiveType.Cube);
                rainLight.name = "RearRainLight";
                rainLight.transform.SetParent(visualRoot.transform, false);
                rainLight.transform.localPosition = new Vector3(0f, 0.34f, -2.55f);
                rainLight.transform.localScale = new Vector3(0.07f, 0.11f, 0.03f);
                UnityEngine.Object.DestroyImmediate(rainLight.GetComponent<Collider>());
                rainRend = rainLight.GetComponent<Renderer>();
                rainRend.sharedMaterial = materials["MAT_Emissive_RainLight"];
                lod0Renderers.Add(rainRend);
            }
            controller.rainLightRenderer = rainRend;

            // 4 Independent Wheels at exact locked spec coordinates:
            // front_axle_z = +1.70, rear_axle_z = -1.70, track_width = 1.56 (+/-0.78), wheel_radius = 0.36
            controller.frontLeftSteerPivot = BuildWheelAssembly(root.transform, "Wheel_FL", new Vector3(-0.78f, 0.36f, 1.70f), true, materials, lod0Renderers, lod1Renderers, lod2Renderers, paintRenderers, out controller.frontLeftWheelMesh);
            controller.frontRightSteerPivot = BuildWheelAssembly(root.transform, "Wheel_FR", new Vector3(0.78f, 0.36f, 1.70f), true, materials, lod0Renderers, lod1Renderers, lod2Renderers, paintRenderers, out controller.frontRightWheelMesh);
            BuildWheelAssembly(root.transform, "Wheel_RL", new Vector3(-0.78f, 0.36f, -1.70f), false, materials, lod0Renderers, lod1Renderers, lod2Renderers, paintRenderers, out controller.rearLeftWheelMesh);
            BuildWheelAssembly(root.transform, "Wheel_RR", new Vector3(0.78f, 0.36f, -1.70f), false, materials, lod0Renderers, lod1Renderers, lod2Renderers, paintRenderers, out controller.rearRightWheelMesh);

            // LOD thresholds strictly locked in Configs/coordinate_and_asset_spec.json: LOD0=0.35, LOD1=0.12, LOD2=0.02
            lodGroup.SetLODs(new[]
            {
                new LOD(0.35f, lod0Renderers.ToArray()),
                new LOD(0.12f, lod1Renderers.ToArray()),
                new LOD(0.02f, lod2Renderers.ToArray())
            });
            lodGroup.RecalculateBounds();
            lodGroup.fadeMode = LODFadeMode.CrossFade;
            lodGroup.animateCrossFading = true;

            controller.paintRenderers = paintRenderers.ToArray();
            controller.detailShadowRenderers = new[] { rainRend };

            GameObject savedPrefab = PrefabUtility.SaveAsPrefabAsset(root, CarPrefabPath);
            UnityEngine.Object.DestroyImmediate(root);

            return savedPrefab != null ? savedPrefab.GetComponent<FormulaCarController>() : null;
        }

        private static void InstantiateCarPartLod(Transform parent, string name, string relSharedPath, Dictionary<string, Material> materials,
            List<Renderer> lodBucket, List<Renderer> paintBucket, bool isPaintable, Vector3 fallbackScale, Vector3 fallbackPos)
        {
            GameObject part = InstantiateImportedMeshOrPrimitive(parent, name, relSharedPath, materials, PrimitiveType.Cube, fallbackScale, fallbackPos, "MAT_CarPaint_Gloss");
            Renderer[] rends = part.GetComponentsInChildren<Renderer>(true);
            lodBucket.AddRange(rends);
            if (isPaintable)
            {
                paintBucket.AddRange(rends);
            }
        }

        private static Transform BuildWheelAssembly(Transform carRoot, string name, Vector3 localPos, bool isFront,
            Dictionary<string, Material> materials, List<Renderer> lod0, List<Renderer> lod1, List<Renderer> lod2,
            List<Renderer> paintBucket, out Transform spinRoot)
        {
            var pivot = new GameObject(name + "_SteerPivot");
            pivot.transform.SetParent(carRoot, false);
            pivot.transform.localPosition = localPos;

            var spin = new GameObject(name + "_SpinRoot");
            spin.transform.SetParent(pivot.transform, false);
            spinRoot = spin.transform;

            string prefix = isFront ? "SharedAssets/Cars/formula_wheel_front" : "SharedAssets/Cars/formula_wheel_rear";
            float tireWidth = isFront ? 0.305f : 0.375f;

            GameObject w0 = InstantiateWheelLod(spin.transform, name + "_LOD0", prefix + "_lod0.obj", tireWidth, materials);
            GameObject w1 = InstantiateWheelLod(spin.transform, name + "_LOD1", prefix + "_lod1.obj", tireWidth, materials);
            GameObject w2 = InstantiateWheelLod(spin.transform, name + "_LOD2", prefix + "_lod2.obj", tireWidth, materials);

            Renderer[] r0 = w0.GetComponentsInChildren<Renderer>(true);
            Renderer[] r1 = w1.GetComponentsInChildren<Renderer>(true);
            Renderer[] r2 = w2.GetComponentsInChildren<Renderer>(true);
            lod0.AddRange(r0);
            lod1.AddRange(r1);
            lod2.AddRange(r2);
            paintBucket.AddRange(r0);
            paintBucket.AddRange(r1);
            paintBucket.AddRange(r2);

            return pivot.transform;
        }

        private static Renderer FindRendererUsingMaterial(Transform root, string matNameContains)
        {
            Renderer[] all = root.GetComponentsInChildren<Renderer>(true);
            for (int i = 0; i < all.Length; i++)
            {
                Material[] mats = all[i].sharedMaterials;
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] != null && mats[m].name.IndexOf(matNameContains, StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        return all[i];
                    }
                }
            }
            return null;
        }

        private static GameObject InstantiateWheelLod(Transform parent, string name, string relSharedPath, float tireWidth, Dictionary<string, Material> materials)
        {
            GameObject imported = TryInstantiateImportedModel(relSharedPath, parent, name, materials);
            if (imported != null) return imported;

            GameObject cyl = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            cyl.name = name;
            cyl.transform.SetParent(parent, false);
            cyl.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
            cyl.transform.localScale = new Vector3(0.72f, tireWidth * 0.5f, 0.72f);
            UnityEngine.Object.DestroyImmediate(cyl.GetComponent<Collider>());
            cyl.GetComponent<Renderer>().sharedMaterial = materials["MAT_Rubber_Tire"];
            return cyl;
        }

        // ---------------------------------------------------------------------
        // 6. Build Complete Assets/Scenes/FormulaCircuit_URP.unity Scene
        // ---------------------------------------------------------------------
        private static void BuildFormulaCircuitScene(Dictionary<string, UrpTierAssets> tierMap, Dictionary<string, Material> materials, FormulaCarController carPrefab)
        {
            Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

            // Load circuit_data.json
            string circuitPath = ConfigPathResolver.ResolveCircuitDataFile();
            CircuitData circuit = CircuitData.LoadFromFile(circuitPath);

            // Root Manager GameObject
            var managersObj = new GameObject("BenchmarkManagers");
            var spline = managersObj.AddComponent<TrackSpline>();
            if (circuit != null)
            {
                spline.InitializeWithData(circuit);
            }
            else
            {
                spline.EnsureInitialized();
                circuit = spline.Data;
            }

            var gridManager = managersObj.AddComponent<RaceGridManager>();
            gridManager.trackSpline = spline;
            gridManager.carPrefab = carPrefab;
            gridManager.baseCarPaintGlossMaterial = materials["MAT_CarPaint_Gloss"];
            gridManager.baseCarPaintMatteMaterial = materials["MAT_CarPaint_Matte"];

            var envCtrl = managersObj.AddComponent<EnvironmentController>();
            envCtrl.skySunnyNoon = materials["MAT_Sky_SunnyNoon"];
            envCtrl.skySunsetDusk = materials["MAT_Sky_SunsetDusk"];
            envCtrl.skyOvercastWet = materials["MAT_Sky_OvercastWet"];
            envCtrl.skyNightRace = materials["MAT_Sky_NightRace"];
            envCtrl.raceGridManager = gridManager;

            var sectorOpt = managersObj.AddComponent<TrackSectorOptimizer>();
            sectorOpt.sectorCount = Mathf.Max(1, circuit.sector_count);

            var mirrorCtrl = managersObj.AddComponent<AdaptiveMirrorController>();
            mirrorCtrl.mirrorDisplayMaterial = materials["MAT_Mirror_Surface"];

            var cpuLoad = managersObj.AddComponent<CpuSimulationLoad>();
            var qualCtrl = managersObj.AddComponent<UrpQualityAndAblationController>();
            var runner = managersObj.AddComponent<BenchmarkRunner>();

            // Directional Sun Light
            var sunObj = new GameObject("DirectionalSunLight");
            Light sun = sunObj.AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.shadows = LightShadows.Soft;
            sun.intensity = 3.2f;
            envCtrl.sunLight = sun;

            // Global Post-Processing Volume (ACES Filmic + Fixed Exposure + Subtle Bloom)
            var volObj = new GameObject("GlobalVolume_URP");
            Volume vol = volObj.AddComponent<Volume>();
            vol.isGlobal = true;
            vol.priority = 10;
            vol.profile = CreateOrReplaceGlobalVolumeProfile();
            envCtrl.globalVolume = vol;

            // Main Camera
            var camObj = new GameObject("MainCamera");
            camObj.tag = "MainCamera";
            Camera mainCam = camObj.AddComponent<Camera>();
            mainCam.nearClipPlane = 0.08f;
            mainCam.farClipPlane = 2500.0f;
            mainCam.fieldOfView = 48.0f;
            mainCam.allowHDR = true;
            mainCam.allowMSAA = false;
            var urpCamData = camObj.AddComponent<UniversalAdditionalCameraData>();
            urpCamData.renderPostProcessing = true;
            urpCamData.antialiasing = AntialiasingMode.TemporalAntiAliasing;
            urpCamData.stopNaN = true;

            var camRig = camObj.AddComponent<CameraRigController>();
            camRig.targetCamera = mainCam;
            camRig.trackSpline = spline;

            // Wire Quality & Ablation Controller directly to all 4 URP Pipeline & Renderer assets
            qualCtrl.urpPerformanceAsset = tierMap["performance"].pipelineAsset;
            qualCtrl.urpBalancedAsset = tierMap["balanced"].pipelineAsset;
            qualCtrl.urpQualityAsset = tierMap["quality"].pipelineAsset;
            qualCtrl.urpUltraAsset = tierMap["ultra"].pipelineAsset;
            qualCtrl.rendererPerformance = tierMap["performance"].rendererData;
            qualCtrl.rendererBalanced = tierMap["balanced"].rendererData;
            qualCtrl.rendererQuality = tierMap["quality"].rendererData;
            qualCtrl.rendererUltra = tierMap["ultra"].rendererData;
            qualCtrl.cameraRigController = camRig;
            qualCtrl.environmentController = envCtrl;
            qualCtrl.raceGridManager = gridManager;
            qualCtrl.trackSectorOptimizer = sectorOpt;
            qualCtrl.mirrorController = mirrorCtrl;

            runner.trackSpline = spline;
            runner.raceGridManager = gridManager;
            runner.cameraRigController = camRig;
            runner.environmentController = envCtrl;
            runner.trackSectorOptimizer = sectorOpt;
            runner.mirrorController = mirrorCtrl;
            runner.cpuSimulationLoad = cpuLoad;
            runner.qualityController = qualCtrl;

            // Build all 6 Track Sectors, Props, Floodlights, and Reflection Probes
            BuildCircuitGeometryAndProps(circuit, materials, envCtrl, sectorOpt);

            // Apply baseline Sunny Noon lighting so scene opens in clean state
            envCtrl.ApplyWeather("sunny_noon");

            // Save Scene & Register in Build Settings
            EditorSceneManager.SaveScene(scene, MainScenePath);
            EditorBuildSettings.scenes = new[]
            {
                new EditorBuildSettingsScene(MainScenePath, true)
            };

            // Compute Unity Static Occlusion Culling data for trackside buildings/grandstands/barriers
            try
            {
                StaticOcclusionCulling.smallestOccluder = 4.0f;
                StaticOcclusionCulling.smallestHole = 0.5f;
                StaticOcclusionCulling.backfaceThreshold = 100.0f;
                StaticOcclusionCulling.Compute();
                EditorSceneManager.SaveScene(scene, MainScenePath);
            }
            catch (Exception ex)
            {
                Debug.LogWarning($"[ProjectBootstrap] StaticOcclusionCulling.Compute skipped/warning: {ex.Message}");
            }
        }

        private static VolumeProfile CreateOrReplaceGlobalVolumeProfile()
        {
            string profilePath = $"{VolumeRoot}/GlobalVolumeProfile_URP.asset";
            if (File.Exists(profilePath)) AssetDatabase.DeleteAsset(profilePath);

            var profile = ScriptableObject.CreateInstance<VolumeProfile>();
            var tone = profile.Add<Tonemapping>(true);
            tone.mode.overrideState = true;
            tone.mode.value = TonemappingMode.ACES;

            var colorAdj = profile.Add<ColorAdjustments>(true);
            colorAdj.postExposure.overrideState = true;
            colorAdj.postExposure.value = 0.0f;
            colorAdj.contrast.overrideState = true;
            colorAdj.contrast.value = 6.0f;

            var bloom = profile.Add<Bloom>(true);
            bloom.threshold.overrideState = true;
            bloom.threshold.value = 1.15f;
            bloom.intensity.overrideState = true;
            bloom.intensity.value = 0.16f;
            bloom.scatter.overrideState = true;
            bloom.scatter.value = 0.65f;

            // Attach native URP SSR Volume override via reflection if available in Unity 6.1+
            Type ssrVolType = FindTypeInAssemblies("ScreenSpaceReflectionVolume") ?? FindTypeInAssemblies("ScreenSpaceReflections");
            if (ssrVolType != null && typeof(VolumeComponent).IsAssignableFrom(ssrVolType))
            {
                profile.Add(ssrVolType, true);
            }

            AssetDatabase.CreateAsset(profile, profilePath);
            AssetDatabase.SaveAssets();
            return profile;
        }

        private static void BuildCircuitGeometryAndProps(CircuitData circuit, Dictionary<string, Material> materials,
            EnvironmentController envCtrl, TrackSectorOptimizer sectorOpt)
        {
            var circuitRoot = new GameObject("Circuit_ApexSovereign");
            var sectorRoots = new Dictionary<int, GameObject>();
            var sectorPropRenderers = new Dictionary<int, List<Renderer>>();
            var sectorLodGroups = new Dictionary<int, List<LODGroup>>();
            var sectorProbes = new Dictionary<int, List<ReflectionProbe>>();
            var sectorFloodlights = new Dictionary<int, List<Light>>();

            var allFloodlights = new List<Light>();
            var allFloodFixtures = new List<Renderer>();

            int secCount = Mathf.Max(6, circuit.sector_count);
            for (int s = 0; s < secCount; s++)
            {
                var secObj = new GameObject($"Sector_{s}");
                secObj.transform.SetParent(circuitRoot.transform, false);
                sectorRoots[s] = secObj;
                sectorPropRenderers[s] = new List<Renderer>();
                sectorLodGroups[s] = new List<LODGroup>();
                sectorProbes[s] = new List<ReflectionProbe>();
                sectorFloodlights[s] = new List<Light>();
            }

            // 1. Track Sector Meshes (Asphalt, Kerbs, Runoff, Barriers)
            if (circuit.sectors.Count != secCount)
                throw new InvalidDataException("Missing circuit sectors. Generate assets before setup.");
            for (int sid = 0; sid < secCount; sid++)
            {
                TrackSectorData sec = circuit.sectors[sid];
                if (sec.id != sid || sec.asphalt_mesh != $"SharedAssets/Tracks/track_asphalt_s{sid}.obj")
                    throw new InvalidDataException($"Inconsistent circuit sector {sid}.");
                Transform parent = sectorRoots[sid].transform;
                var road = AsphaltMeshBuilder.Create(parent, $"Asphalt_S{sid}", SharedImportRoot,
                    sec.asphalt_mesh, materials["MAT_Asphalt"]);
                SetStaticFlagsRecursive(road, StaticEditorFlags.ContributeGI | StaticEditorFlags.OccludeeStatic |
                    StaticEditorFlags.ReflectionProbeStatic | StaticEditorFlags.OccluderStatic);
                if (!PlaceStaticTrackMesh(parent, $"Kerbs_S{sid}", sec.kerbs_mesh, materials, "MAT_Kerb_RedWhite", false, out _) ||
                    !PlaceStaticTrackMesh(parent, $"Runoff_S{sid}", sec.runoff_mesh, materials, "MAT_Grass", false, out _) ||
                    !PlaceStaticTrackMesh(parent, $"Barriers_S{sid}", sec.barriers_mesh, materials, "MAT_Concrete_Wall", true, out _))
                    throw new InvalidDataException($"Incomplete circuit sector {sid}.");
            }

            // Distant terrain surround mesh (actual path SharedAssets/Tracks/track_distant_terrain.obj)
            if (!PlaceStaticTrackMesh(circuitRoot.transform, "DistantTerrain", "SharedAssets/Tracks/track_distant_terrain.obj", materials, "MAT_Terrain_Distant", false, out _))
            {
                throw new InvalidDataException("Missing track_distant_terrain.obj.");
            }

            // 2. Buildings, Grandstands, Gantries
            PlacePropGroup(circuit.props.pit_buildings, "PitBuilding", "MAT_PitBuilding", sectorRoots, sectorPropRenderers, materials, true);
            PlacePropGroup(circuit.props.grandstands, "Grandstand", "MAT_Grandstand", sectorRoots, sectorPropRenderers, materials, true);
            PlacePropGroup(circuit.props.gantries, "Gantry", "MAT_Gantry", sectorRoots, sectorPropRenderers, materials, false);

            // 3. Track Floodlights (Night Race Forward+ Spot Lights)
            for (int i = 0; i < circuit.props.floodlights.Count; i++)
            {
                FloodlightPropData fl = circuit.props.floodlights[i];
                int sid = Mathf.Clamp(fl.sector_id, 0, secCount - 1);
                Transform parent = sectorRoots[sid].transform;

                GameObject pole = InstantiateImportedMeshOrPrimitive(parent, $"FloodlightPole_{i:00}", fl.mesh, materials,
                    PrimitiveType.Cylinder, new Vector3(0.35f, 9.0f, 0.35f), fl.pos, "MAT_Floodlight");
                pole.transform.position = fl.pos;
                pole.transform.rotation = Quaternion.Euler(0f, fl.yaw_deg, 0f);
                allFloodFixtures.AddRange(pole.GetComponentsInChildren<Renderer>(true));

                var lightGo = new GameObject($"FloodlightSpot_{i:00}");
                lightGo.transform.SetParent(pole.transform, false);
                lightGo.transform.position = fl.light_pos.sqrMagnitude > 0.01f ? fl.light_pos : (fl.pos + Vector3.up * 16f);
                Vector3 dir = fl.light_dir.sqrMagnitude > 0.01f ? fl.light_dir.normalized : Vector3.down;
                lightGo.transform.rotation = Quaternion.LookRotation(dir, Vector3.up);

                Light spot = lightGo.AddComponent<Light>();
                spot.type = LightType.Spot;
                spot.intensity = 42.0f;
                spot.range = 65.0f;
                spot.spotAngle = 78.0f;
                spot.shadows = LightShadows.None;
                spot.enabled = false;

                allFloodlights.Add(spot);
                sectorFloodlights[sid].Add(spot);
            }

            // 4. 3-LOD Trees
            for (int i = 0; i < circuit.props.trees.Count; i++)
            {
                TreePropData tree = circuit.props.trees[i];
                int sid = Mathf.Clamp(tree.sector_id, 0, secCount - 1);
                GameObject treeObj = BuildTreeWithLods(sectorRoots[sid].transform, $"Tree_{tree.variant}_{i:000}", tree, materials, out LODGroup lg);
                sectorPropRenderers[sid].AddRange(treeObj.GetComponentsInChildren<Renderer>(true));
                if (lg != null) sectorLodGroups[sid].Add(lg);
            }

            // 5. Brake Distance Boards (50 / 100 / 150) & Sponsor Billboards
            for (int i = 0; i < circuit.props.brake_boards.Count; i++)
            {
                BrakeBoardPropData bb = circuit.props.brake_boards[i];
                int sid = Mathf.Clamp(bb.sector_id, 0, secCount - 1);
                string matKey = $"MAT_BrakeBoard_{bb.distance_label}";
                if (!materials.ContainsKey(matKey)) matKey = "MAT_BrakeBoard_100";
                GameObject obj = InstantiateImportedMeshOrPrimitive(sectorRoots[sid].transform, $"BrakeBoard_{bb.distance_label}_{i:00}", bb.mesh, materials,
                    PrimitiveType.Cube, new Vector3(1.2f, 0.9f, 0.1f), bb.pos, matKey);
                obj.transform.position = bb.pos;
                obj.transform.rotation = Quaternion.Euler(0f, bb.yaw_deg, 0f);
            }

            for (int i = 0; i < circuit.props.billboards.Count; i++)
            {
                BillboardPropData bill = circuit.props.billboards[i];
                int sid = Mathf.Clamp(bill.sector_id, 0, secCount - 1);
                GameObject obj = InstantiateImportedMeshOrPrimitive(sectorRoots[sid].transform, $"Billboard_{i:00}", bill.mesh, materials,
                    PrimitiveType.Cube, new Vector3(5.0f, 1.4f, 0.15f), bill.pos, "MAT_SponsorBoard");
                obj.transform.position = bill.pos;
                obj.transform.rotation = Quaternion.Euler(0f, bill.yaw_deg, 0f);
                sectorPropRenderers[sid].AddRange(obj.GetComponentsInChildren<Renderer>(true));
            }

            // 6. Trackside Reflection Probes (along track spline)
            if (circuit.props.reflection_probes.Count > 0)
            {
                for (int i = 0; i < circuit.props.reflection_probes.Count; i++)
                {
                    ReflectionProbePropData rp = circuit.props.reflection_probes[i];
                    int sid = Mathf.Clamp(rp.sector_id, 0, secCount - 1);
                    ReflectionProbe probe = CreateTrackReflectionProbe(sectorRoots[sid].transform, string.IsNullOrEmpty(rp.id) ? $"Probe_{i:00}" : rp.id, rp.pos, rp.box_size);
                    sectorProbes[sid].Add(probe);
                }
            }
            else
            {
                // Auto-place 12 reflection probes evenly around spline if none specified
                for (int i = 0; i < 12; i++)
                {
                    int sampleIdx = Mathf.Clamp((i * circuit.samples.Count) / 12, 0, Mathf.Max(0, circuit.samples.Count - 1));
                    TrackSampleData sample = circuit.samples[sampleIdx];
                    int sid = Mathf.Clamp(sample.sector_id, 0, secCount - 1);
                    ReflectionProbe probe = CreateTrackReflectionProbe(sectorRoots[sid].transform, $"AutoProbe_{i:00}", sample.pos + Vector3.up * 4.0f, new Vector3(55f, 22f, 120f));
                    sectorProbes[sid].Add(probe);
                }
            }

            envCtrl.trackFloodlights = allFloodlights.ToArray();
            envCtrl.floodlightFixtureRenderers = allFloodFixtures.ToArray();

            sectorOpt.sectors.Clear();
            for (int s = 0; s < secCount; s++)
            {
                sectorOpt.sectors.Add(new TrackSectorOptimizer.SectorRuntimeGroup
                {
                    sectorId = s,
                    sectorRoot = sectorRoots[s].transform,
                    distantPropRenderers = sectorPropRenderers[s].ToArray(),
                    propLodGroups = sectorLodGroups[s].ToArray(),
                    reflectionProbes = sectorProbes[s].ToArray(),
                    sectorFloodlights = sectorFloodlights[s].ToArray()
                });
            }
        }

        private static bool PlaceStaticTrackMesh(Transform parent, string name, string relSharedPath, Dictionary<string, Material> materials, string defaultMatKey, bool isOccluder, out GameObject placedInstance)
        {
            placedInstance = TryInstantiateImportedModel(relSharedPath, parent, name, materials, defaultMatKey);
            if (placedInstance == null) return false;

            StaticEditorFlags flags = StaticEditorFlags.ContributeGI | StaticEditorFlags.OccludeeStatic | StaticEditorFlags.ReflectionProbeStatic;
            if (isOccluder) flags |= StaticEditorFlags.OccluderStatic;
            SetStaticFlagsRecursive(placedInstance, flags);
            return true;
        }

        private static void PlacePropGroup(List<TrackPropPlacementData> list, string prefix, string defaultMatKey,
            Dictionary<int, GameObject> sectorRoots, Dictionary<int, List<Renderer>> sectorPropRenderers,
            Dictionary<string, Material> materials, bool isOccluder)
        {
            if (list == null) return;
            for (int i = 0; i < list.Count; i++)
            {
                TrackPropPlacementData p = list[i];
                int sid = Mathf.Clamp(p.sector_id, 0, sectorRoots.Count - 1);
                GameObject obj = InstantiateImportedMeshOrPrimitive(sectorRoots[sid].transform, $"{prefix}_{i:00}", p.mesh, materials,
                    PrimitiveType.Cube, new Vector3(12f, 6f, 24f), p.pos, defaultMatKey);
                obj.transform.position = p.pos;
                obj.transform.rotation = Quaternion.Euler(0f, p.yaw_deg, 0f);
                if (p.scale.sqrMagnitude > 0.001f) obj.transform.localScale = p.scale;

                StaticEditorFlags flags = StaticEditorFlags.ContributeGI | StaticEditorFlags.OccludeeStatic | StaticEditorFlags.ReflectionProbeStatic;
                if (isOccluder) flags |= StaticEditorFlags.OccluderStatic;
                SetStaticFlagsRecursive(obj, flags);

                sectorPropRenderers[sid].AddRange(obj.GetComponentsInChildren<Renderer>(true));
            }
        }

        private static GameObject BuildTreeWithLods(Transform parent, string name, TreePropData tree, Dictionary<string, Material> materials, out LODGroup lodGroup)
        {
            var root = new GameObject(name);
            root.transform.SetParent(parent, false);
            root.transform.position = tree.pos;
            root.transform.rotation = Quaternion.Euler(0f, tree.yaw_deg, 0f);
            float sc = tree.scale > 0.05f ? tree.scale : 1f;
            root.transform.localScale = new Vector3(sc, sc, sc);

            GameObject l0 = InstantiateImportedMeshOrPrimitive(root.transform, "LOD0", tree.mesh_lod0, materials, PrimitiveType.Capsule, new Vector3(2.4f, 4.5f, 2.4f), new Vector3(0f, 4.5f, 0f), "MAT_Tree_Foliage");
            GameObject l1 = InstantiateImportedMeshOrPrimitive(root.transform, "LOD1", tree.mesh_lod1, materials, PrimitiveType.Capsule, new Vector3(2.4f, 4.5f, 2.4f), new Vector3(0f, 4.5f, 0f), "MAT_Tree_Foliage");
            GameObject l2 = InstantiateImportedMeshOrPrimitive(root.transform, "LOD2", tree.mesh_lod2, materials, PrimitiveType.Quad, new Vector3(4.5f, 8.0f, 1.0f), new Vector3(0f, 4.0f, 0f), "MAT_Tree_Foliage");

            lodGroup = root.AddComponent<LODGroup>();
            lodGroup.SetLODs(new[]
            {
                new LOD(0.20f, l0.GetComponentsInChildren<Renderer>(true)),
                new LOD(0.06f, l1.GetComponentsInChildren<Renderer>(true)),
                new LOD(0.01f, l2.GetComponentsInChildren<Renderer>(true))
            });
            lodGroup.RecalculateBounds();
            SetStaticFlagsRecursive(root, StaticEditorFlags.OccludeeStatic | StaticEditorFlags.ContributeGI);
            return root;
        }

        private static ReflectionProbe CreateTrackReflectionProbe(Transform parent, string probeName, Vector3 pos, Vector3 boxSize)
        {
            var go = new GameObject(probeName);
            go.transform.SetParent(parent, false);
            go.transform.position = pos;

            ReflectionProbe probe = go.AddComponent<ReflectionProbe>();
            probe.mode = ReflectionProbeMode.Realtime;
            probe.refreshMode = ReflectionProbeRefreshMode.OnAwake;
            probe.timeSlicingMode = ReflectionProbeTimeSlicingMode.IndividualFaces;
            probe.resolution = 256;
            probe.size = boxSize.sqrMagnitude > 1f ? boxSize : new Vector3(50f, 20f, 100f);
            probe.boxProjection = true;
            probe.hdr = true;
            probe.farClipPlane = 400f;
            probe.importance = 1;
            return probe;
        }

        // ---------------------------------------------------------------------
        // Helpers: Model Loading, Material Slot Mapping, Build Metrics
        // ---------------------------------------------------------------------
        private static GameObject InstantiateImportedMeshOrPrimitive(Transform parent, string name, string relSharedPath,
            Dictionary<string, Material> materials, PrimitiveType fallbackPrimitive, Vector3 fallbackScale, Vector3 fallbackLocalPos, string defaultMatKey)
        {
            GameObject imported = TryInstantiateImportedModel(relSharedPath, parent, name, materials, defaultMatKey);
            if (imported != null) return imported;

            GameObject prim = GameObject.CreatePrimitive(fallbackPrimitive);
            prim.name = name;
            prim.transform.SetParent(parent, false);
            prim.transform.localPosition = fallbackLocalPos;
            prim.transform.localScale = fallbackScale;
            UnityEngine.Object.DestroyImmediate(prim.GetComponent<Collider>());
            if (materials.TryGetValue(defaultMatKey, out Material mat))
            {
                prim.GetComponent<Renderer>().sharedMaterial = mat;
            }
            return prim;
        }

        private static GameObject TryInstantiateImportedModel(string relSharedPath, Transform parent, string instanceName,
            Dictionary<string, Material> materials, string defaultMatKey = null)
        {
            if (string.IsNullOrEmpty(relSharedPath)) return null;

            string norm = relSharedPath.Replace('\\', '/');
            if (norm.StartsWith("SharedAssets/", StringComparison.OrdinalIgnoreCase))
            {
                norm = norm.Substring("SharedAssets/".Length);
            }

            string assetPath = $"{SharedImportRoot}/{norm}";
            GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(assetPath);
            if (prefab == null) return null;

            GameObject inst = UnityEngine.Object.Instantiate(prefab, parent, false);
            inst.name = instanceName;
            RemapMaterialsBySlotName(inst, materials, defaultMatKey);
            return inst;
        }

        private static void RemapMaterialsBySlotName(GameObject root, Dictionary<string, Material> materials, string defaultMatKey)
        {
            Renderer[] renderers = root.GetComponentsInChildren<Renderer>(true);
            for (int i = 0; i < renderers.Length; i++)
            {
                Renderer r = renderers[i];
                Material[] mats = r.sharedMaterials;
                for (int m = 0; m < mats.Length; m++)
                {
                    Material orig = mats[m];
                    Material replacement = null;
                    if (orig != null)
                    {
                        string cleanName = orig.name.Replace(" (Instance)", "").Trim();
                        if (materials.TryGetValue(cleanName, out Material exact))
                        {
                            replacement = exact;
                        }
                        else
                        {
                            foreach (var kvp in materials)
                            {
                                if (cleanName.IndexOf(kvp.Key, StringComparison.OrdinalIgnoreCase) >= 0)
                                {
                                    replacement = kvp.Value;
                                    break;
                                }
                            }
                        }
                    }

                    if (replacement == null && !string.IsNullOrEmpty(defaultMatKey) && materials.TryGetValue(defaultMatKey, out Material defMat))
                    {
                        replacement = defMat;
                    }

                    if (replacement != null)
                    {
                        mats[m] = replacement;
                    }
                }
                r.sharedMaterials = mats;
            }
        }

        private static void SetStaticFlagsRecursive(GameObject root, StaticEditorFlags flags)
        {
            GameObjectUtility.SetStaticEditorFlags(root, flags);
            foreach (Transform child in root.transform)
            {
                SetStaticFlagsRecursive(child.gameObject, flags);
            }
        }

        private static void SetSerializedBool(SerializedObject so, string propName, bool val)
        {
            SerializedProperty p = so.FindProperty(propName);
            if (p != null) p.boolValue = val;
        }

        private static void SetSerializedInt(SerializedObject so, string propName, int val)
        {
            SerializedProperty p = so.FindProperty(propName);
            if (p != null) p.intValue = val;
        }

        private static Type FindTypeInAssemblies(string shortTypeName)
        {
            Assembly[] assemblies = AppDomain.CurrentDomain.GetAssemblies();
            for (int a = 0; a < assemblies.Length; a++)
            {
                Type[] types;
                try { types = assemblies[a].GetTypes(); }
                catch { continue; }

                for (int t = 0; t < types.Length; t++)
                {
                    if (string.Equals(types[t].Name, shortTypeName, StringComparison.Ordinal))
                    {
                        return types[t];
                    }
                }
            }
            return null;
        }

        private static bool HasCommandLineArg(string flag)
        {
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length; i++)
            {
                if (string.Equals(args[i], flag, StringComparison.OrdinalIgnoreCase)) return true;
            }
            return false;
        }

        private static double ExtractShaderCompileSeconds(BuildReport report)
        {
            if (report == null || report.steps == null) return 0.0;
            double total = 0.0;
            for (int i = 0; i < report.steps.Length; i++)
            {
                BuildStep step = report.steps[i];
                if (step.name != null && step.name.IndexOf("shader", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    total += step.duration.TotalSeconds;
                }
            }
            return total;
        }

        private static long ComputeDirectorySizeBytes(string dir)
        {
            if (!Directory.Exists(dir)) return 0;
            long total = 0;
            foreach (string f in Directory.GetFiles(dir, "*", SearchOption.AllDirectories))
            {
                try { total += new FileInfo(f).Length; } catch { }
            }
            return total;
        }

        private static void WriteBuildMetricsLog(string repoRoot, BuildReport report, bool succeeded, double buildSec, double totalSec,
            double shaderSec, double buildSizeMb, double projectDiskMb, double libraryDiskMb, string exePath)
        {
            string logsDir = Path.Combine(repoRoot, "Results", "Logs");
            Directory.CreateDirectory(logsDir);
            string metricsPath = Path.Combine(logsDir, "unity_urp_build_metrics.json");

            var payload = new Dictionary<string, object>
            {
                { "engine", "Unity-URP" },
                { "unity_version", Application.unityVersion },
                { "timestamp_utc", DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture) },
                { "build_succeeded", succeeded },
                { "build_result", report.summary.result.ToString() },
                { "total_errors", report.summary.totalErrors },
                { "total_warnings", report.summary.totalWarnings },
                { "executable_path", exePath },
                { "build_time_s", Math.Round(buildSec, 2) },
                { "total_pipeline_time_s", Math.Round(totalSec, 2) },
                { "shader_compile_time_s", Math.Round(shaderSec, 2) },
                { "build_size_mb", Math.Round(buildSizeMb, 2) },
                { "project_disk_usage_mb", Math.Round(projectDiskMb, 2) },
                { "library_cache_size_mb", Math.Round(libraryDiskMb, 2) },
                { "scripting_backend", PlayerSettings.GetScriptingBackend(NamedBuildTarget.Standalone).ToString() },
                { "color_space", PlayerSettings.colorSpace.ToString() },
                { "enable_frame_timing_stats", PlayerSettings.enableFrameTimingStats }
            };

            File.WriteAllText(metricsPath, MiniJson.Serialize(payload, true), new UTF8Encoding(false));
        }
    }
}
