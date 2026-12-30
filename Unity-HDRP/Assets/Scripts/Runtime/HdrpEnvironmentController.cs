using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Drives Unity 6 HDRP Volume environment & physical lighting for all 4 locked weather presets:
    /// sunny_noon, sunset_dusk, overcast_wet, night_race (Configs/weather_presets.json).
    /// Controls PhysicallyBasedSky, HDRISky, VolumetricClouds, Fog, Exposure (Fixed EV100),
    /// Tonemapping (ACES), Bloom, Sun Lux, Night Floodlight Lumens, Pit Area Lights, and PlanarReflectionProbe.
    /// </summary>
    public sealed class HdrpEnvironmentController : MonoBehaviour
    {
        [Header("HDRP Volume & Sky")]
        public Volume globalVolume;
        public Cubemap skyCubemapSunnyNoon;
        public Cubemap skyCubemapSunsetDusk;
        public Cubemap skyCubemapOvercastWet;
        public Cubemap skyCubemapNightRace;
        public bool preferHdriSkyWhenCubemapBound = false;

        [Header("Physical Lights")]
        public Light sunLight;
        public List<Light> nightFloodlights = new List<Light>();
        public List<Light> pitAreaLights = new List<Light>();

        [Header("Reflection Probes")]
        public PlanarReflectionProbe mainStraightPlanarProbe;
        public List<ReflectionProbe> trackReflectionProbes = new List<ReflectionProbe>();

        [Header("Material Sync")]
        public HdrpAsphaltMaterialController asphaltController;

        private Dictionary<string, WeatherPresetData> _presets;
        private WeatherPresetData _activePreset;
        private VolumeProfile _runtimeProfile;

        private VisualEnvironment _visualEnv;
        private PhysicallyBasedSky _pbsSky;
        private HDRISky _hdriSky;
        private VolumetricClouds _volClouds;
        private Fog _fog;
        private Exposure _exposure;
        private Tonemapping _tonemapping;
        private Bloom _bloom;

        private bool _volumetricFogAllowedByTier = true;
        private bool _volumetricCloudsAllowedByTier = true;
        private bool _planarReflectionAllowedByTier = true;
        private bool _probesAllowedByAblation = true;

        private static readonly int SunDirShaderId = Shader.PropertyToID("_FormulaSunDirectionWS");
        private static readonly int SunColorIntensityShaderId = Shader.PropertyToID("_FormulaSunColorIntensity");
        private static readonly int AmbientColorShaderId = Shader.PropertyToID("_FormulaAmbientColor");
        private static readonly int FogColorDensityShaderId = Shader.PropertyToID("_FormulaFogColorDensity");

        public WeatherPresetData ActivePreset => _activePreset;
        public VolumeProfile RuntimeProfile => _runtimeProfile;

        public void Initialize(Dictionary<string, WeatherPresetData> presets)
        {
            _presets = presets ?? BenchmarkConfigLoader.LoadWeatherPresets();
            EnsureSceneReferences();
            EnsureVolumeComponents();
        }

        public void EnsureSceneReferences()
        {
            if (globalVolume == null)
            {
                globalVolume = FindFirstObjectByType<Volume>();
                if (globalVolume == null)
                {
                    var volGo = new GameObject("HDRP_GlobalVolume");
                    globalVolume = volGo.AddComponent<Volume>();
                    globalVolume.isGlobal = true;
                    globalVolume.priority = 10f;
                }
            }

            if (sunLight == null)
            {
                var lights = FindObjectsByType<Light>(FindObjectsInactive.Include, FindObjectsSortMode.None);
                for (int i = 0; i < lights.Length; i++)
                {
                    if (lights[i].type == LightType.Directional)
                    {
                        sunLight = lights[i];
                        break;
                    }
                }
            }

            if (nightFloodlights.Count == 0)
            {
                var lights = FindObjectsByType<Light>(FindObjectsInactive.Include, FindObjectsSortMode.None);
                for (int i = 0; i < lights.Length; i++)
                {
                    if (lights[i].type == LightType.Spot &&
                        (lights[i].CompareTag("TrackFloodlight") || lights[i].name.Contains("Floodlight")))
                    {
                        nightFloodlights.Add(lights[i]);
                    }
                }
            }

            if (pitAreaLights.Count == 0)
            {
                var lights = FindObjectsByType<Light>(FindObjectsInactive.Include, FindObjectsSortMode.None);
                for (int i = 0; i < lights.Length; i++)
                {
                    if (lights[i].type == LightType.Rectangle && lights[i].name.Contains("PitAreaLight"))
                    {
                        pitAreaLights.Add(lights[i]);
                    }
                }
            }

            if (mainStraightPlanarProbe == null)
            {
                mainStraightPlanarProbe = FindFirstObjectByType<PlanarReflectionProbe>();
            }

            if (trackReflectionProbes.Count == 0)
            {
                var probes = FindObjectsByType<ReflectionProbe>(FindObjectsInactive.Include, FindObjectsSortMode.None);
                trackReflectionProbes.AddRange(probes);
            }

            if (asphaltController == null)
            {
                asphaltController = FindFirstObjectByType<HdrpAsphaltMaterialController>();
            }
        }

        private void EnsureVolumeComponents()
        {
            if (globalVolume == null)
            {
                return;
            }

            // Use .profile so runtime overrides clone cleanly without mutating disk assets
            if (globalVolume.sharedProfile == null)
            {
                globalVolume.profile = ScriptableObject.CreateInstance<VolumeProfile>();
            }

            _runtimeProfile = globalVolume.profile;

            _visualEnv = GetOrAdd<VisualEnvironment>(_runtimeProfile);
            _pbsSky = GetOrAdd<PhysicallyBasedSky>(_runtimeProfile);
            _hdriSky = GetOrAdd<HDRISky>(_runtimeProfile);
            _volClouds = GetOrAdd<VolumetricClouds>(_runtimeProfile);
            _fog = GetOrAdd<Fog>(_runtimeProfile);
            _exposure = GetOrAdd<Exposure>(_runtimeProfile);
            _tonemapping = GetOrAdd<Tonemapping>(_runtimeProfile);
            _bloom = GetOrAdd<Bloom>(_runtimeProfile);
        }

        public void SetTierFeatureGates(bool allowVolumetricFog, bool allowVolumetricClouds, bool allowPlanarReflection, bool allowProbes)
        {
            _volumetricFogAllowedByTier = allowVolumetricFog;
            _volumetricCloudsAllowedByTier = allowVolumetricClouds;
            _planarReflectionAllowedByTier = allowPlanarReflection;
            _probesAllowedByAblation = allowProbes;

            if (_activePreset != null)
            {
                ApplyWeatherPreset(_activePreset.id);
            }
        }

        public void ApplyWeatherPreset(string weatherId)
        {
            _presets ??= BenchmarkConfigLoader.LoadWeatherPresets();
            EnsureSceneReferences();
            EnsureVolumeComponents();

            string key = string.IsNullOrWhiteSpace(weatherId) ? "sunny_noon" : weatherId.Trim();
            if (!_presets.TryGetValue(key, out WeatherPresetData preset))
            {
                Debug.LogWarning($"[HdrpEnvironmentController] Unknown weather '{key}', falling back to 'sunny_noon'.");
                preset = _presets["sunny_noon"];
            }

            _activePreset = preset;

            ApplySunLight(preset);
            ApplySkyAndClouds(preset);
            ApplyFog(preset);
            ApplyExposureAndPost(preset);
            ApplyCircuitLights(preset);
            ApplyWetnessAndReflections(preset);
            UpdateCustomShaderLightingGlobals(preset);
        }

        private void ApplySunLight(WeatherPresetData preset)
        {
            if (sunLight == null)
            {
                return;
            }

            sunLight.type = LightType.Directional;
            // The contract gives the bearing to the light. Unity forward is the ray direction.
            bool daylight = preset.sunElevationDeg > 1.0f;
            float elevation = daylight ? preset.sunElevationDeg : Mathf.Atan2(0.44f, 0.9f) * Mathf.Rad2Deg;
            sunLight.transform.rotation = Quaternion.Euler(elevation, preset.sunAzimuthDeg + 180.0f, 0.0f);

            // Preset RGB already encodes the temperature, as in the URP path.
            sunLight.useColorTemperature = false;
            sunLight.color = preset.sunColorRgb;

            // Unity 6 official physical LightUnit API (replaces deprecated HDAdditionalLightData.SetIntensity)
            SetLightPhysicalIntensity(sunLight, preset.sunIntensityLux, LightUnit.Lux);
            sunLight.shadows = daylight ? LightShadows.Soft : LightShadows.None;
        }

        private void ApplySkyAndClouds(WeatherPresetData preset)
        {
            if (_visualEnv == null)
            {
                return;
            }

            Cubemap cubemap = ResolveSkyCubemap(preset.id);
            bool useHdri = preferHdriSkyWhenCubemapBound && cubemap != null;

            _visualEnv.skyType.overrideState = true;
            _visualEnv.skyType.value = useHdri ? (int)SkyType.HDRI : (int)SkyType.PhysicallyBased;

            if (_pbsSky != null)
            {
                _pbsSky.active = true;
                _pbsSky.skyIntensityMode.overrideState = true;
                _pbsSky.skyIntensityMode.value = SkyIntensityMode.Multiplier;
                _pbsSky.multiplier.overrideState = true;
                _pbsSky.multiplier.value = Mathf.Max(0.15f, preset.skyIntensityMultiplier * 2.2f);
            }

            if (_hdriSky != null)
            {
                _hdriSky.active = useHdri;
                if (cubemap != null)
                {
                    _hdriSky.hdriSky.overrideState = true;
                    _hdriSky.hdriSky.value = cubemap;
                }

                // Calibrate HDRI sky in physical Lux so sky and IBL match Fixed EV100 sunlight exposure
                float targetSkyLux = preset.trackLightsOn
                    ? 120.0f
                    : (preset.id == "sunset_dusk" ? 8500.0f : (preset.id == "overcast_wet" ? 14000.0f : 26000.0f));
                _hdriSky.skyIntensityMode.overrideState = true;
                _hdriSky.skyIntensityMode.value = SkyIntensityMode.Lux;
                _hdriSky.desiredLuxValue.overrideState = true;
                _hdriSky.desiredLuxValue.value = targetSkyLux;
            }

            if (_volClouds != null)
            {
                bool enableClouds = _volumetricCloudsAllowedByTier && preset.cloudCoverage > 0.05f;
                _volClouds.active = true;
                _volClouds.enable.overrideState = true;
                _volClouds.enable.value = enableClouds;

                if (preset.cloudCoverage >= 0.75f)
                {
                    _volClouds.cloudPreset = VolumetricClouds.CloudPresets.Overcast;
                }
                else if (preset.cloudCoverage >= 0.38f)
                {
                    _volClouds.cloudPreset = VolumetricClouds.CloudPresets.Cloudy;
                }
                else
                {
                    _volClouds.cloudPreset = VolumetricClouds.CloudPresets.Sparse;
                }

                _volClouds.densityMultiplier.overrideState = true;
                _volClouds.densityMultiplier.value = Mathf.Clamp(preset.cloudCoverage * 0.75f, 0.15f, 0.95f);
            }
        }

        private void ApplyFog(WeatherPresetData preset)
        {
            if (_fog == null)
            {
                return;
            }

            _fog.active = true;
            _fog.enabled.overrideState = true;
            _fog.enabled.value = preset.fogEnabled;

            // Convert Beer-Lambert fog density (1/m) into HDRP mean free path (m)
            float mfp = Mathf.Clamp(1.0f / Mathf.Max(preset.fogDensity, 0.00005f), 25.0f, 8000.0f);
            _fog.meanFreePath.overrideState = true;
            _fog.meanFreePath.value = mfp;

            _fog.baseHeight.overrideState = true;
            _fog.baseHeight.value = 0.0f;
            _fog.maximumHeight.overrideState = true;
            _fog.maximumHeight.value = 180.0f;
            _fog.maxFogDistance.overrideState = true;
            _fog.maxFogDistance.value = 2400.0f;

            _fog.colorMode.overrideState = true;
            _fog.colorMode.value = FogColorMode.ConstantColor;
            _fog.color.overrideState = true;
            _fog.color.value = preset.fogColorRgb;
            _fog.albedo.overrideState = true;
            _fog.albedo.value = preset.fogColorRgb;

            _fog.enableVolumetricFog.overrideState = true;
            _fog.enableVolumetricFog.value = preset.fogEnabled && _volumetricFogAllowedByTier;
        }

        private void ApplyExposureAndPost(WeatherPresetData preset)
        {
            if (_exposure != null)
            {
                _exposure.active = true;
                // Fixed physical EV100 calibrated to HDRP 17 physical sky + Lux sun (prevents underexposure & pumping)
                _exposure.mode.overrideState = true;
                _exposure.mode.value = ExposureMode.Fixed;
                _exposure.fixedExposure.overrideState = true;
                _exposure.fixedExposure.value = preset.exposureEv100 - 1.35f;
            }

            if (_tonemapping != null)
            {
                _tonemapping.active = true;
                _tonemapping.mode.overrideState = true;
                _tonemapping.mode.value = TonemappingMode.ACES;
            }

            if (_bloom != null)
            {
                _bloom.active = true;
                _bloom.threshold.overrideState = true;
                _bloom.threshold.value = preset.trackLightsOn ? 0.85f : 1.0f;
                _bloom.intensity.overrideState = true;
                _bloom.intensity.value = preset.trackLightsOn ? 0.28f : 0.16f;
            }
        }

        private void ApplyCircuitLights(WeatherPresetData preset)
        {
            bool lightsOn = preset.trackLightsOn;
            for (int i = 0; i < nightFloodlights.Count; i++)
            {
                Light fl = nightFloodlights[i];
                if (fl == null) continue;

                fl.enabled = lightsOn;
                if (lightsOn)
                {
                    fl.type = LightType.Spot;
                    fl.useColorTemperature = true;
                    fl.colorTemperature = Mathf.Clamp(preset.floodlightColorKelvin, 2000f, 12000f);
                    fl.color = Color.white;
                    fl.range = Mathf.Max(preset.floodlightRangeM, 85.0f);
                    fl.spotAngle = Mathf.Max(preset.floodlightSpotAngleDeg, 94.0f);
                    SetLightPhysicalIntensity(fl, preset.floodlightIntensityLumen * 6.0f, LightUnit.Lumen);
                }
            }

            // Pit lane area lights activate in dusk & night presets
            bool pitLightsOn = lightsOn || preset.id.Equals("sunset_dusk", StringComparison.OrdinalIgnoreCase);
            float pitLumens = lightsOn ? 48000.0f : 16000.0f;
            for (int i = 0; i < pitAreaLights.Count; i++)
            {
                Light area = pitAreaLights[i];
                if (area == null) continue;

                area.enabled = pitLightsOn;
                if (pitLightsOn)
                {
                    area.type = LightType.Rectangle;
                    area.useColorTemperature = true;
                    area.colorTemperature = 5200.0f;
                    area.color = Color.white;
                    area.range = 32.0f;
                    SetLightPhysicalIntensity(area, pitLumens, LightUnit.Lumen);
                }
            }
        }

        private void ApplyWetnessAndReflections(WeatherPresetData preset)
        {
            if (asphaltController != null)
            {
                asphaltController.ApplyWetnessAndPuddles(preset.wetness, preset.puddleLevel);
            }
            else
            {
                Shader.SetGlobalFloat("_GlobalWetness", preset.wetness);
                Shader.SetGlobalFloat("_GlobalPuddleLevel", preset.puddleLevel);
            }

            // Planar reflection probe excels on wet track & night floodlit straight
            if (mainStraightPlanarProbe != null)
            {
                bool enablePlanar = _probesAllowedByAblation && _planarReflectionAllowedByTier;
                mainStraightPlanarProbe.enabled = enablePlanar;
                if (enablePlanar)
                {
                    mainStraightPlanarProbe.RequestRenderNextUpdate();
                }
            }

            for (int i = 0; i < trackReflectionProbes.Count; i++)
            {
                ReflectionProbe rp = trackReflectionProbes[i];
                if (rp == null) continue;
                rp.enabled = _probesAllowedByAblation;
                if (_probesAllowedByAblation && rp.TryGetComponent<HDAdditionalReflectionData>(out var hdRefl))
                {
                    hdRefl.RequestRenderNextUpdate();
                }
            }
        }

        private void UpdateCustomShaderLightingGlobals(WeatherPresetData preset)
        {
            Vector3 sunDirToLight = sunLight != null ? -sunLight.transform.forward : Vector3.up;
            // Calibrated display-linear scale matching HDRP Fixed EV100 so custom FormulaAsphaltHDRP blends seamlessly
            float directWeight = preset.trackLightsOn
                ? 0.08f
                : (preset.id == "sunset_dusk" ? 0.85f : (preset.id == "overcast_wet" ? 0.55f : 1.45f));
            float ambScale = preset.trackLightsOn
                ? 0.14f
                : (preset.id == "sunset_dusk" ? 0.34f : (preset.id == "overcast_wet" ? 0.52f : 0.42f));

            Shader.SetGlobalVector(SunDirShaderId, new Vector4(sunDirToLight.x, sunDirToLight.y, sunDirToLight.z, 0.0f));
            Shader.SetGlobalVector(SunColorIntensityShaderId, new Vector4(
                preset.sunColorRgb.r, preset.sunColorRgb.g, preset.sunColorRgb.b, directWeight));
            Shader.SetGlobalVector(AmbientColorShaderId, new Vector4(
                preset.ambientColorRgb.r * ambScale, preset.ambientColorRgb.g * ambScale, preset.ambientColorRgb.b * ambScale, preset.skyIntensityMultiplier));
            Shader.SetGlobalVector(FogColorDensityShaderId, new Vector4(
                preset.fogColorRgb.r * ambScale, preset.fogColorRgb.g * ambScale, preset.fogColorRgb.b * ambScale, preset.fogEnabled ? preset.fogDensity : 0.0f));
        }

        private Cubemap ResolveSkyCubemap(string weatherId)
        {
            if (string.IsNullOrEmpty(weatherId)) return skyCubemapSunnyNoon;
            if (weatherId.Equals("sunset_dusk", StringComparison.OrdinalIgnoreCase)) return skyCubemapSunsetDusk;
            if (weatherId.Equals("overcast_wet", StringComparison.OrdinalIgnoreCase)) return skyCubemapOvercastWet;
            if (weatherId.Equals("night_race", StringComparison.OrdinalIgnoreCase)) return skyCubemapNightRace;
            return skyCubemapSunnyNoon;
        }

        public static void SetLightPhysicalIntensity(Light targetLight, float value, LightUnit unit)
        {
            if (targetLight == null)
            {
                return;
            }

            LightUnit nativeUnit = LightUnitUtils.GetNativeLightUnit(targetLight.type);
            targetLight.intensity = LightUnitUtils.ConvertIntensity(targetLight, value, unit, nativeUnit);
            targetLight.lightUnit = unit;
        }

        private static T GetOrAdd<T>(VolumeProfile profile) where T : VolumeComponent
        {
            if (!profile.TryGet(out T comp))
            {
                comp = profile.Add<T>(true);
            }

            return comp;
        }
    }
}
