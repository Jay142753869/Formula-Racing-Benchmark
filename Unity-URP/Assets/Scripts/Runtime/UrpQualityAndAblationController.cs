using System;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Switches Unity 6 URP quality tiers (performance, balanced, quality, ultra) matching
    /// Configs/quality_tiers.json and executes all 6 URP ablations from Configs/ablation_matrix.json
    /// (none, no_ssr, no_ssao, no_clearcoat, no_probes, no_baked_gi) safely across Unity 6000.0-6000.7+.
    /// </summary>
    public class UrpQualityAndAblationController : MonoBehaviour
    {
        [Header("URP Pipeline Assets per Tier (Assigned by ProjectBootstrap)")]
        public UniversalRenderPipelineAsset urpPerformanceAsset;
        public UniversalRenderPipelineAsset urpBalancedAsset;
        public UniversalRenderPipelineAsset urpOptimizedAsset;
        public UniversalRenderPipelineAsset urpQualityAsset;
        public UniversalRenderPipelineAsset urpUltraAsset;

        [Header("URP Renderer Data Assets per Tier (Assigned by ProjectBootstrap)")]
        public ScriptableRendererData rendererPerformance;
        public ScriptableRendererData rendererBalanced;
        public ScriptableRendererData rendererOptimized;
        public ScriptableRendererData rendererQuality;
        public ScriptableRendererData rendererUltra;

        [Header("Scene Controllers")]
        public CameraRigController cameraRigController;
        public EnvironmentController environmentController;
        public RaceGridManager raceGridManager;
        public TrackSectorOptimizer trackSectorOptimizer;
        public AdaptiveMirrorController mirrorController;

        private QualityTiersConfigData m_QualityConfig;
        private string m_ActiveQualityTier = "balanced";
        private string m_ActiveAblation = "none";
        private UrpQualityTierData m_ActiveTierData;

        // State backups for clean reversible ablations
        private readonly Dictionary<Material, Shader> m_OriginalCarPaintShaders = new Dictionary<Material, Shader>();
        private LightmapData[] m_OriginalLightmaps;
        private LightProbes m_OriginalLightProbes;
        private bool m_LightmapBackupCaptured;

        private bool m_LastSsaoActive;
        private bool m_LastSsrActive;
        private bool m_LastSsrFeaturePresent;
        private bool m_LastClearCoatActive;
        private bool m_LastProbesActive;
        private bool m_LastBakedGiActive;

        private static readonly int GlobalDisableClearCoatId = Shader.PropertyToID("_GlobalDisableClearCoat");
        private static readonly int GlobalDisableBakedGiId = Shader.PropertyToID("_GlobalDisableBakedGI");

        public string ActiveQualityTier => m_ActiveQualityTier;
        public string ActiveAblation => m_ActiveAblation;

        private void Awake()
        {
            EnsureInitialized();
        }

        public void EnsureInitialized()
        {
            if (m_QualityConfig == null)
            {
                m_QualityConfig = QualityTiersConfigData.LoadDefaultOrFile();
            }
            if (cameraRigController == null) cameraRigController = FindFirstObjectByType<CameraRigController>();
            if (environmentController == null) environmentController = FindFirstObjectByType<EnvironmentController>();
            if (raceGridManager == null) raceGridManager = FindFirstObjectByType<RaceGridManager>();
            if (trackSectorOptimizer == null) trackSectorOptimizer = FindFirstObjectByType<TrackSectorOptimizer>();
            if (mirrorController == null) mirrorController = FindFirstObjectByType<AdaptiveMirrorController>();

            if (!m_LightmapBackupCaptured)
            {
                m_OriginalLightmaps = LightmapSettings.lightmaps;
                m_OriginalLightProbes = LightmapSettings.lightProbes;
                m_LightmapBackupCaptured = true;
            }
        }

        public void ApplyQualityAndAblation(string qualityTierId, string ablationFlag)
        {
            EnsureInitialized();

            if (string.IsNullOrEmpty(qualityTierId)) qualityTierId = "balanced";
            if (string.IsNullOrEmpty(ablationFlag)) ablationFlag = "none";

            string normTier = qualityTierId.Trim().ToLowerInvariant();
            string normAblation = ablationFlag.Trim().ToLowerInvariant();

            UrpQualityTierData tier;
            if (normTier == "optimized")
            {
                tier = new UrpQualityTierData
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
            }
            else if (!m_QualityConfig.tiers.TryGetValue(normTier, out tier))
            {
                Debug.LogWarning($"[UrpQualityAndAblationController] Unknown quality tier '{normTier}', falling back to 'balanced'.");
                normTier = "balanced";
                tier = m_QualityConfig.tiers["balanced"];
            }

            m_ActiveQualityTier = normTier;
            m_ActiveAblation = normAblation;
            m_ActiveTierData = tier;

            // 1. Activate Unity Quality Level & corresponding URP Pipeline Asset
            int qualityIdx = ResolveQualityLevelIndex(normTier);
            if (qualityIdx >= 0 && qualityIdx < QualitySettings.names.Length)
            {
                QualitySettings.SetQualityLevel(qualityIdx, true);
            }

            UniversalRenderPipelineAsset targetUrpAsset = ResolvePipelineAsset(normTier);
            if (targetUrpAsset != null)
            {
                QualitySettings.renderPipeline = targetUrpAsset;
                GraphicsSettings.defaultRenderPipeline = targetUrpAsset;
            }
            else
            {
                targetUrpAsset = GraphicsSettings.currentRenderPipeline as UniversalRenderPipelineAsset;
            }

            // Enforce baseline rules from Configs/benchmark_matrix.json & quality_tiers.json
            QualitySettings.vSyncCount = 0;
            QualitySettings.lodBias = tier.lod_bias;

            if (targetUrpAsset != null)
            {
                targetUrpAsset.renderScale = tier.render_scale; // Strictly 1.0 native for baseline
                targetUrpAsset.shadowDistance = tier.shadow_distance_m;
                targetUrpAsset.shadowCascadeCount = Mathf.Clamp(tier.shadow_cascades, 1, 4);
                targetUrpAsset.gpuResidentDrawerMode = tier.gpu_resident_drawer
                    ? GPUResidentDrawerMode.InstancedDrawing
                    : GPUResidentDrawerMode.Disabled;

                ApplyAntiAliasingAndUpscaler(targetUrpAsset, tier.anti_aliasing);
            }

            // 2. Configure adaptive rear-view mirror resolution & refresh rate
            if (mirrorController != null)
            {
                mirrorController.Configure(tier.mirror_resolution, tier.mirror_refresh_hz);
            }

            // 3. Determine effective feature toggles after applying ablation flag
            bool enableSsao = tier.ssao && normAblation != "no_ssao";
            bool enableSsr = tier.ssr && normAblation != "no_ssr";
            bool enableClearCoat = tier.clear_coat && normAblation != "no_clearcoat";
            bool enableProbes = normAblation != "no_probes";
            bool enableBakedGi = normAblation != "no_baked_gi";

            bool isOptimizedProfile = normTier == "optimized";
            if (raceGridManager != null)
            {
                raceGridManager.SetOptimizedBatching(isOptimizedProfile);
            }
            if (trackSectorOptimizer != null)
            {
                trackSectorOptimizer.SetKeepProbesWarm(isOptimizedProfile);
            }

            ApplyRendererFeatures(targetUrpAsset, ResolveRendererData(normTier), enableSsao, enableSsr);
            ApplyClearCoatState(enableClearCoat);
            ApplyReflectionProbesState(enableProbes);
            ApplyBakedGiState(enableBakedGi);

            m_LastSsaoActive = enableSsao;
            m_LastSsrActive = enableSsr && m_LastSsrFeaturePresent;
            m_LastClearCoatActive = enableClearCoat;
            m_LastProbesActive = enableProbes;
            m_LastBakedGiActive = enableBakedGi;

            Debug.Log($"[UrpQualityAndAblationController] Applied tier='{m_ActiveQualityTier}', ablation='{m_ActiveAblation}' " +
                      $"(SSAO={enableSsao}, SSR={m_LastSsrActive}[present={m_LastSsrFeaturePresent}], ClearCoat={enableClearCoat}, Probes={enableProbes}, BakedGI={enableBakedGi})");
        }

        public Dictionary<string, object> GetActivePipelineTelemetry()
        {
            UniversalRenderPipelineAsset activeUrp = GraphicsSettings.currentRenderPipeline as UniversalRenderPipelineAsset;
            Camera cam = cameraRigController != null ? cameraRigController.TargetCamera : Camera.main;
            UniversalAdditionalCameraData camData = cam != null ? cam.GetUniversalAdditionalCameraData() : null;
            return new Dictionary<string, object>
            {
                { "quality_tier", m_ActiveQualityTier },
                { "ablation", m_ActiveAblation },
                { "render_path", m_ActiveTierData != null ? m_ActiveTierData.render_path : "ForwardPlus" },
                { "render_scale", activeUrp != null ? activeUrp.renderScale : 1.0f },
                { "anti_aliasing_mode", camData != null ? camData.antialiasing.ToString() : "Unknown" },
                { "upscaling_filter", activeUrp != null ? activeUrp.upscalingFilter.ToString() : "Unknown" },
                { "srp_batcher_active", activeUrp != null && activeUrp.useSRPBatcher },
                { "use_material_property_block", raceGridManager != null && raceGridManager.useMaterialPropertyBlock },
                { "main_light_shadow_resolution", activeUrp != null ? activeUrp.mainLightShadowmapResolution : 0 },
                { "shadow_distance_m", activeUrp != null ? activeUrp.shadowDistance : 0f },
                { "shadow_cascades", activeUrp != null ? activeUrp.shadowCascadeCount : 0 },
                { "require_opaque_texture", activeUrp != null && activeUrp.supportsCameraOpaqueTexture },
                { "lod_bias", QualitySettings.lodBias },
                { "gpu_resident_drawer_active", activeUrp != null && activeUrp.gpuResidentDrawerMode == GPUResidentDrawerMode.InstancedDrawing },
                { "gpu_resident_drawer_occlusion_culling", activeUrp != null && activeUrp.gpuResidentDrawerEnableOcclusionCullingInCameras },
                { "ssao_active", m_LastSsaoActive },
                { "ssao_downsample", m_ActiveQualityTier == "optimized" },
                { "ssr_active", m_LastSsrActive },
                { "ssr_feature_supported_in_urp_version", m_LastSsrFeaturePresent },
                { "clear_coat_active", m_LastClearCoatActive },
                { "reflection_probes_active", m_LastProbesActive },
                { "baked_gi_active", m_LastBakedGiActive },
                { "mirror_resolution", mirrorController != null ? mirrorController.CurrentResolution : 0 },
                { "mirror_refresh_hz", mirrorController != null ? mirrorController.CurrentRefreshHz : 0 }
            };
        }

        private void ApplyAntiAliasingAndUpscaler(UniversalRenderPipelineAsset urpAsset, string aaSpec)
        {
            Camera cam = cameraRigController != null ? cameraRigController.TargetCamera : Camera.main;
            UniversalAdditionalCameraData camData = cam != null ? cam.GetUniversalAdditionalCameraData() : null;

            string spec = aaSpec ?? "TAA_Balanced";
            if (spec.StartsWith("SMAA", StringComparison.OrdinalIgnoreCase))
            {
                if (camData != null)
                {
                    camData.antialiasing = AntialiasingMode.SubpixelMorphologicalAntiAliasing;
                    camData.antialiasingQuality = AntialiasingQuality.Medium;
                }
                urpAsset.upscalingFilter = UpscalingFilterSelection.Auto;
            }
            else if (spec.StartsWith("STP", StringComparison.OrdinalIgnoreCase))
            {
                if (camData != null)
                {
                    camData.antialiasing = AntialiasingMode.TemporalAntiAliasing;
                    camData.antialiasingQuality = AntialiasingQuality.High;
                }
                if (Enum.TryParse("STP", true, out UpscalingFilterSelection stpFilter))
                {
                    urpAsset.upscalingFilter = stpFilter;
                }
                else
                {
                    urpAsset.upscalingFilter = UpscalingFilterSelection.Auto;
                }
            }
            else
            {
                // TAA_Balanced default
                if (camData != null)
                {
                    camData.antialiasing = AntialiasingMode.TemporalAntiAliasing;
                    camData.antialiasingQuality = AntialiasingQuality.Medium;
                }
                urpAsset.upscalingFilter = UpscalingFilterSelection.Auto;
            }
        }

        private void ApplyRendererFeatures(UniversalRenderPipelineAsset urpAsset, ScriptableRendererData explicitRenderer, bool enableSsao, bool enableSsr)
        {
            var rendererDatas = new List<ScriptableRendererData>();
            if (explicitRenderer != null)
            {
                rendererDatas.Add(explicitRenderer);
            }

            // Also inspect active URP asset's internal m_RendererDataList via reflection so runtime changes always hit the active renderer
            if (urpAsset != null)
            {
                FieldInfo field = typeof(UniversalRenderPipelineAsset).GetField("m_RendererDataList", BindingFlags.Instance | BindingFlags.NonPublic);
                if (field != null && field.GetValue(urpAsset) is ScriptableRendererData[] internalList)
                {
                    for (int i = 0; i < internalList.Length; i++)
                    {
                        if (internalList[i] != null && !rendererDatas.Contains(internalList[i]))
                        {
                            rendererDatas.Add(internalList[i]);
                        }
                    }
                }
            }

            bool foundSsrFeature = false;

            for (int r = 0; r < rendererDatas.Count; r++)
            {
                ScriptableRendererData rd = rendererDatas[r];
                if (rd == null || rd.rendererFeatures == null) continue;

                bool dirty = false;
                for (int f = 0; f < rd.rendererFeatures.Count; f++)
                {
                    ScriptableRendererFeature feature = rd.rendererFeatures[f];
                    if (feature == null) continue;
                    string typeName = feature.GetType().Name;

                    if (typeName.IndexOf("AmbientOcclusion", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        feature.SetActive(enableSsao);
                        dirty = true;
                    }
                    else if (typeName.IndexOf("ScreenSpaceReflection", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        foundSsrFeature = true;
                        feature.SetActive(enableSsr);
                        dirty = true;
                    }
                }

                if (dirty)
                {
                    rd.SetDirty();
                }
            }

            // Also toggle matching Volume components (Unity 6.1+ SSR / AO volume overrides) via reflection
            Volume globalVol = environmentController != null ? environmentController.globalVolume : FindFirstObjectByType<Volume>();
            if (globalVol != null && globalVol.profile != null && globalVol.profile.components != null)
            {
                for (int i = 0; i < globalVol.profile.components.Count; i++)
                {
                    VolumeComponent comp = globalVol.profile.components[i];
                    if (comp == null) continue;
                    string name = comp.GetType().Name;
                    if (name.IndexOf("AmbientOcclusion", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        comp.active = enableSsao;
                    }
                    else if (name.IndexOf("ScreenSpaceReflection", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        foundSsrFeature = true;
                        comp.active = enableSsr;
                    }
                }
            }

            m_LastSsrFeaturePresent = foundSsrFeature;
        }

        private void ApplyClearCoatState(bool enableClearCoat)
        {
            Shader.SetGlobalFloat(GlobalDisableClearCoatId, enableClearCoat ? 0.0f : 1.0f);

            if (raceGridManager == null) return;
            List<Material> paintMats = raceGridManager.CollectAllCarPaintMaterials();
            Shader standardLit = Shader.Find("Universal Render Pipeline/Lit");

            for (int i = 0; i < paintMats.Count; i++)
            {
                Material mat = paintMats[i];
                if (mat == null) continue;

                if (!m_OriginalCarPaintShaders.ContainsKey(mat))
                {
                    m_OriginalCarPaintShaders[mat] = mat.shader;
                }

                if (enableClearCoat)
                {
                    if (m_OriginalCarPaintShaders.TryGetValue(mat, out Shader orig) && orig != null && mat.shader != orig)
                    {
                        mat.shader = orig;
                    }
                    mat.EnableKeyword("_CLEARCOAT");
                }
                else
                {
                    // Contract ablation_matrix.json: "Switch car paint from Clear Coat ComplexLit to standard Lit"
                    mat.DisableKeyword("_CLEARCOAT");
                    if (standardLit != null && mat.shader != standardLit)
                    {
                        mat.shader = standardLit;
                    }
                }
            }
        }

        private void ApplyReflectionProbesState(bool enableProbes)
        {
            if (trackSectorOptimizer != null)
            {
                trackSectorOptimizer.SetProbesExternallyDisabled(!enableProbes);
            }

            ReflectionProbe[] allProbes = FindObjectsByType<ReflectionProbe>(FindObjectsInactive.Include, FindObjectsSortMode.None);
            for (int i = 0; i < allProbes.Length; i++)
            {
                if (allProbes[i] != null)
                {
                    allProbes[i].enabled = enableProbes;
                }
            }
        }

        private void ApplyBakedGiState(bool enableBakedGi)
        {
            Shader.SetGlobalFloat(GlobalDisableBakedGiId, enableBakedGi ? 0.0f : 1.0f);

            if (enableBakedGi)
            {
                if (m_OriginalLightmaps != null && m_OriginalLightmaps.Length > 0)
                {
                    LightmapSettings.lightmaps = m_OriginalLightmaps;
                }
                if (m_OriginalLightProbes != null)
                {
                    LightmapSettings.lightProbes = m_OriginalLightProbes;
                }
                if (environmentController != null)
                {
                    environmentController.SetIndirectAmbientScale(1.0f);
                }
            }
            else
            {
                LightmapSettings.lightmaps = Array.Empty<LightmapData>();
                LightmapSettings.lightProbes = null;
                Shader.DisableKeyword("LIGHTMAP_ON");
                Shader.DisableKeyword("PROBE_VOLUMES_L1");
                Shader.DisableKeyword("PROBE_VOLUMES_L2");
                if (environmentController != null)
                {
                    environmentController.SetIndirectAmbientScale(0.15f);
                }
            }
        }

        private int ResolveQualityLevelIndex(string normTier)
        {
            string[] names = QualitySettings.names;
            for (int i = 0; i < names.Length; i++)
            {
                if (string.Equals(names[i], normTier, StringComparison.OrdinalIgnoreCase))
                {
                    return i;
                }
            }
            switch (normTier)
            {
                case "performance": return 0;
                case "balanced": return 1;
                case "optimized": return 1;
                case "quality": return 2;
                case "ultra": return 3;
                default: return 1;
            }
        }

        private UniversalRenderPipelineAsset ResolvePipelineAsset(string normTier)
        {
            switch (normTier)
            {
                case "performance": return urpPerformanceAsset;
                case "balanced": return urpBalancedAsset;
                case "optimized": return urpOptimizedAsset != null ? urpOptimizedAsset : urpBalancedAsset;
                case "quality": return urpQualityAsset;
                case "ultra": return urpUltraAsset;
                default: return urpBalancedAsset;
            }
        }

        private ScriptableRendererData ResolveRendererData(string normTier)
        {
            switch (normTier)
            {
                case "performance": return rendererPerformance;
                case "balanced": return rendererBalanced;
                case "optimized": return rendererOptimized != null ? rendererOptimized : rendererBalanced;
                case "quality": return rendererQuality;
                case "ultra": return rendererUltra;
                default: return rendererBalanced;
            }
        }
    }
}
