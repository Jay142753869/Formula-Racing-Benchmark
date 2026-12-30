using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Applies all 4 contract weather presets from Configs/weather_presets.json
    /// (sunny_noon, sunset_dusk, overcast_wet, night_race): directional light, HDRI skybox swap,
    /// fog, Global Volume (ACES Filmic + fixed Post Exposure + Bloom), Forward+ track floodlights,
    /// and global asphalt/car shader uniforms (_GlobalWetness, _GlobalPuddleLevel).
    /// </summary>
    public class EnvironmentController : MonoBehaviour
    {
        [Header("Scene Lighting & Volume References")]
        public Light sunLight;
        public Volume globalVolume;
        public Material skySunnyNoon;
        public Material skySunsetDusk;
        public Material skyOvercastWet;
        public Material skyNightRace;

        [Header("Track Floodlights (Forward+ Night Race)")]
        public Light[] trackFloodlights;
        public Renderer[] floodlightFixtureRenderers;

        [Header("External Consumers")]
        public RaceGridManager raceGridManager;

        private WeatherConfigData m_Config;
        private string m_ActiveWeatherId = "sunny_noon";
        private WeatherPresetData m_ActivePreset;
        private float m_AmbientIntensityScale = 1.0f;
        private MaterialPropertyBlock m_FloodlightEmissiveBlock;

        private static readonly int GlobalWetnessId = Shader.PropertyToID("_GlobalWetness");
        private static readonly int GlobalPuddleLevelId = Shader.PropertyToID("_GlobalPuddleLevel");
        private static readonly int EmissionColorId = Shader.PropertyToID("_EmissionColor");

        public string ActiveWeatherId => m_ActiveWeatherId;
        public WeatherPresetData ActivePreset => m_ActivePreset;

        private void Awake()
        {
            EnsureInitialized();
        }

        public void EnsureInitialized()
        {
            if (m_Config == null)
            {
                m_Config = WeatherConfigData.LoadDefaultOrFile();
            }

            if (sunLight == null)
            {
                Light[] lights = FindObjectsByType<Light>(FindObjectsSortMode.None);
                for (int i = 0; i < lights.Length; i++)
                {
                    if (lights[i].type == LightType.Directional)
                    {
                        sunLight = lights[i];
                        break;
                    }
                }
            }

            if (globalVolume == null)
            {
                globalVolume = FindFirstObjectByType<Volume>();
            }

            if (raceGridManager == null)
            {
                raceGridManager = FindFirstObjectByType<RaceGridManager>();
            }

            if (trackFloodlights == null || trackFloodlights.Length == 0)
            {
                DiscoverTrackFloodlights();
            }
        }

        public void DiscoverTrackFloodlights()
        {
            var found = new List<Light>();
            Light[] lights = FindObjectsByType<Light>(FindObjectsInactive.Include, FindObjectsSortMode.None);
            for (int i = 0; i < lights.Length; i++)
            {
                if (lights[i].type == LightType.Spot || lights[i].CompareTag("TrackFloodlight") || lights[i].name.Contains("Floodlight"))
                {
                    found.Add(lights[i]);
                }
            }
            trackFloodlights = found.ToArray();
        }

        public void ApplyWeather(string weatherId)
        {
            EnsureInitialized();
            if (string.IsNullOrEmpty(weatherId))
            {
                weatherId = "sunny_noon";
            }

            if (!m_Config.presets.TryGetValue(weatherId, out WeatherPresetData preset))
            {
                Debug.LogWarning($"[EnvironmentController] Unknown weather '{weatherId}', falling back to 'sunny_noon'.");
                weatherId = "sunny_noon";
                preset = m_Config.presets["sunny_noon"];
            }

            m_ActiveWeatherId = weatherId.ToLowerInvariant();
            m_ActivePreset = preset;

            // 1. Directional Sun / Moon Light
            if (sunLight != null)
            {
                float azRad = preset.sun_azimuth_deg * Mathf.Deg2Rad;
                if (preset.sun_elevation_deg > 1.0f)
                {
                    float elRad = preset.sun_elevation_deg * Mathf.Deg2Rad;
                    Vector3 dirToSun = new Vector3(
                        Mathf.Sin(azRad) * Mathf.Cos(elRad),
                        Mathf.Sin(elRad),
                        Mathf.Cos(azRad) * Mathf.Cos(elRad));
                    sunLight.transform.rotation = Quaternion.LookRotation(-dirToSun.normalized, Vector3.up);
                    sunLight.shadows = LightShadows.Soft;
                }
                else
                {
                    // Night race: avoid underground shadow artifacts; point subtle moonlight downward without directional shadows
                    Vector3 moonDir = new Vector3(-Mathf.Sin(azRad) * 0.9f, -0.44f, -Mathf.Cos(azRad) * 0.9f).normalized;
                    sunLight.transform.rotation = Quaternion.LookRotation(moonDir, Vector3.up);
                    sunLight.shadows = LightShadows.None;
                }

                sunLight.useColorTemperature = false;
                sunLight.color = preset.sun_color_rgb;
                sunLight.intensity = preset.urp_directional_intensity;
            }

            // 2. Skybox HDRI & Ambient Environment
            Material selectedSky = ResolveSkyboxMaterial(m_ActiveWeatherId);
            if (selectedSky != null)
            {
                RenderSettings.skybox = selectedSky;
                if (selectedSky.HasProperty("_Exposure"))
                {
                    selectedSky.SetFloat("_Exposure", Mathf.Max(0.15f, preset.sky_intensity_multiplier));
                }
            }

            RenderSettings.ambientMode = AmbientMode.Trilight;
            float ambientBoost = preset.track_lights_on ? 1.85f : (m_ActiveWeatherId == "sunset_dusk" ? 1.55f : 1.15f);
            RenderSettings.ambientSkyColor = preset.ambient_color_rgb * ambientBoost;
            RenderSettings.ambientEquatorColor = preset.ambient_color_rgb * (ambientBoost * 0.80f);
            RenderSettings.ambientGroundColor = preset.ambient_color_rgb * (ambientBoost * 0.42f);
            RenderSettings.ambientIntensity = Mathf.Max(preset.sky_intensity_multiplier, preset.track_lights_on ? 0.35f : 0.75f) * m_AmbientIntensityScale;
            RenderSettings.reflectionIntensity = Mathf.Clamp(preset.sky_intensity_multiplier, 0.35f, 1.0f);

            // 3. Distance Atmospheric Fog
            RenderSettings.fog = preset.fog_enabled;
            RenderSettings.fogMode = FogMode.ExponentialSquared;
            RenderSettings.fogDensity = preset.fog_density;
            RenderSettings.fogColor = preset.fog_color_rgb;

            // 4. Global Post-Processing Volume (ACES Filmic + Fixed Post Exposure + Subtle Bloom)
            ConfigureGlobalVolume(preset);

            // 5. Track Floodlights (Forward+ multi-light cluster test for Night Race)
            ConfigureFloodlights(preset);

            // 6. Global Shader Wetness & Puddle Uniforms
            Shader.SetGlobalFloat(GlobalWetnessId, preset.wetness);
            Shader.SetGlobalFloat(GlobalPuddleLevelId, preset.puddle_level);

            // 7. Rain lights on cars
            if (raceGridManager != null)
            {
                bool isWet = preset.wetness >= 0.5f;
                bool isNight = preset.track_lights_on;
                raceGridManager.SetWeatherRainLights(isWet || isNight, isWet);
            }

            DynamicGI.UpdateEnvironment();
        }

        public void SetIndirectAmbientScale(float scale)
        {
            m_AmbientIntensityScale = Mathf.Clamp01(scale);
            if (m_ActivePreset != null)
            {
                RenderSettings.ambientIntensity = m_ActivePreset.sky_intensity_multiplier * m_AmbientIntensityScale;
            }
        }

        private Material ResolveSkyboxMaterial(string weatherId)
        {
            switch (weatherId)
            {
                case "sunset_dusk": return skySunsetDusk != null ? skySunsetDusk : skySunnyNoon;
                case "overcast_wet": return skyOvercastWet != null ? skyOvercastWet : skySunnyNoon;
                case "night_race": return skyNightRace != null ? skyNightRace : skySunnyNoon;
                default: return skySunnyNoon;
            }
        }

        private void ConfigureGlobalVolume(WeatherPresetData preset)
        {
            if (globalVolume == null) return;
            if (globalVolume.profile == null)
            {
                globalVolume.profile = ScriptableObject.CreateInstance<VolumeProfile>();
            }

            VolumeProfile profile = globalVolume.profile;

            if (!profile.TryGet(out Tonemapping tonemapping))
            {
                tonemapping = profile.Add<Tonemapping>(true);
            }
            tonemapping.active = true;
            tonemapping.mode.overrideState = true;
            tonemapping.mode.value = TonemappingMode.ACES;

            if (!profile.TryGet(out ColorAdjustments colorAdj))
            {
                colorAdj = profile.Add<ColorAdjustments>(true);
            }
            colorAdj.active = true;
            colorAdj.postExposure.overrideState = true;
            colorAdj.postExposure.value = preset.urp_post_exposure;
            colorAdj.contrast.overrideState = true;
            colorAdj.contrast.value = 6.0f;
            colorAdj.saturation.overrideState = true;
            colorAdj.saturation.value = 4.0f;

            if (!profile.TryGet(out Bloom bloom))
            {
                bloom = profile.Add<Bloom>(true);
            }
            bloom.active = true;
            bloom.threshold.overrideState = true;
            bloom.threshold.value = preset.track_lights_on ? 0.95f : 1.15f;
            bloom.intensity.overrideState = true;
            bloom.intensity.value = preset.track_lights_on ? 0.30f : 0.16f;
            bloom.scatter.overrideState = true;
            bloom.scatter.value = 0.65f;
        }

        private void ConfigureFloodlights(WeatherPresetData preset)
        {
            Color floodColor = Mathf.CorrelatedColorTemperatureToRGB(preset.floodlight_color_kelvin > 1000f ? preset.floodlight_color_kelvin : 5600f);

            if (trackFloodlights != null)
            {
                for (int i = 0; i < trackFloodlights.Length; i++)
                {
                    Light fl = trackFloodlights[i];
                    if (fl == null) continue;
                    fl.enabled = preset.track_lights_on;
                    fl.type = LightType.Spot;
                    fl.color = floodColor;
                    // URP SpotLights use inverse-square falloff; scale tower intensity cleanly for 15-22m mounting height
                    fl.intensity = preset.floodlight_urp_intensity * 10.0f;
                    fl.range = Mathf.Max(preset.floodlight_range_m, 85.0f);
                    fl.spotAngle = Mathf.Max(preset.floodlight_spot_angle_deg, 96.0f);
                    fl.innerSpotAngle = fl.spotAngle * 0.55f;
                    fl.shadows = LightShadows.None;
                }
            }

            if (floodlightFixtureRenderers != null && floodlightFixtureRenderers.Length > 0)
            {
                if (m_FloodlightEmissiveBlock == null) m_FloodlightEmissiveBlock = new MaterialPropertyBlock();
                Color emissive = preset.track_lights_on ? floodColor * 8.0f : Color.black;
                m_FloodlightEmissiveBlock.SetColor(EmissionColorId, emissive);
                for (int i = 0; i < floodlightFixtureRenderers.Length; i++)
                {
                    if (floodlightFixtureRenderers[i] != null)
                    {
                        floodlightFixtureRenderers[i].SetPropertyBlock(m_FloodlightEmissiveBlock);
                    }
                }
            }
        }
    }
}
