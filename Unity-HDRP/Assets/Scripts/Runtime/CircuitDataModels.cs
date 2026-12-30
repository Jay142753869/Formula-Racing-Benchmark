using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using UnityEngine;

namespace FormulaBenchmark.HDRP
{
    // =========================================================================
    // Circuit Data Schema (matches Configs/circuit_data_schema.json)
    // =========================================================================

    [Serializable]
    public sealed class CircuitData
    {
        [NonSerialized] internal bool loadedFromFile;
        public string name = "Apex Sovereign Circuit";
        public float totalLengthM = 2250.0f;
        public float mainStraightLengthM = 680.0f;
        public float roadWidthM = 13.0f;
        public int sectorCount = 6;
        public List<SectorData> sectors = new List<SectorData>();
        public List<TrackSample> samples = new List<TrackSample>();
        public CircuitProps props = new CircuitProps();
        public List<GridSlotData> gridSlots = new List<GridSlotData>();
    }

    [Serializable]
    public sealed class SectorData
    {
        public int id;
        public string name;
        public float startDistM;
        public float endDistM;
        public string asphaltMesh;
        public string kerbsMesh;
        public string runoffMesh;
        public string barriersMesh;
        public Vector3 boundsCenter;
        public float boundsRadiusM;
    }

    [Serializable]
    public sealed class TrackSample
    {
        public float distM;
        public Vector3 pos;
        public Vector3 tangent;
        public Vector3 normal;
        public Vector3 right;
        public float widthM;
        public float bankingDeg;
        public float curvature;
        public float racelineOffsetM;
        public float targetSpeedKmh;
        public float steerAngleDeg;
        public int sectorId;
    }

    [Serializable]
    public sealed class CircuitProps
    {
        public List<PropPlacement> pitBuildings = new List<PropPlacement>();
        public List<PropPlacement> grandstands = new List<PropPlacement>();
        public List<PropPlacement> gantries = new List<PropPlacement>();
        public List<FloodlightPlacement> floodlights = new List<FloodlightPlacement>();
        public List<TreePlacement> trees = new List<TreePlacement>();
        public List<BrakeBoardPlacement> brakeBoards = new List<BrakeBoardPlacement>();
        public List<BillboardPlacement> billboards = new List<BillboardPlacement>();
        public List<ReflectionProbePlacement> reflectionProbes = new List<ReflectionProbePlacement>();
    }

    [Serializable]
    public sealed class PropPlacement
    {
        public string mesh;
        public Vector3 pos;
        public float yawDeg;
        public Vector3 scale = Vector3.one;
        public int sectorId;
    }

    [Serializable]
    public sealed class FloodlightPlacement
    {
        public string mesh;
        public Vector3 pos;
        public float yawDeg;
        public Vector3 lightPos;
        public Vector3 lightDir = Vector3.down;
        public int sectorId;
    }

    [Serializable]
    public sealed class TreePlacement
    {
        public string meshLod0;
        public string meshLod1;
        public string meshLod2;
        public string variant;
        public Vector3 pos;
        public float yawDeg;
        public float scale = 1.0f;
        public int sectorId;
    }

    [Serializable]
    public sealed class BrakeBoardPlacement
    {
        public string mesh;
        public string distanceLabel;
        public Vector3 pos;
        public float yawDeg;
        public int sectorId;
    }

    [Serializable]
    public sealed class BillboardPlacement
    {
        public string mesh;
        public int sponsorIdx;
        public Vector3 pos;
        public float yawDeg;
        public int sectorId;
    }

    [Serializable]
    public sealed class ReflectionProbePlacement
    {
        public string id;
        public Vector3 pos;
        public Vector3 boxSize = new Vector3(40f, 16f, 80f);
        public int sectorId;
    }

    [Serializable]
    public sealed class GridSlotData
    {
        public int slotIdx;
        public float distM;
        public float lateralOffsetM;
        public int teamId;
        public int carNumber;
    }

    // =========================================================================
    // Cameras Config (matches Configs/cameras.json)
    // =========================================================================

    [Serializable]
    public sealed class CameraConfigCollection
    {
        public float nearClipM = 0.08f;
        public float farClipM = 2500.0f;
        public string primaryCamera = "tcam";
        public Dictionary<string, CameraPresetData> cameras = new Dictionary<string, CameraPresetData>(StringComparer.OrdinalIgnoreCase);
    }

    [Serializable]
    public sealed class CameraPresetData
    {
        public string id;
        public string displayName;
        public string mount;
        public Vector3 localPositionM;
        public Vector3 localEulerDeg;
        public float verticalFovDeg = 48.0f;
        public float followDamping = 0.0f;
        public float orbitRadiusM = 4.6f;
        public float orbitHeightM = 1.15f;
        public Vector3 lookTargetOffsetM = new Vector3(0.0f, 0.48f, 0.20f);
        public float initialAzimuthDeg = 38.0f;
        public float orbitSpeedDegPerS = 12.0f;
        public List<TracksideAnchorData> anchors = new List<TracksideAnchorData>();
    }

    [Serializable]
    public sealed class TracksideAnchorData
    {
        public string id;
        public float trackDistM;
        public float lateralOffsetM;
        public float heightM;
        public float triggerStartM;
        public float triggerEndM;
    }

    // =========================================================================
    // Weather Presets (matches Configs/weather_presets.json)
    // =========================================================================

    [Serializable]
    public sealed class WeatherPresetData
    {
        public string id;
        public string displayName;
        public float sunElevationDeg = 58.0f;
        public float sunAzimuthDeg = 145.0f;
        public float sunColorKelvin = 5800.0f;
        public Color sunColorRgb = new Color(1.0f, 0.985f, 0.955f, 1.0f);
        public float sunIntensityLux = 95000.0f;
        public float skyIntensityMultiplier = 1.0f;
        public Color ambientColorRgb = new Color(0.46f, 0.62f, 0.85f, 1.0f);
        public bool fogEnabled = true;
        public float fogDensity = 0.00025f;
        public Color fogColorRgb = new Color(0.72f, 0.82f, 0.94f, 1.0f);
        public float cloudCoverage = 0.22f;
        public float wetness = 0.0f;
        public float puddleLevel = 0.0f;
        public bool trackLightsOn = false;
        public float floodlightColorKelvin = 5600.0f;
        public float floodlightIntensityLumen = 180000.0f;
        public float floodlightRangeM = 65.0f;
        public float floodlightSpotAngleDeg = 78.0f;
        public float exposureEv100 = 14.5f;
        public string skyHdrFile = "SharedAssets/Textures/sky_sunny_noon.hdr";
    }

    // =========================================================================
    // Quality Tiers (matches Configs/quality_tiers.json -> unity_hdrp)
    // =========================================================================

    [Serializable]
    public sealed class HdrpQualityTierData
    {
        public string id = "balanced";
        public float renderScale = 1.0f;
        public string antiAliasing = "TAA";
        public int shadowResolution = 2048;
        public int shadowCascades = 4;
        public float shadowDistanceM = 160.0f;
        public bool ssao = true;
        public bool ssr = true;
        public bool ssgi = false;
        public bool rayTracing = false;
        public bool volumetricFog = true;
        public bool volumetricClouds = false;
        public bool contactShadows = true;
        public bool planarReflection = true;
        public bool clearCoat = true;
        public float lodBias = 1.0f;
        public int mirrorResolution = 384;
        public int mirrorRefreshHz = 30;
    }

    // =========================================================================
    // Teams & Liveries (matches Configs/teams_liveries.json)
    // =========================================================================

    [Serializable]
    public sealed class TeamLiveryData
    {
        public int id;
        public string name;
        public Color primaryRgb;
        public Color secondaryRgb;
        public Color accentRgb;
        public float glossRatio = 0.8f;
        public int[] numbers = new int[] { 1, 11 };
    }

    // =========================================================================
    // Benchmark Matrix & Screenshot Plan (matches Configs/benchmark_matrix.json)
    // =========================================================================

    [Serializable]
    public sealed class ScenarioConfig
    {
        public string id;
        public int cars = 1;
        public float startDistM = 0.0f;
        public string description;
    }

    [Serializable]
    public sealed class ScreenshotShotSpec
    {
        public string id;
        public string weather;
        public string camera;
        public int cars;
        public float trackDistM;
    }

    [Serializable]
    public sealed class BenchmarkMatrixConfig
    {
        public int fixedSeed = 20260101;
        public float warmupSeconds = 30.0f;
        public float captureSeconds = 60.0f;
        public float stutterThresholdMs = 33.33f;
        public float stutterSpikeFactor = 2.0f;
        public Dictionary<string, ScenarioConfig> scenarios = new Dictionary<string, ScenarioConfig>(StringComparer.OrdinalIgnoreCase);
        public List<ScreenshotShotSpec> screenshotPlan = new List<ScreenshotShotSpec>();
    }

    // =========================================================================
    // Unified Config & Circuit Loader
    // =========================================================================

    public static class BenchmarkConfigLoader
    {
        public static string ResolveConfigFile(string filename)
        {
            string streaming = Path.Combine(Application.streamingAssetsPath, "Configs", filename);
            if (File.Exists(streaming))
            {
                return streaming;
            }

            // Editor: Assets/../.. -> RepoRoot/Configs
            string repoFromData = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "Configs", filename));
            if (File.Exists(repoFromData))
            {
                return repoFromData;
            }

            // Standalone Build: Builds/Unity-HDRP/FormulaBenchmark_HDRP_Data/../../.. -> RepoRoot/Configs
            string repoFromBuild = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "..", "Configs", filename));
            if (File.Exists(repoFromBuild))
            {
                return repoFromBuild;
            }

            return null;
        }

        public static string ResolveCircuitDataFile()
        {
            string streaming = Path.Combine(Application.streamingAssetsPath, "circuit_data.json");
            if (File.Exists(streaming))
            {
                return streaming;
            }

            string streamingTracks = Path.Combine(Application.streamingAssetsPath, "Tracks", "circuit_data.json");
            if (File.Exists(streamingTracks))
            {
                return streamingTracks;
            }

            string repoFromData = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "SharedAssets", "Tracks", "circuit_data.json"));
            if (File.Exists(repoFromData))
            {
                return repoFromData;
            }

            string repoFromBuild = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "..", "SharedAssets", "Tracks", "circuit_data.json"));
            if (File.Exists(repoFromBuild))
            {
                return repoFromBuild;
            }

            return null;
        }

        public static CircuitData LoadCircuitData()
        {
            string path = ResolveCircuitDataFile();
            if (!string.IsNullOrEmpty(path) && File.Exists(path))
            {
                try
                {
                    var root = MiniJson.Deserialize(File.ReadAllText(path)) as Dictionary<string, object>;
                    if (root != null)
                    {
                        var circuit = ParseCircuitData(root);
                        if (circuit.samples.Count >= 4)
                        {
                            circuit.loadedFromFile = true;
                            return circuit;
                        }
                    }
                }
                catch (Exception ex)
                {
                    Debug.LogWarning($"[BenchmarkConfigLoader] Failed to parse circuit_data.json at {path}: {ex.Message}");
                }
            }

            Debug.LogWarning("[BenchmarkConfigLoader] circuit_data.json not found; using deterministic procedural fallback circuit.");
            return BuildFallbackCircuitData();
        }

        public static CameraConfigCollection LoadCameraConfigs()
        {
            string path = ResolveConfigFile("cameras.json");
            if (!string.IsNullOrEmpty(path) && File.Exists(path))
            {
                try
                {
                    var root = MiniJson.Deserialize(File.ReadAllText(path)) as Dictionary<string, object>;
                    if (root != null)
                    {
                        return ParseCameraConfigs(root);
                    }
                }
                catch (Exception ex)
                {
                    Debug.LogWarning($"[BenchmarkConfigLoader] Failed to parse cameras.json: {ex.Message}");
                }
            }

            return BuildDefaultCameraConfigs();
        }

        public static Dictionary<string, WeatherPresetData> LoadWeatherPresets()
        {
            string path = ResolveConfigFile("weather_presets.json");
            if (!string.IsNullOrEmpty(path) && File.Exists(path))
            {
                try
                {
                    var root = MiniJson.Deserialize(File.ReadAllText(path)) as Dictionary<string, object>;
                    if (root != null)
                    {
                        return ParseWeatherPresets(root);
                    }
                }
                catch (Exception ex)
                {
                    Debug.LogWarning($"[BenchmarkConfigLoader] Failed to parse weather_presets.json: {ex.Message}");
                }
            }

            return BuildDefaultWeatherPresets();
        }

        public static Dictionary<string, HdrpQualityTierData> LoadQualityTiers()
        {
            string path = ResolveConfigFile("quality_tiers.json");
            if (!string.IsNullOrEmpty(path) && File.Exists(path))
            {
                try
                {
                    var root = MiniJson.Deserialize(File.ReadAllText(path)) as Dictionary<string, object>;
                    if (root != null)
                    {
                        return ParseQualityTiers(root);
                    }
                }
                catch (Exception ex)
                {
                    Debug.LogWarning($"[BenchmarkConfigLoader] Failed to parse quality_tiers.json: {ex.Message}");
                }
            }

            return BuildDefaultQualityTiers();
        }

        public static List<TeamLiveryData> LoadTeamsLiveries()
        {
            string path = ResolveConfigFile("teams_liveries.json");
            if (!string.IsNullOrEmpty(path) && File.Exists(path))
            {
                try
                {
                    var root = MiniJson.Deserialize(File.ReadAllText(path)) as Dictionary<string, object>;
                    if (root != null)
                    {
                        return ParseTeamsLiveries(root);
                    }
                }
                catch (Exception ex)
                {
                    Debug.LogWarning($"[BenchmarkConfigLoader] Failed to parse teams_liveries.json: {ex.Message}");
                }
            }

            return BuildDefaultTeamsLiveries();
        }

        public static BenchmarkMatrixConfig LoadBenchmarkMatrix()
        {
            string path = ResolveConfigFile("benchmark_matrix.json");
            if (!string.IsNullOrEmpty(path) && File.Exists(path))
            {
                try
                {
                    var root = MiniJson.Deserialize(File.ReadAllText(path)) as Dictionary<string, object>;
                    if (root != null)
                    {
                        return ParseBenchmarkMatrix(root);
                    }
                }
                catch (Exception ex)
                {
                    Debug.LogWarning($"[BenchmarkConfigLoader] Failed to parse benchmark_matrix.json: {ex.Message}");
                }
            }

            return BuildDefaultBenchmarkMatrix();
        }

        // =====================================================================
        // JSON Parsers
        // =====================================================================

        private static CircuitData ParseCircuitData(Dictionary<string, object> root)
        {
            var data = new CircuitData
            {
                name = GetString(root, "name", "Apex Sovereign Circuit"),
                totalLengthM = GetFloat(root, "total_length_m", 2250.0f),
                mainStraightLengthM = GetFloat(root, "main_straight_length_m", 680.0f),
                roadWidthM = GetFloat(root, "road_width_m", 13.0f),
                sectorCount = GetInt(root, "sector_count", 6)
            };

            if (GetList(root, "sectors") is List<object> sectorsList)
            {
                foreach (object item in sectorsList)
                {
                    if (item is Dictionary<string, object> sd)
                    {
                        data.sectors.Add(new SectorData
                        {
                            id = GetInt(sd, "id", data.sectors.Count),
                            name = GetString(sd, "name", $"S{data.sectors.Count}"),
                            startDistM = GetFloat(sd, "start_dist_m", 0f),
                            endDistM = GetFloat(sd, "end_dist_m", 0f),
                            asphaltMesh = GetString(sd, "asphalt_mesh", string.Empty),
                            kerbsMesh = GetString(sd, "kerbs_mesh", string.Empty),
                            runoffMesh = GetString(sd, "runoff_mesh", string.Empty),
                            barriersMesh = GetString(sd, "barriers_mesh", string.Empty),
                            boundsCenter = GetVector3(sd, "bounds_center", Vector3.zero),
                            boundsRadiusM = GetFloat(sd, "bounds_radius_m", 150f)
                        });
                    }
                }
            }

            if (GetList(root, "samples") is List<object> samplesList)
            {
                foreach (object item in samplesList)
                {
                    if (item is Dictionary<string, object> sm)
                    {
                        data.samples.Add(new TrackSample
                        {
                            distM = GetFloat(sm, "dist_m", 0f),
                            pos = GetVector3(sm, "pos", Vector3.zero),
                            tangent = GetVector3(sm, "tangent", Vector3.forward).normalized,
                            normal = GetVector3(sm, "normal", Vector3.up).normalized,
                            right = GetVector3(sm, "right", Vector3.right).normalized,
                            widthM = GetFloat(sm, "width_m", data.roadWidthM),
                            bankingDeg = GetFloat(sm, "banking_deg", 0f),
                            curvature = GetFloat(sm, "curvature", 0f),
                            racelineOffsetM = GetFloat(sm, "raceline_offset_m", 0f),
                            targetSpeedKmh = GetFloat(sm, "target_speed_kmh", 180f),
                            steerAngleDeg = GetFloat(sm, "steer_angle_deg", 0f),
                            sectorId = GetInt(sm, "sector_id", 0)
                        });
                    }
                }
            }

            if (GetDict(root, "props") is Dictionary<string, object> propsDict)
            {
                ParsePropList(GetList(propsDict, "pit_buildings"), data.props.pitBuildings);
                ParsePropList(GetList(propsDict, "grandstands"), data.props.grandstands);
                ParsePropList(GetList(propsDict, "gantries"), data.props.gantries);

                if (GetList(propsDict, "floodlights") is List<object> flList)
                {
                    foreach (object item in flList)
                    {
                        if (item is Dictionary<string, object> fl)
                        {
                            data.props.floodlights.Add(new FloodlightPlacement
                            {
                                mesh = GetString(fl, "mesh", string.Empty),
                                pos = GetVector3(fl, "pos", Vector3.zero),
                                yawDeg = GetFloat(fl, "yaw_deg", 0f),
                                lightPos = GetVector3(fl, "light_pos", GetVector3(fl, "pos", Vector3.zero) + Vector3.up * 16f),
                                lightDir = GetVector3(fl, "light_dir", new Vector3(0f, -0.85f, 0.52f)).normalized,
                                sectorId = GetInt(fl, "sector_id", 0)
                            });
                        }
                    }
                }

                if (GetList(propsDict, "trees") is List<object> treeList)
                {
                    foreach (object item in treeList)
                    {
                        if (item is Dictionary<string, object> tr)
                        {
                            data.props.trees.Add(new TreePlacement
                            {
                                meshLod0 = GetString(tr, "mesh_lod0", string.Empty),
                                meshLod1 = GetString(tr, "mesh_lod1", string.Empty),
                                meshLod2 = GetString(tr, "mesh_lod2", string.Empty),
                                variant = GetString(tr, "variant", "conifer"),
                                pos = GetVector3(tr, "pos", Vector3.zero),
                                yawDeg = GetFloat(tr, "yaw_deg", 0f),
                                scale = GetFloat(tr, "scale", 1f),
                                sectorId = GetInt(tr, "sector_id", 0)
                            });
                        }
                    }
                }

                if (GetList(propsDict, "brake_boards") is List<object> bbList)
                {
                    foreach (object item in bbList)
                    {
                        if (item is Dictionary<string, object> bb)
                        {
                            data.props.brakeBoards.Add(new BrakeBoardPlacement
                            {
                                mesh = GetString(bb, "mesh", string.Empty),
                                distanceLabel = GetString(bb, "distance_label", "100"),
                                pos = GetVector3(bb, "pos", Vector3.zero),
                                yawDeg = GetFloat(bb, "yaw_deg", 0f),
                                sectorId = GetInt(bb, "sector_id", 0)
                            });
                        }
                    }
                }

                if (GetList(propsDict, "billboards") is List<object> billList)
                {
                    foreach (object item in billList)
                    {
                        if (item is Dictionary<string, object> bi)
                        {
                            data.props.billboards.Add(new BillboardPlacement
                            {
                                mesh = GetString(bi, "mesh", string.Empty),
                                sponsorIdx = GetInt(bi, "sponsor_idx", 0),
                                pos = GetVector3(bi, "pos", Vector3.zero),
                                yawDeg = GetFloat(bi, "yaw_deg", 0f),
                                sectorId = GetInt(bi, "sector_id", 0)
                            });
                        }
                    }
                }

                if (GetList(propsDict, "reflection_probes") is List<object> rpList)
                {
                    foreach (object item in rpList)
                    {
                        if (item is Dictionary<string, object> rp)
                        {
                            data.props.reflectionProbes.Add(new ReflectionProbePlacement
                            {
                                id = GetString(rp, "id", $"Probe_{data.props.reflectionProbes.Count}"),
                                pos = GetVector3(rp, "pos", Vector3.zero),
                                boxSize = GetVector3(rp, "box_size", new Vector3(45f, 18f, 90f)),
                                sectorId = GetInt(rp, "sector_id", 0)
                            });
                        }
                    }
                }
            }

            if (GetList(root, "grid_slots") is List<object> slotsList)
            {
                foreach (object item in slotsList)
                {
                    if (item is Dictionary<string, object> gs)
                    {
                        data.gridSlots.Add(new GridSlotData
                        {
                            slotIdx = GetInt(gs, "slot_idx", data.gridSlots.Count),
                            distM = GetFloat(gs, "dist_m", 0f),
                            lateralOffsetM = GetFloat(gs, "lateral_offset_m", 0f),
                            teamId = GetInt(gs, "team_id", (data.gridSlots.Count / 2) + 1),
                            carNumber = GetInt(gs, "car_number", data.gridSlots.Count + 1)
                        });
                    }
                }
            }

            return data;
        }

        private static void ParsePropList(List<object> source, List<PropPlacement> dest)
        {
            if (source == null)
            {
                return;
            }

            foreach (object item in source)
            {
                if (item is Dictionary<string, object> d)
                {
                    dest.Add(new PropPlacement
                    {
                        mesh = GetString(d, "mesh", string.Empty),
                        pos = GetVector3(d, "pos", Vector3.zero),
                        yawDeg = GetFloat(d, "yaw_deg", 0f),
                        scale = GetVector3(d, "scale", Vector3.one),
                        sectorId = GetInt(d, "sector_id", 0)
                    });
                }
            }
        }

        private static CameraConfigCollection ParseCameraConfigs(Dictionary<string, object> root)
        {
            var col = new CameraConfigCollection
            {
                primaryCamera = GetString(root, "primary_benchmark_camera", "tcam")
            };

            if (GetDict(root, "clip_planes_m") is Dictionary<string, object> clips)
            {
                col.nearClipM = GetFloat(clips, "near", 0.08f);
                col.farClipM = GetFloat(clips, "far", 2500.0f);
            }

            if (GetDict(root, "cameras") is Dictionary<string, object> cams)
            {
                foreach (var kv in cams)
                {
                    if (kv.Value is Dictionary<string, object> cd)
                    {
                        var preset = new CameraPresetData
                        {
                            id = kv.Key,
                            displayName = GetString(cd, "display_name", kv.Key),
                            mount = GetString(cd, "mount", "car_local"),
                            localPositionM = GetVector3(cd, "local_position_m", new Vector3(0f, 1.08f, -0.35f)),
                            localEulerDeg = GetVector3(cd, "local_euler_deg", new Vector3(6.5f, 0f, 0f)),
                            verticalFovDeg = GetFloat(cd, "vertical_fov_deg", 48.0f),
                            followDamping = GetFloat(cd, "follow_damping", 0.0f),
                            orbitRadiusM = GetFloat(cd, "orbit_radius_m", 4.6f),
                            orbitHeightM = GetFloat(cd, "orbit_height_m", 1.15f),
                            lookTargetOffsetM = GetVector3(cd, "look_target_offset_m", new Vector3(0f, 0.48f, 0.20f)),
                            initialAzimuthDeg = GetFloat(cd, "initial_azimuth_deg", 38.0f),
                            orbitSpeedDegPerS = GetFloat(cd, "orbit_speed_deg_per_s", 12.0f)
                        };

                        if (GetList(cd, "anchors") is List<object> anchorList)
                        {
                            foreach (object a in anchorList)
                            {
                                if (a is Dictionary<string, object> ad)
                                {
                                    preset.anchors.Add(new TracksideAnchorData
                                    {
                                        id = GetString(ad, "id", "anchor"),
                                        trackDistM = GetFloat(ad, "track_dist_m", 120f),
                                        lateralOffsetM = GetFloat(ad, "lateral_offset_m", 16f),
                                        heightM = GetFloat(ad, "height_m", 4.2f),
                                        triggerStartM = GetFloat(ad, "trigger_start_m", 0f),
                                        triggerEndM = GetFloat(ad, "trigger_end_m", 450f)
                                    });
                                }
                            }
                        }

                        col.cameras[kv.Key] = preset;
                    }
                }
            }

            return col;
        }

        private static Dictionary<string, WeatherPresetData> ParseWeatherPresets(Dictionary<string, object> root)
        {
            var map = new Dictionary<string, WeatherPresetData>(StringComparer.OrdinalIgnoreCase);
            if (GetDict(root, "presets") is Dictionary<string, object> presets)
            {
                foreach (var kv in presets)
                {
                    if (kv.Value is Dictionary<string, object> pd)
                    {
                        map[kv.Key] = new WeatherPresetData
                        {
                            id = kv.Key,
                            displayName = GetString(pd, "display_name", kv.Key),
                            sunElevationDeg = GetFloat(pd, "sun_elevation_deg", 58f),
                            sunAzimuthDeg = GetFloat(pd, "sun_azimuth_deg", 145f),
                            sunColorKelvin = GetFloat(pd, "sun_color_kelvin", 5800f),
                            sunColorRgb = GetColor(pd, "sun_color_rgb", Color.white),
                            sunIntensityLux = GetFloat(pd, "sun_intensity_lux", 95000f),
                            skyIntensityMultiplier = GetFloat(pd, "sky_intensity_multiplier", 1.0f),
                            ambientColorRgb = GetColor(pd, "ambient_color_rgb", new Color(0.46f, 0.62f, 0.85f)),
                            fogEnabled = GetBool(pd, "fog_enabled", true),
                            fogDensity = GetFloat(pd, "fog_density", 0.00025f),
                            fogColorRgb = GetColor(pd, "fog_color_rgb", new Color(0.72f, 0.82f, 0.94f)),
                            cloudCoverage = GetFloat(pd, "cloud_coverage", 0.22f),
                            wetness = GetFloat(pd, "wetness", 0.0f),
                            puddleLevel = GetFloat(pd, "puddle_level", 0.0f),
                            trackLightsOn = GetBool(pd, "track_lights_on", false),
                            floodlightColorKelvin = GetFloat(pd, "floodlight_color_kelvin", 5600f),
                            floodlightIntensityLumen = GetFloat(pd, "floodlight_intensity_lumen", 180000f),
                            floodlightRangeM = GetFloat(pd, "floodlight_range_m", 65f),
                            floodlightSpotAngleDeg = GetFloat(pd, "floodlight_spot_angle_deg", 78f),
                            exposureEv100 = GetFloat(pd, "exposure_ev100", 14.5f),
                            skyHdrFile = GetString(pd, "sky_hdr_file", "SharedAssets/Textures/sky_sunny_noon.hdr")
                        };
                    }
                }
            }

            return map;
        }

        private static Dictionary<string, HdrpQualityTierData> ParseQualityTiers(Dictionary<string, object> root)
        {
            var map = new Dictionary<string, HdrpQualityTierData>(StringComparer.OrdinalIgnoreCase);
            if (GetDict(root, "tiers") is Dictionary<string, object> tiers)
            {
                foreach (var kv in tiers)
                {
                    if (kv.Value is Dictionary<string, object> tierObj &&
                        GetDict(tierObj, "unity_hdrp") is Dictionary<string, object> hd)
                    {
                        map[kv.Key] = new HdrpQualityTierData
                        {
                            id = kv.Key,
                            renderScale = GetFloat(hd, "render_scale", 1.0f),
                            antiAliasing = GetString(hd, "anti_aliasing", "TAA"),
                            shadowResolution = GetInt(hd, "shadow_resolution", 2048),
                            shadowCascades = GetInt(hd, "shadow_cascades", 4),
                            shadowDistanceM = GetFloat(hd, "shadow_distance_m", 160f),
                            ssao = GetBool(hd, "ssao", true),
                            ssr = GetBool(hd, "ssr", true),
                            ssgi = GetBool(hd, "ssgi", false),
                            rayTracing = GetBool(hd, "ray_tracing", false),
                            volumetricFog = GetBool(hd, "volumetric_fog", true),
                            volumetricClouds = GetBool(hd, "volumetric_clouds", false),
                            contactShadows = GetBool(hd, "contact_shadows", true),
                            planarReflection = GetBool(hd, "planar_reflection", true),
                            clearCoat = GetBool(hd, "clear_coat", true),
                            lodBias = GetFloat(hd, "lod_bias", 1.0f),
                            mirrorResolution = GetInt(hd, "mirror_resolution", 384),
                            mirrorRefreshHz = GetInt(hd, "mirror_refresh_hz", 30)
                        };
                    }
                }
            }

            return map;
        }

        private static List<TeamLiveryData> ParseTeamsLiveries(Dictionary<string, object> root)
        {
            var list = new List<TeamLiveryData>();
            if (GetList(root, "teams") is List<object> teams)
            {
                foreach (object item in teams)
                {
                    if (item is Dictionary<string, object> td)
                    {
                        var nums = new List<int>();
                        if (GetList(td, "numbers") is List<object> nl)
                        {
                            foreach (object n in nl)
                            {
                                nums.Add(ToInt(n, 1));
                            }
                        }

                        if (nums.Count == 0)
                        {
                            nums.Add(list.Count * 2 + 1);
                            nums.Add(list.Count * 2 + 2);
                        }

                        list.Add(new TeamLiveryData
                        {
                            id = GetInt(td, "id", list.Count + 1),
                            name = GetString(td, "name", $"Team {list.Count + 1}"),
                            primaryRgb = GetColor(td, "primary_rgb", Color.red),
                            secondaryRgb = GetColor(td, "secondary_rgb", Color.black),
                            accentRgb = GetColor(td, "accent_rgb", Color.white),
                            glossRatio = GetFloat(td, "gloss_ratio", 0.8f),
                            numbers = nums.ToArray()
                        });
                    }
                }
            }

            return list;
        }

        private static BenchmarkMatrixConfig ParseBenchmarkMatrix(Dictionary<string, object> root)
        {
            var cfg = new BenchmarkMatrixConfig();
            if (GetDict(root, "rules") is Dictionary<string, object> rules)
            {
                cfg.fixedSeed = GetInt(rules, "fixed_seed", 20260101);
                cfg.warmupSeconds = GetFloat(rules, "warmup_seconds", 30.0f);
                cfg.captureSeconds = GetFloat(rules, "capture_seconds", 60.0f);
                cfg.stutterThresholdMs = GetFloat(rules, "stutter_threshold_ms", 33.33f);
                cfg.stutterSpikeFactor = GetFloat(rules, "stutter_spike_factor", 2.0f);
            }

            if (GetDict(root, "scenarios") is Dictionary<string, object> scenarios)
            {
                foreach (var kv in scenarios)
                {
                    if (kv.Value is Dictionary<string, object> sd)
                    {
                        cfg.scenarios[kv.Key] = new ScenarioConfig
                        {
                            id = kv.Key,
                            cars = GetInt(sd, "cars", 1),
                            startDistM = GetFloat(sd, "start_dist_m", 0f),
                            description = GetString(sd, "description", string.Empty)
                        };
                    }
                }
            }

            if (GetList(root, "screenshot_capture_plan") is List<object> shots)
            {
                foreach (object s in shots)
                {
                    if (s is Dictionary<string, object> sd)
                    {
                        cfg.screenshotPlan.Add(new ScreenshotShotSpec
                        {
                            id = GetString(sd, "id", $"shot_{cfg.screenshotPlan.Count + 1:D2}"),
                            weather = GetString(sd, "weather", "sunny_noon"),
                            camera = GetString(sd, "camera", "tcam"),
                            cars = GetInt(sd, "cars", 1),
                            trackDistM = GetFloat(sd, "track_dist_m", 180f)
                        });
                    }
                }
            }

            return cfg;
        }

        // =====================================================================
        // Deterministic Contract-Exact Fallbacks (if JSON files not yet synced)
        // =====================================================================

        public static CircuitData BuildFallbackCircuitData()
        {
            var data = new CircuitData
            {
                name = "Apex Sovereign Circuit (Fallback)",
                totalLengthM = 2250.0f,
                mainStraightLengthM = 680.0f,
                roadWidthM = 13.0f,
                sectorCount = 6
            };

            const int sampleCount = 1125;
            float rx = 240.0f;
            float rz = 440.0f;
            for (int i = 0; i < sampleCount; i++)
            {
                float t = (float)i / sampleCount;
                float angle = t * Mathf.PI * 2.0f;
                float dist = t * data.totalLengthM;
                float x = Mathf.Sin(angle) * rx + Mathf.Sin(angle * 3.0f) * 32.0f;
                float z = Mathf.Cos(angle) * rz;
                float y = Mathf.Max(0f, Mathf.Sin(angle - 0.8f) * 12.0f);

                float nextAngle = ((float)(i + 1) / sampleCount) * Mathf.PI * 2.0f;
                float nx = Mathf.Sin(nextAngle) * rx + Mathf.Sin(nextAngle * 3.0f) * 32.0f;
                float nz = Mathf.Cos(nextAngle) * rz;
                float ny = Mathf.Max(0f, Mathf.Sin(nextAngle - 0.8f) * 12.0f);

                Vector3 tan = (new Vector3(nx - x, ny - y, nz - z)).normalized;
                Vector3 up = Vector3.up;
                Vector3 right = Vector3.Cross(up, tan).normalized;

                // Speed profile spanning 80 -> 150 -> 250 -> 320 km/h
                float speedKmh;
                if (dist < 680f) speedKmh = Mathf.Lerp(210f, 320f, dist / 680f);
                else if (dist < 950f) speedKmh = Mathf.Lerp(320f, 150f, (dist - 680f) / 270f);
                else if (dist < 1350f) speedKmh = 250f;
                else if (dist < 1700f) speedKmh = Mathf.Lerp(250f, 80f, (dist - 1350f) / 350f);
                else speedKmh = Mathf.Lerp(80f, 260f, (dist - 1700f) / 550f);

                int secId = Mathf.Clamp((int)(t * 6.0f), 0, 5);
                data.samples.Add(new TrackSample
                {
                    distM = dist,
                    pos = new Vector3(x, y, z),
                    tangent = tan,
                    normal = up,
                    right = right,
                    widthM = 13.0f,
                    bankingDeg = 0f,
                    curvature = Mathf.Cos(angle * 3.0f) * 0.008f,
                    racelineOffsetM = Mathf.Sin(angle * 2.0f) * 2.2f,
                    targetSpeedKmh = speedKmh,
                    steerAngleDeg = Mathf.Clamp(Mathf.Cos(angle * 3.0f) * 14f, -22f, 22f),
                    sectorId = secId
                });
            }

            float secLen = data.totalLengthM / 6.0f;
            for (int s = 0; s < 6; s++)
            {
                data.sectors.Add(new SectorData
                {
                    id = s,
                    name = $"S{s}",
                    startDistM = s * secLen,
                    endDistM = (s + 1) * secLen,
                    boundsCenter = data.samples[Mathf.Clamp((int)((s + 0.5f) / 6.0f * sampleCount), 0, sampleCount - 1)].pos,
                    boundsRadiusM = 220f
                });
            }

            for (int slot = 0; slot < 22; slot++)
            {
                data.gridSlots.Add(new GridSlotData
                {
                    slotIdx = slot,
                    distM = Mathf.Repeat(150.0f - slot * 8.0f, data.totalLengthM),
                    lateralOffsetM = (slot % 2 == 0) ? -2.2f : 2.2f,
                    teamId = (slot / 2) + 1,
                    carNumber = slot + 1
                });
            }

            return data;
        }

        public static CameraConfigCollection BuildDefaultCameraConfigs()
        {
            var col = new CameraConfigCollection();
            col.cameras["tcam"] = new CameraPresetData
            {
                id = "tcam",
                displayName = "T-Cam Onboard",
                mount = "car_local",
                localPositionM = new Vector3(0.0f, 1.08f, -0.35f),
                localEulerDeg = new Vector3(6.5f, 0.0f, 0.0f),
                verticalFovDeg = 48.0f
            };
            col.cameras["cockpit"] = new CameraPresetData
            {
                id = "cockpit",
                displayName = "Driver Cockpit Eye",
                mount = "car_local",
                localPositionM = new Vector3(0.0f, 0.64f, 0.08f),
                localEulerDeg = new Vector3(2.0f, 0.0f, 0.0f),
                verticalFovDeg = 54.0f
            };
            col.cameras["chase"] = new CameraPresetData
            {
                id = "chase",
                displayName = "Third-Person Chase",
                mount = "car_local_smoothed",
                localPositionM = new Vector3(0.0f, 1.55f, -5.20f),
                localEulerDeg = new Vector3(8.0f, 0.0f, 0.0f),
                verticalFovDeg = 52.0f,
                followDamping = 0.0f
            };
            var trackside = new CameraPresetData
            {
                id = "trackside",
                displayName = "Trackside Broadcast Fixed",
                mount = "world_track_anchored",
                verticalFovDeg = 28.0f
            };
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_start_finish", trackDistM = 120f, lateralOffsetM = 16f, heightM = 4.2f, triggerStartM = 0f, triggerEndM = 450f });
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_highspeed_s", trackDistM = 920f, lateralOffsetM = -18f, heightM = 5.5f, triggerStartM = 450f, triggerEndM = 1250f });
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_hairpin", trackDistM = 1580f, lateralOffsetM = 15f, heightM = 3.5f, triggerStartM = 1250f, triggerEndM = 1850f });
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_pit_exit", trackDistM = 2050f, lateralOffsetM = -16f, heightM = 6.0f, triggerStartM = 1850f, triggerEndM = 2600f });
            col.cameras["trackside"] = trackside;
            col.cameras["showcase"] = new CameraPresetData
            {
                id = "showcase",
                displayName = "Grid Car Showcase Orbit",
                mount = "car_orbit",
                orbitRadiusM = 4.6f,
                orbitHeightM = 1.15f,
                lookTargetOffsetM = new Vector3(0.0f, 0.48f, 0.20f),
                initialAzimuthDeg = 38.0f,
                orbitSpeedDegPerS = 12.0f,
                verticalFovDeg = 38.0f
            };
            return col;
        }

        public static Dictionary<string, WeatherPresetData> BuildDefaultWeatherPresets()
        {
            return new Dictionary<string, WeatherPresetData>(StringComparer.OrdinalIgnoreCase)
            {
                ["sunny_noon"] = new WeatherPresetData
                {
                    id = "sunny_noon",
                    displayName = "Scene A: Clear Sunny Noon",
                    sunElevationDeg = 58.0f,
                    sunAzimuthDeg = 145.0f,
                    sunColorKelvin = 5800f,
                    sunColorRgb = new Color(1.0f, 0.985f, 0.955f),
                    sunIntensityLux = 95000.0f,
                    skyIntensityMultiplier = 1.0f,
                    ambientColorRgb = new Color(0.46f, 0.62f, 0.85f),
                    fogEnabled = true,
                    fogDensity = 0.00025f,
                    fogColorRgb = new Color(0.72f, 0.82f, 0.94f),
                    cloudCoverage = 0.22f,
                    wetness = 0.0f,
                    puddleLevel = 0.0f,
                    trackLightsOn = false,
                    exposureEv100 = 14.5f,
                    skyHdrFile = "SharedAssets/Textures/sky_sunny_noon.hdr"
                },
                ["sunset_dusk"] = new WeatherPresetData
                {
                    id = "sunset_dusk",
                    displayName = "Scene B: Golden Hour Sunset",
                    sunElevationDeg = 11.5f,
                    sunAzimuthDeg = 252.0f,
                    sunColorKelvin = 3400f,
                    sunColorRgb = new Color(1.0f, 0.64f, 0.36f),
                    sunIntensityLux = 24000.0f,
                    skyIntensityMultiplier = 0.72f,
                    ambientColorRgb = new Color(0.42f, 0.34f, 0.45f),
                    fogEnabled = true,
                    fogDensity = 0.00055f,
                    fogColorRgb = new Color(0.85f, 0.58f, 0.40f),
                    cloudCoverage = 0.45f,
                    wetness = 0.0f,
                    puddleLevel = 0.0f,
                    trackLightsOn = false,
                    exposureEv100 = 12.2f,
                    skyHdrFile = "SharedAssets/Textures/sky_sunset_dusk.hdr"
                },
                ["overcast_wet"] = new WeatherPresetData
                {
                    id = "overcast_wet",
                    displayName = "Scene C: Overcast Post-Rain Wet Track",
                    sunElevationDeg = 34.0f,
                    sunAzimuthDeg = 190.0f,
                    sunColorKelvin = 6800f,
                    sunColorRgb = new Color(0.86f, 0.90f, 0.96f),
                    sunIntensityLux = 14000.0f,
                    skyIntensityMultiplier = 0.85f,
                    ambientColorRgb = new Color(0.48f, 0.52f, 0.58f),
                    fogEnabled = true,
                    fogDensity = 0.0011f,
                    fogColorRgb = new Color(0.62f, 0.66f, 0.71f),
                    cloudCoverage = 0.88f,
                    wetness = 0.85f,
                    puddleLevel = 0.65f,
                    trackLightsOn = false,
                    exposureEv100 = 11.8f,
                    skyHdrFile = "SharedAssets/Textures/sky_overcast_wet.hdr"
                },
                ["night_race"] = new WeatherPresetData
                {
                    id = "night_race",
                    displayName = "Scene D: Night Floodlit Circuit",
                    sunElevationDeg = -12.0f,
                    sunAzimuthDeg = 280.0f,
                    sunColorKelvin = 7500f,
                    sunColorRgb = new Color(0.22f, 0.30f, 0.48f),
                    sunIntensityLux = 8.0f,
                    skyIntensityMultiplier = 0.15f,
                    ambientColorRgb = new Color(0.06f, 0.08f, 0.13f),
                    fogEnabled = true,
                    fogDensity = 0.00065f,
                    fogColorRgb = new Color(0.07f, 0.09f, 0.14f),
                    cloudCoverage = 0.30f,
                    wetness = 0.15f,
                    puddleLevel = 0.0f,
                    trackLightsOn = true,
                    floodlightColorKelvin = 5600f,
                    floodlightIntensityLumen = 180000.0f,
                    floodlightRangeM = 65.0f,
                    floodlightSpotAngleDeg = 78.0f,
                    exposureEv100 = 6.8f,
                    skyHdrFile = "SharedAssets/Textures/sky_night_race.hdr"
                }
            };
        }

        public static Dictionary<string, HdrpQualityTierData> BuildDefaultQualityTiers()
        {
            return new Dictionary<string, HdrpQualityTierData>(StringComparer.OrdinalIgnoreCase)
            {
                ["performance"] = new HdrpQualityTierData
                {
                    id = "performance", renderScale = 1.0f, antiAliasing = "SMAA",
                    shadowResolution = 2048, shadowCascades = 2, shadowDistanceM = 90.0f,
                    ssao = false, ssr = false, ssgi = false, rayTracing = false,
                    volumetricFog = false, volumetricClouds = false, contactShadows = false,
                    planarReflection = false, clearCoat = false, lodBias = 0.8f,
                    mirrorResolution = 256, mirrorRefreshHz = 20
                },
                ["balanced"] = new HdrpQualityTierData
                {
                    id = "balanced", renderScale = 1.0f, antiAliasing = "TAA",
                    shadowResolution = 2048, shadowCascades = 4, shadowDistanceM = 160.0f,
                    ssao = true, ssr = true, ssgi = false, rayTracing = false,
                    volumetricFog = true, volumetricClouds = false, contactShadows = true,
                    planarReflection = true, clearCoat = true, lodBias = 1.0f,
                    mirrorResolution = 384, mirrorRefreshHz = 30
                },
                ["quality"] = new HdrpQualityTierData
                {
                    id = "quality", renderScale = 1.0f, antiAliasing = "TAA_High",
                    shadowResolution = 4096, shadowCascades = 4, shadowDistanceM = 240.0f,
                    ssao = true, ssr = true, ssgi = true, rayTracing = false,
                    volumetricFog = true, volumetricClouds = true, contactShadows = true,
                    planarReflection = true, clearCoat = true, lodBias = 1.35f,
                    mirrorResolution = 512, mirrorRefreshHz = 60
                },
                ["ultra"] = new HdrpQualityTierData
                {
                    id = "ultra", renderScale = 1.0f, antiAliasing = "TAA_High",
                    shadowResolution = 4096, shadowCascades = 4, shadowDistanceM = 320.0f,
                    ssao = true, ssr = true, ssgi = true, rayTracing = true,
                    volumetricFog = true, volumetricClouds = true, contactShadows = true,
                    planarReflection = true, clearCoat = true, lodBias = 1.6f,
                    mirrorResolution = 512, mirrorRefreshHz = 60
                }
            };
        }

        public static List<TeamLiveryData> BuildDefaultTeamsLiveries()
        {
            return new List<TeamLiveryData>
            {
                new TeamLiveryData { id = 1, name = "Apex Sovereign GP", primaryRgb = new Color(0.78f, 0.08f, 0.11f), secondaryRgb = new Color(0.10f, 0.11f, 0.13f), accentRgb = new Color(0.96f, 0.80f, 0.22f), glossRatio = 0.85f, numbers = new[] { 1, 11 } },
                new TeamLiveryData { id = 2, name = "Veloce Dynamics", primaryRgb = new Color(0.05f, 0.24f, 0.56f), secondaryRgb = new Color(0.92f, 0.94f, 0.96f), accentRgb = new Color(0.12f, 0.80f, 0.88f), glossRatio = 0.75f, numbers = new[] { 4, 24 } },
                new TeamLiveryData { id = 3, name = "Solaris Motorsport", primaryRgb = new Color(0.94f, 0.42f, 0.04f), secondaryRgb = new Color(0.09f, 0.10f, 0.12f), accentRgb = new Color(0.14f, 0.68f, 0.92f), glossRatio = 0.70f, numbers = new[] { 7, 17 } },
                new TeamLiveryData { id = 4, name = "Silvercrest Works", primaryRgb = new Color(0.74f, 0.77f, 0.80f), secondaryRgb = new Color(0.07f, 0.09f, 0.11f), accentRgb = new Color(0.04f, 0.76f, 0.68f), glossRatio = 0.92f, numbers = new[] { 9, 19 } },
                new TeamLiveryData { id = 5, name = "Verdant Aero", primaryRgb = new Color(0.03f, 0.34f, 0.25f), secondaryRgb = new Color(0.08f, 0.10f, 0.09f), accentRgb = new Color(0.78f, 0.90f, 0.14f), glossRatio = 0.88f, numbers = new[] { 14, 28 } },
                new TeamLiveryData { id = 6, name = "Kronos Racing", primaryRgb = new Color(0.12f, 0.14f, 0.28f), secondaryRgb = new Color(0.85f, 0.12f, 0.18f), accentRgb = new Color(0.96f, 0.72f, 0.08f), glossRatio = 0.35f, numbers = new[] { 21, 33 } },
                new TeamLiveryData { id = 7, name = "Nordic Pulse", primaryRgb = new Color(0.91f, 0.93f, 0.96f), secondaryRgb = new Color(0.08f, 0.16f, 0.36f), accentRgb = new Color(0.88f, 0.14f, 0.24f), glossRatio = 0.80f, numbers = new[] { 27, 47 } },
                new TeamLiveryData { id = 8, name = "Obsidian Works", primaryRgb = new Color(0.11f, 0.11f, 0.12f), secondaryRgb = new Color(0.22f, 0.23f, 0.25f), accentRgb = new Color(0.95f, 0.26f, 0.42f), glossRatio = 0.25f, numbers = new[] { 44, 55 } },
                new TeamLiveryData { id = 9, name = "Aurelia Scuderia", primaryRgb = new Color(0.88f, 0.68f, 0.08f), secondaryRgb = new Color(0.10f, 0.10f, 0.11f), accentRgb = new Color(0.94f, 0.94f, 0.94f), glossRatio = 0.85f, numbers = new[] { 63, 73 } },
                new TeamLiveryData { id = 10, name = "Cobalt Stratos", primaryRgb = new Color(0.10f, 0.44f, 0.82f), secondaryRgb = new Color(0.90f, 0.24f, 0.56f), accentRgb = new Color(0.96f, 0.96f, 0.98f), glossRatio = 0.78f, numbers = new[] { 77, 87 } },
                new TeamLiveryData { id = 11, name = "Helios Prototype", primaryRgb = new Color(0.36f, 0.12f, 0.48f), secondaryRgb = new Color(0.10f, 0.11f, 0.13f), accentRgb = new Color(0.20f, 0.92f, 0.62f), glossRatio = 0.65f, numbers = new[] { 88, 99 } }
            };
        }

        public static BenchmarkMatrixConfig BuildDefaultBenchmarkMatrix()
        {
            var cfg = new BenchmarkMatrixConfig();
            cfg.scenarios["single_tt"] = new ScenarioConfig { id = "single_tt", cars = 1, startDistM = 0.0f };
            cfg.scenarios["pack_5"] = new ScenarioConfig { id = "pack_5", cars = 5, startDistM = 0.0f };
            cfg.scenarios["pack_10"] = new ScenarioConfig { id = "pack_10", cars = 10, startDistM = 0.0f };
            cfg.scenarios["grid_22"] = new ScenarioConfig { id = "grid_22", cars = 22, startDistM = 0.0f };
            cfg.scenarios["pit_complex"] = new ScenarioConfig { id = "pit_complex", cars = 22, startDistM = 2020.0f };
            cfg.scenarios["showcase"] = new ScenarioConfig { id = "showcase", cars = 1, startDistM = 30.0f };

            cfg.screenshotPlan.AddRange(new[]
            {
                new ScreenshotShotSpec { id = "01_sunny_cockpit", weather = "sunny_noon", camera = "cockpit", cars = 1, trackDistM = 180f },
                new ScreenshotShotSpec { id = "02_sunny_tcam", weather = "sunny_noon", camera = "tcam", cars = 1, trackDistM = 180f },
                new ScreenshotShotSpec { id = "03_sunny_chase", weather = "sunny_noon", camera = "chase", cars = 1, trackDistM = 180f },
                new ScreenshotShotSpec { id = "04_car_showcase", weather = "sunny_noon", camera = "showcase", cars = 1, trackDistM = 30f },
                new ScreenshotShotSpec { id = "05_sunset_straight", weather = "sunset_dusk", camera = "tcam", cars = 1, trackDistM = 260f },
                new ScreenshotShotSpec { id = "06_tree_shadows", weather = "sunny_noon", camera = "tcam", cars = 1, trackDistM = 980f },
                new ScreenshotShotSpec { id = "07_wet_track", weather = "overcast_wet", camera = "tcam", cars = 5, trackDistM = 240f },
                new ScreenshotShotSpec { id = "08_night_race", weather = "night_race", camera = "tcam", cars = 10, trackDistM = 2120f },
                new ScreenshotShotSpec { id = "09_grid_22_start", weather = "sunny_noon", camera = "tcam", cars = 22, trackDistM = 15f },
                new ScreenshotShotSpec { id = "10_high_speed_320", weather = "sunny_noon", camera = "tcam", cars = 5, trackDistM = 520f }
            });
            return cfg;
        }

        // =====================================================================
        // Helper Extractors
        // =====================================================================

        private static Dictionary<string, object> GetDict(Dictionary<string, object> d, string key)
        {
            return (d != null && d.TryGetValue(key, out object v)) ? v as Dictionary<string, object> : null;
        }

        private static List<object> GetList(Dictionary<string, object> d, string key)
        {
            return (d != null && d.TryGetValue(key, out object v)) ? v as List<object> : null;
        }

        private static string GetString(Dictionary<string, object> d, string key, string fallback)
        {
            if (d != null && d.TryGetValue(key, out object v) && v != null)
            {
                return Convert.ToString(v, CultureInfo.InvariantCulture);
            }

            return fallback;
        }

        private static float GetFloat(Dictionary<string, object> d, string key, float fallback)
        {
            if (d != null && d.TryGetValue(key, out object v) && v != null)
            {
                return ToFloat(v, fallback);
            }

            return fallback;
        }

        private static int GetInt(Dictionary<string, object> d, string key, int fallback)
        {
            if (d != null && d.TryGetValue(key, out object v) && v != null)
            {
                return ToInt(v, fallback);
            }

            return fallback;
        }

        private static bool GetBool(Dictionary<string, object> d, string key, bool fallback)
        {
            if (d != null && d.TryGetValue(key, out object v) && v != null)
            {
                if (v is bool b) return b;
                if (bool.TryParse(v.ToString(), out bool parsed)) return parsed;
            }

            return fallback;
        }

        private static Vector3 GetVector3(Dictionary<string, object> d, string key, Vector3 fallback)
        {
            var list = GetList(d, key);
            if (list != null && list.Count >= 3)
            {
                return new Vector3(
                    ToFloat(list[0], fallback.x),
                    ToFloat(list[1], fallback.y),
                    ToFloat(list[2], fallback.z));
            }

            return fallback;
        }

        private static Color GetColor(Dictionary<string, object> d, string key, Color fallback)
        {
            var list = GetList(d, key);
            if (list != null && list.Count >= 3)
            {
                return new Color(
                    ToFloat(list[0], fallback.r),
                    ToFloat(list[1], fallback.g),
                    ToFloat(list[2], fallback.b),
                    list.Count >= 4 ? ToFloat(list[3], 1.0f) : 1.0f);
            }

            return fallback;
        }

        private static float ToFloat(object v, float fallback)
        {
            if (v is double dd) return (float)dd;
            if (v is long ll) return ll;
            if (v is float ff) return ff;
            if (v is int ii) return ii;
            if (float.TryParse(Convert.ToString(v, CultureInfo.InvariantCulture), NumberStyles.Float, CultureInfo.InvariantCulture, out float f))
            {
                return f;
            }

            return fallback;
        }

        private static int ToInt(object v, int fallback)
        {
            if (v is long ll) return (int)ll;
            if (v is int ii) return ii;
            if (v is double dd) return Mathf.RoundToInt((float)dd);
            if (int.TryParse(Convert.ToString(v, CultureInfo.InvariantCulture), NumberStyles.Integer, CultureInfo.InvariantCulture, out int i))
            {
                return i;
            }

            return fallback;
        }
    }
}
