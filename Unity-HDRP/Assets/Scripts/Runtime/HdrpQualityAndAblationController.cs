using System;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Enforces all 4 HDRP Quality Tiers (Configs/quality_tiers.json -> unity_hdrp) and
    /// all 8 HDRP Ablation Cases (Configs/ablation_matrix.json -> unity_hdrp):
    ///   none, no_ssr, no_ssgi, no_ssao, no_vol_fog, no_vol_clouds, no_probes, no_clearcoat.
    /// Applies changes to BOTH HDRP Volume components and camera FrameSettings so disabled GPU passes
    /// are genuinely skipped rather than merely zero-weighted.
    /// </summary>
    public sealed class HdrpQualityAndAblationController : MonoBehaviour
    {
        [Header("Scene References")]
        public CameraRigController cameraRig;
        public HdrpEnvironmentController environmentController;
        public RaceGridManager raceGridManager;
        public AdaptiveMirrorController mirrorController;
        public TrackSectorOptimizer sectorOptimizer;

        private Dictionary<string, HdrpQualityTierData> _tiers;
        private HdrpQualityTierData _activeTier;
        private string _activeAblation = "none";

        private ScreenSpaceReflection _ssr;
        private GlobalIllumination _ssgi;
        private ScreenSpaceAmbientOcclusion _ssao;
        private ContactShadows _contactShadows;
        private HDShadowSettings _shadowSettings;

        public HdrpQualityTierData ActiveTier => _activeTier;
        public string ActiveAblation => _activeAblation;
        public bool IsRayTracingActuallyActive { get; private set; }

        public void Initialize(Dictionary<string, HdrpQualityTierData> tiers)
        {
            _tiers = tiers ?? BenchmarkConfigLoader.LoadQualityTiers();
            if (cameraRig == null) cameraRig = FindFirstObjectByType<CameraRigController>();
            if (environmentController == null) environmentController = FindFirstObjectByType<HdrpEnvironmentController>();
            if (raceGridManager == null) raceGridManager = FindFirstObjectByType<RaceGridManager>();
            if (mirrorController == null) mirrorController = FindFirstObjectByType<AdaptiveMirrorController>();
            if (sectorOptimizer == null) sectorOptimizer = FindFirstObjectByType<TrackSectorOptimizer>();
        }

        public void ApplyTierAndAblation(string qualityTierId, string ablationFlag)
        {
            _tiers ??= BenchmarkConfigLoader.LoadQualityTiers();

            string tierKey = string.IsNullOrWhiteSpace(qualityTierId) ? "balanced" : qualityTierId.Trim();
            if (!_tiers.TryGetValue(tierKey, out HdrpQualityTierData tier))
            {
                Debug.LogWarning($"[HdrpQualityAndAblationController] Unknown tier '{tierKey}', falling back to 'balanced'.");
                tier = _tiers["balanced"];
            }

            _activeTier = tier;
            _activeAblation = string.IsNullOrWhiteSpace(ablationFlag) ? "none" : ablationFlag.Trim().ToLowerInvariant();

            // 1. Switch Unity Quality Level (maps 0=Performance, 1=Balanced, 2=Quality, 3=Ultra)
            int qualityIdx = ResolveQualityLevelIndex(tier.id);
            if (qualityIdx >= 0 && qualityIdx < QualitySettings.names.Length)
            {
                QualitySettings.SetQualityLevel(qualityIdx, true);
            }

            // Enforce locked benchmark rules after quality switch
            QualitySettings.vSyncCount = 0;
            QualitySettings.lodBias = tier.lodBias;

            // 2. Compute effective feature booleans after applying ablation flags
            bool ssrOn = tier.ssr && _activeAblation != "no_ssr";
            bool ssgiOn = tier.ssgi && _activeAblation != "no_ssgi";
            bool ssaoOn = tier.ssao && _activeAblation != "no_ssao";
            bool volFogOn = tier.volumetricFog && _activeAblation != "no_vol_fog";
            bool volCloudsOn = tier.volumetricClouds && _activeAblation != "no_vol_clouds";
            bool probesOn = _activeAblation != "no_probes";
            bool planarOn = tier.planarReflection && probesOn;
            bool clearCoatOn = tier.clearCoat && _activeAblation != "no_clearcoat";
            bool contactShadowsOn = tier.contactShadows;

            // Guard optional DXR hardware ray tracing safely for Ultra tier
            bool wantRayTracing = tier.rayTracing && SystemInfo.supportsRayTracing;
            IsRayTracingActuallyActive = wantRayTracing && (ssrOn || ssgiOn);
            if (tier.rayTracing && !SystemInfo.supportsRayTracing)
            {
                Debug.LogWarning("[HdrpQualityAndAblationController] Ultra tier requested DXR Ray Tracing, but current graphics device/API does not report supportsRayTracing=true; falling back to HDRP SSGI/SSR raster high.");
            }

            // 3. Configure HDRP Volume overrides
            if (environmentController != null && environmentController.RuntimeProfile != null)
            {
                VolumeProfile profile = environmentController.RuntimeProfile;
                ConfigureVolumeFeatures(
                    profile,
                    tier,
                    ssrOn,
                    ssgiOn,
                    ssaoOn,
                    contactShadowsOn,
                    wantRayTracing);

                environmentController.SetTierFeatureGates(volFogOn, volCloudsOn, planarOn, probesOn);
            }

            // 4. Configure Sun light shadow resolution & contact shadow scalable override
            if (environmentController != null && environmentController.sunLight != null)
            {
                if (environmentController.sunLight.TryGetComponent<HDAdditionalLightData>(out var hdSun))
                {
                    hdSun.SetShadowResolution(tier.shadowResolution);
                    hdSun.useContactShadow.useOverride = true;
                    hdSun.useContactShadow.@override = contactShadowsOn;
                }
            }

            // 5. Configure Camera AA & FrameSettings pass overrides (ensures GPU passes truly skip when ablated)
            if (cameraRig != null)
            {
                cameraRig.ConfigureAntiAliasing(tier.antiAliasing);
                ApplyCameraFrameSettings(
                    cameraRig.hdCameraData,
                    ssrOn,
                    ssgiOn,
                    ssaoOn,
                    volFogOn,
                    volCloudsOn,
                    contactShadowsOn,
                    probesOn,
                    planarOn,
                    IsRayTracingActuallyActive);
            }

            // 6. Configure Car Paint Clear Coat (both per-car MPB and shared material keyword)
            if (raceGridManager != null)
            {
                raceGridManager.SetAllCarsClearCoat(clearCoatOn);
                var sharedPaintMats = raceGridManager.CollectSharedCarPaintMaterials();
                FormulaCarController.SetGlobalClearCoatOnMaterials(sharedPaintMats, clearCoatOn);
            }

            // 7. Configure Mirror Resolution & Refresh Rate
            if (mirrorController != null)
            {
                mirrorController.ConfigureTier(tier.mirrorResolution, tier.mirrorRefreshHz);
            }

            // 8. Sync TrackSectorOptimizer global gates
            if (sectorOptimizer != null)
            {
                bool nightLights = environmentController != null &&
                                   environmentController.ActivePreset != null &&
                                   environmentController.ActivePreset.trackLightsOn;
                sectorOptimizer.ConfigureGlobalGates(probesOn, planarOn, nightLights);
            }

            Debug.Log(
                $"[HdrpQualityAndAblationController] Applied tier='{tier.id}', ablation='{_activeAblation}' | " +
                $"SSR={ssrOn} SSGI={ssgiOn} SSAO={ssaoOn} VolFog={volFogOn} VolClouds={volCloudsOn} " +
                $"Probes={probesOn} Planar={planarOn} ClearCoat={clearCoatOn} ContactShadows={contactShadowsOn} " +
                $"DXR={IsRayTracingActuallyActive} Shadow={tier.shadowResolution}x{tier.shadowCascades}@{tier.shadowDistanceM}m " +
                $"Mirror={tier.mirrorResolution}@{tier.mirrorRefreshHz}Hz");
        }

        private void ConfigureVolumeFeatures(
            VolumeProfile profile,
            HdrpQualityTierData tier,
            bool ssrOn,
            bool ssgiOn,
            bool ssaoOn,
            bool contactShadowsOn,
            bool rayTracingOn)
        {
            // Screen Space Reflection (+ optional guarded DXR Ray Traced Reflection on Ultra)
            _ssr = GetOrAdd<ScreenSpaceReflection>(profile);
            _ssr.active = true;
            _ssr.enabled.overrideState = true;
            _ssr.enabled.value = ssrOn;
            _ssr.reflectSky.overrideState = true;
            _ssr.reflectSky.value = true;
            TryConfigureRayTracingMode(_ssr, rayTracingOn && ssrOn);

            // Global Illumination: SSGI (+ optional guarded DXR RTGI on Ultra)
            _ssgi = GetOrAdd<GlobalIllumination>(profile);
            _ssgi.active = true;
            _ssgi.enable.overrideState = true;
            _ssgi.enable.value = ssgiOn;
            TryConfigureRayTracingMode(_ssgi, rayTracingOn && ssgiOn);

            // Screen Space Ambient Occlusion (+ optional guarded DXR RTAO on Ultra)
            _ssao = GetOrAdd<ScreenSpaceAmbientOcclusion>(profile);
            _ssao.active = true;
            _ssao.intensity.overrideState = true;
            _ssao.intensity.value = ssaoOn ? 0.65f : 0.0f;
            _ssao.radius.overrideState = true;
            _ssao.radius.value = 1.6f;
            TryConfigureRayTracingMode(_ssao, rayTracingOn && ssaoOn);

            // Contact Shadows (crucial for Formula tire-to-asphalt grounding)
            _contactShadows = GetOrAdd<ContactShadows>(profile);
            _contactShadows.active = true;
            _contactShadows.enable.overrideState = true;
            _contactShadows.enable.value = contactShadowsOn;
            _contactShadows.length.overrideState = true;
            _contactShadows.length.value = 0.22f;
            _contactShadows.maxDistance.overrideState = true;
            _contactShadows.maxDistance.value = 65.0f;

            // Shadow Distance & Cascade Count
            _shadowSettings = GetOrAdd<HDShadowSettings>(profile);
            _shadowSettings.active = true;
            _shadowSettings.maxShadowDistance.overrideState = true;
            _shadowSettings.maxShadowDistance.value = tier.shadowDistanceM;
            _shadowSettings.cascadeShadowSplitCount.overrideState = true;
            _shadowSettings.cascadeShadowSplitCount.value = Mathf.Clamp(tier.shadowCascades, 1, 4);
        }

        private static void ApplyCameraFrameSettings(
            HDAdditionalCameraData hdCam,
            bool ssrOn,
            bool ssgiOn,
            bool ssaoOn,
            bool volFogOn,
            bool volCloudsOn,
            bool contactShadowsOn,
            bool probesOn,
            bool planarOn,
            bool rayTracingOn)
        {
            if (hdCam == null)
            {
                return;
            }

            hdCam.customRenderingSettings = true;
            var fs = hdCam.renderingPathCustomFrameSettings;
            var mask = hdCam.renderingPathCustomFrameSettingsOverrideMask;

            SetFrameSetting(ref fs, ref mask, FrameSettingsField.SSR, ssrOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.SSGI, ssgiOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.SSAO, ssaoOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.Volumetrics, volFogOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.VolumetricClouds, volCloudsOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.ContactShadows, contactShadowsOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.ReflectionProbe, probesOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.PlanarProbe, planarOn);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.Decals, true);
            SetFrameSetting(ref fs, ref mask, FrameSettingsField.RayTracing, rayTracingOn);

            hdCam.renderingPathCustomFrameSettings = fs;
            hdCam.renderingPathCustomFrameSettingsOverrideMask = mask;
        }

        private static void SetFrameSetting(
            ref FrameSettings fs,
            ref FrameSettingsOverrideMask mask,
            FrameSettingsField field,
            bool enabled)
        {
            mask.mask[(uint)field] = true;
            fs.SetEnabled(field, enabled);
        }

        private static int ResolveQualityLevelIndex(string tierId)
        {
            if (tierId.Equals("performance", StringComparison.OrdinalIgnoreCase)) return 0;
            if (tierId.Equals("balanced", StringComparison.OrdinalIgnoreCase)) return 1;
            if (tierId.Equals("quality", StringComparison.OrdinalIgnoreCase)) return 2;
            if (tierId.Equals("ultra", StringComparison.OrdinalIgnoreCase)) return 3;
            return 1;
        }

        private static T GetOrAdd<T>(VolumeProfile profile) where T : VolumeComponent
        {
            if (!profile.TryGet(out T comp))
            {
                comp = profile.Add<T>(true);
            }

            return comp;
        }

        /// <summary>
        /// Safely toggles optional DXR ray tracing parameters across HDRP 17.x minor versions
        /// (supports both BoolParameter 'rayTracing' and RayCastingModeParameter 'tracing').
        /// </summary>
        private static void TryConfigureRayTracingMode(VolumeComponent component, bool enableRayTracing)
        {
            if (component == null)
            {
                return;
            }

            Type type = component.GetType();
            const BindingFlags flags = BindingFlags.Instance | BindingFlags.Public;

            FieldInfo rtBoolField = type.GetField("rayTracing", flags);
            if (rtBoolField != null && rtBoolField.GetValue(component) is BoolParameter boolParam)
            {
                boolParam.overrideState = true;
                boolParam.value = enableRayTracing;
            }

            FieldInfo tracingField = type.GetField("tracing", flags);
            if (tracingField != null)
            {
                object paramObj = tracingField.GetValue(component);
                if (paramObj is VolumeParameter volParam)
                {
                    volParam.overrideState = true;
                    PropertyInfo valProp = paramObj.GetType().GetProperty("value", flags);
                    if (valProp != null && valProp.PropertyType.IsEnum)
                    {
                        string enumName = enableRayTracing ? "RayTracing" : "RayMarching";
                        try
                        {
                            object enumVal = Enum.Parse(valProp.PropertyType, enumName, true);
                            valProp.SetValue(paramObj, enumVal);
                        }
                        catch (ArgumentException)
                        {
                            // Ignore if enum variant differs on future HDRP versions
                        }
                    }
                }
            }
        }
    }
}
