using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using UnityEngine;

namespace FormulaBenchmark.URP
{
    public static class ConfigPathResolver
    {
        public static string ResolveConfigFile(string fileName)
        {
            string streamingPath = Path.Combine(Application.streamingAssetsPath, "Configs", fileName);
            if (File.Exists(streamingPath))
            {
                return streamingPath;
            }

            string repoConfigs = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "Configs", fileName));
            if (File.Exists(repoConfigs))
            {
                return repoConfigs;
            }

            string buildAdjacentConfigs = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "..", "Configs", fileName));
            if (File.Exists(buildAdjacentConfigs))
            {
                return buildAdjacentConfigs;
            }

            return streamingPath;
        }

        public static string ResolveCircuitDataFile()
        {
            string streamingPath = Path.Combine(Application.streamingAssetsPath, "Tracks", "circuit_data.json");
            if (File.Exists(streamingPath))
            {
                return streamingPath;
            }

            string repoTrack = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "SharedAssets", "Tracks", "circuit_data.json"));
            if (File.Exists(repoTrack))
            {
                return repoTrack;
            }

            string buildAdjacentTrack = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "..", "..", "SharedAssets", "Tracks", "circuit_data.json"));
            if (File.Exists(buildAdjacentTrack))
            {
                return buildAdjacentTrack;
            }

            return streamingPath;
        }
    }

    internal static class JsonHelper
    {
        public static Dictionary<string, object> AsDict(object obj) => obj as Dictionary<string, object>;
        public static List<object> AsList(object obj) => obj as List<object>;

        public static string GetString(Dictionary<string, object> dict, string key, string fallback = "")
        {
            if (dict != null && dict.TryGetValue(key, out object val) && val != null)
            {
                return Convert.ToString(val, CultureInfo.InvariantCulture);
            }
            return fallback;
        }

        public static float GetFloat(Dictionary<string, object> dict, string key, float fallback = 0f)
        {
            if (dict != null && dict.TryGetValue(key, out object val) && val != null)
            {
                return Convert.ToSingle(val, CultureInfo.InvariantCulture);
            }
            return fallback;
        }

        public static int GetInt(Dictionary<string, object> dict, string key, int fallback = 0)
        {
            if (dict != null && dict.TryGetValue(key, out object val) && val != null)
            {
                return Convert.ToInt32(val, CultureInfo.InvariantCulture);
            }
            return fallback;
        }

        public static bool GetBool(Dictionary<string, object> dict, string key, bool fallback = false)
        {
            if (dict != null && dict.TryGetValue(key, out object val) && val != null)
            {
                if (val is bool b)
                {
                    return b;
                }
                if (bool.TryParse(val.ToString(), out bool parsed))
                {
                    return parsed;
                }
                return Convert.ToInt32(val, CultureInfo.InvariantCulture) != 0;
            }
            return fallback;
        }

        public static Vector3 GetVector3(Dictionary<string, object> dict, string key, Vector3 fallback)
        {
            if (dict != null && dict.TryGetValue(key, out object val) && val is List<object> list && list.Count >= 3)
            {
                return new Vector3(
                    Convert.ToSingle(list[0], CultureInfo.InvariantCulture),
                    Convert.ToSingle(list[1], CultureInfo.InvariantCulture),
                    Convert.ToSingle(list[2], CultureInfo.InvariantCulture));
            }
            return fallback;
        }

        public static Vector3 GetScaleVector3(Dictionary<string, object> dict, string key, Vector3 fallback)
        {
            if (dict != null && dict.TryGetValue(key, out object val) && val != null)
            {
                if (val is List<object> list && list.Count >= 3)
                {
                    return new Vector3(
                        Convert.ToSingle(list[0], CultureInfo.InvariantCulture),
                        Convert.ToSingle(list[1], CultureInfo.InvariantCulture),
                        Convert.ToSingle(list[2], CultureInfo.InvariantCulture));
                }
                float uniform = Convert.ToSingle(val, CultureInfo.InvariantCulture);
                return new Vector3(uniform, uniform, uniform);
            }
            return fallback;
        }

        public static Color GetColorRgb(Dictionary<string, object> dict, string key, Color fallback)
        {
            if (dict != null && dict.TryGetValue(key, out object val) && val is List<object> list && list.Count >= 3)
            {
                return new Color(
                    Convert.ToSingle(list[0], CultureInfo.InvariantCulture),
                    Convert.ToSingle(list[1], CultureInfo.InvariantCulture),
                    Convert.ToSingle(list[2], CultureInfo.InvariantCulture),
                    1.0f);
            }
            return fallback;
        }
    }

    // -------------------------------------------------------------------------
    // circuit_data.json (matches Configs/circuit_data_schema.json)
    // -------------------------------------------------------------------------
    [Serializable]
    public class CircuitData
    {
        [NonSerialized] internal bool loadedFromFile;
        public string name = "Apex Sovereign Circuit";
        public float total_length_m = 2250f;
        public float main_straight_length_m = 680f;
        public float road_width_m = 13.0f;
        public int sector_count = 6;
        public List<TrackSectorData> sectors = new List<TrackSectorData>();
        public List<TrackSampleData> samples = new List<TrackSampleData>();
        public TrackPropsCollection props = new TrackPropsCollection();
        public List<GridSlotData> grid_slots = new List<GridSlotData>();

        public static CircuitData LoadFromFile(string path)
        {
            if (!File.Exists(path))
            {
                return null;
            }
            var circuit = Parse(File.ReadAllText(path));
            if (circuit != null) circuit.loadedFromFile = true;
            return circuit;
        }

        public static CircuitData Parse(string json)
        {
            var root = JsonHelper.AsDict(MiniJson.Deserialize(json));
            if (root == null)
            {
                return null;
            }

            var data = new CircuitData
            {
                name = JsonHelper.GetString(root, "name", "Apex Sovereign Circuit"),
                total_length_m = JsonHelper.GetFloat(root, "total_length_m", 2250f),
                main_straight_length_m = JsonHelper.GetFloat(root, "main_straight_length_m", 680f),
                road_width_m = JsonHelper.GetFloat(root, "road_width_m", 13.0f),
                sector_count = JsonHelper.GetInt(root, "sector_count", 6)
            };

            var sectorsList = JsonHelper.AsList(root.ContainsKey("sectors") ? root["sectors"] : null);
            if (sectorsList != null)
            {
                foreach (object item in sectorsList)
                {
                    var d = JsonHelper.AsDict(item);
                    if (d == null) continue;
                    data.sectors.Add(new TrackSectorData
                    {
                        id = JsonHelper.GetInt(d, "id"),
                        name = JsonHelper.GetString(d, "name"),
                        start_dist_m = JsonHelper.GetFloat(d, "start_dist_m"),
                        end_dist_m = JsonHelper.GetFloat(d, "end_dist_m"),
                        asphalt_mesh = JsonHelper.GetString(d, "asphalt_mesh"),
                        kerbs_mesh = JsonHelper.GetString(d, "kerbs_mesh"),
                        runoff_mesh = JsonHelper.GetString(d, "runoff_mesh"),
                        barriers_mesh = JsonHelper.GetString(d, "barriers_mesh"),
                        bounds_center = JsonHelper.GetVector3(d, "bounds_center", Vector3.zero),
                        bounds_radius_m = JsonHelper.GetFloat(d, "bounds_radius_m", 150f)
                    });
                }
            }

            var samplesList = JsonHelper.AsList(root.ContainsKey("samples") ? root["samples"] : null);
            if (samplesList != null)
            {
                data.samples.Capacity = samplesList.Count;
                foreach (object item in samplesList)
                {
                    var d = JsonHelper.AsDict(item);
                    if (d == null) continue;
                    data.samples.Add(new TrackSampleData
                    {
                        dist_m = JsonHelper.GetFloat(d, "dist_m"),
                        pos = JsonHelper.GetVector3(d, "pos", Vector3.zero),
                        tangent = JsonHelper.GetVector3(d, "tangent", Vector3.forward),
                        normal = JsonHelper.GetVector3(d, "normal", Vector3.up),
                        right = JsonHelper.GetVector3(d, "right", Vector3.right),
                        width_m = JsonHelper.GetFloat(d, "width_m", data.road_width_m),
                        banking_deg = JsonHelper.GetFloat(d, "banking_deg"),
                        curvature = JsonHelper.GetFloat(d, "curvature"),
                        raceline_offset_m = JsonHelper.GetFloat(d, "raceline_offset_m"),
                        target_speed_kmh = JsonHelper.GetFloat(d, "target_speed_kmh", 180f),
                        steer_angle_deg = JsonHelper.GetFloat(d, "steer_angle_deg"),
                        sector_id = JsonHelper.GetInt(d, "sector_id")
                    });
                }
            }

            var propsDict = JsonHelper.AsDict(root.ContainsKey("props") ? root["props"] : null);
            if (propsDict != null)
            {
                ParseSimpleProps(propsDict, "pit_buildings", data.props.pit_buildings);
                ParseSimpleProps(propsDict, "grandstands", data.props.grandstands);
                ParseSimpleProps(propsDict, "gantries", data.props.gantries);

                var floodList = JsonHelper.AsList(propsDict.ContainsKey("floodlights") ? propsDict["floodlights"] : null);
                if (floodList != null)
                {
                    foreach (object item in floodList)
                    {
                        var d = JsonHelper.AsDict(item);
                        if (d == null) continue;
                        data.props.floodlights.Add(new FloodlightPropData
                        {
                            mesh = JsonHelper.GetString(d, "mesh"),
                            pos = JsonHelper.GetVector3(d, "pos", Vector3.zero),
                            yaw_deg = JsonHelper.GetFloat(d, "yaw_deg"),
                            light_pos = JsonHelper.GetVector3(d, "light_pos", Vector3.zero),
                            light_dir = JsonHelper.GetVector3(d, "light_dir", Vector3.down),
                            sector_id = JsonHelper.GetInt(d, "sector_id")
                        });
                    }
                }

                var treeList = JsonHelper.AsList(propsDict.ContainsKey("trees") ? propsDict["trees"] : null);
                if (treeList != null)
                {
                    foreach (object item in treeList)
                    {
                        var d = JsonHelper.AsDict(item);
                        if (d == null) continue;
                        data.props.trees.Add(new TreePropData
                        {
                            mesh_lod0 = JsonHelper.GetString(d, "mesh_lod0"),
                            mesh_lod1 = JsonHelper.GetString(d, "mesh_lod1"),
                            mesh_lod2 = JsonHelper.GetString(d, "mesh_lod2"),
                            variant = JsonHelper.GetString(d, "variant", "conifer"),
                            pos = JsonHelper.GetVector3(d, "pos", Vector3.zero),
                            yaw_deg = JsonHelper.GetFloat(d, "yaw_deg"),
                            scale = JsonHelper.GetFloat(d, "scale", 1f),
                            sector_id = JsonHelper.GetInt(d, "sector_id")
                        });
                    }
                }

                var brakeList = JsonHelper.AsList(propsDict.ContainsKey("brake_boards") ? propsDict["brake_boards"] : null);
                if (brakeList != null)
                {
                    foreach (object item in brakeList)
                    {
                        var d = JsonHelper.AsDict(item);
                        if (d == null) continue;
                        data.props.brake_boards.Add(new BrakeBoardPropData
                        {
                            mesh = JsonHelper.GetString(d, "mesh"),
                            distance_label = JsonHelper.GetString(d, "distance_label", "100"),
                            pos = JsonHelper.GetVector3(d, "pos", Vector3.zero),
                            yaw_deg = JsonHelper.GetFloat(d, "yaw_deg"),
                            sector_id = JsonHelper.GetInt(d, "sector_id")
                        });
                    }
                }

                var billList = JsonHelper.AsList(propsDict.ContainsKey("billboards") ? propsDict["billboards"] : null);
                if (billList != null)
                {
                    foreach (object item in billList)
                    {
                        var d = JsonHelper.AsDict(item);
                        if (d == null) continue;
                        data.props.billboards.Add(new BillboardPropData
                        {
                            mesh = JsonHelper.GetString(d, "mesh"),
                            sponsor_idx = JsonHelper.GetInt(d, "sponsor_idx"),
                            pos = JsonHelper.GetVector3(d, "pos", Vector3.zero),
                            yaw_deg = JsonHelper.GetFloat(d, "yaw_deg"),
                            sector_id = JsonHelper.GetInt(d, "sector_id")
                        });
                    }
                }

                var probeList = JsonHelper.AsList(propsDict.ContainsKey("reflection_probes") ? propsDict["reflection_probes"] : null);
                if (probeList != null)
                {
                    foreach (object item in probeList)
                    {
                        var d = JsonHelper.AsDict(item);
                        if (d == null) continue;
                        data.props.reflection_probes.Add(new ReflectionProbePropData
                        {
                            id = JsonHelper.GetString(d, "id"),
                            pos = JsonHelper.GetVector3(d, "pos", Vector3.zero),
                            box_size = JsonHelper.GetVector3(d, "box_size", new Vector3(45f, 18f, 90f)),
                            sector_id = JsonHelper.GetInt(d, "sector_id")
                        });
                    }
                }
            }

            var gridList = JsonHelper.AsList(root.ContainsKey("grid_slots") ? root["grid_slots"] : null);
            if (gridList != null)
            {
                foreach (object item in gridList)
                {
                    var d = JsonHelper.AsDict(item);
                    if (d == null) continue;
                    data.grid_slots.Add(new GridSlotData
                    {
                        slot_idx = JsonHelper.GetInt(d, "slot_idx"),
                        dist_m = JsonHelper.GetFloat(d, "dist_m"),
                        lateral_offset_m = JsonHelper.GetFloat(d, "lateral_offset_m"),
                        team_id = JsonHelper.GetInt(d, "team_id", 1),
                        car_number = JsonHelper.GetInt(d, "car_number", 1)
                    });
                }
            }

            return data;
        }

        private static void ParseSimpleProps(Dictionary<string, object> propsDict, string key, List<TrackPropPlacementData> target)
        {
            var list = JsonHelper.AsList(propsDict.ContainsKey(key) ? propsDict[key] : null);
            if (list == null) return;
            foreach (object item in list)
            {
                var d = JsonHelper.AsDict(item);
                if (d == null) continue;
                target.Add(new TrackPropPlacementData
                {
                    mesh = JsonHelper.GetString(d, "mesh"),
                    pos = JsonHelper.GetVector3(d, "pos", Vector3.zero),
                    yaw_deg = JsonHelper.GetFloat(d, "yaw_deg"),
                    scale = JsonHelper.GetScaleVector3(d, "scale", Vector3.one),
                    sector_id = JsonHelper.GetInt(d, "sector_id")
                });
            }
        }
    }

    [Serializable]
    public class TrackSectorData
    {
        public int id;
        public string name;
        public float start_dist_m;
        public float end_dist_m;
        public string asphalt_mesh;
        public string kerbs_mesh;
        public string runoff_mesh;
        public string barriers_mesh;
        public Vector3 bounds_center;
        public float bounds_radius_m;
    }

    [Serializable]
    public class TrackSampleData
    {
        public float dist_m;
        public Vector3 pos;
        public Vector3 tangent;
        public Vector3 normal;
        public Vector3 right;
        public float width_m;
        public float banking_deg;
        public float curvature;
        public float raceline_offset_m;
        public float target_speed_kmh;
        public float steer_angle_deg;
        public int sector_id;
    }

    [Serializable]
    public class TrackPropsCollection
    {
        public List<TrackPropPlacementData> pit_buildings = new List<TrackPropPlacementData>();
        public List<TrackPropPlacementData> grandstands = new List<TrackPropPlacementData>();
        public List<TrackPropPlacementData> gantries = new List<TrackPropPlacementData>();
        public List<FloodlightPropData> floodlights = new List<FloodlightPropData>();
        public List<TreePropData> trees = new List<TreePropData>();
        public List<BrakeBoardPropData> brake_boards = new List<BrakeBoardPropData>();
        public List<BillboardPropData> billboards = new List<BillboardPropData>();
        public List<ReflectionProbePropData> reflection_probes = new List<ReflectionProbePropData>();
    }

    [Serializable]
    public class TrackPropPlacementData
    {
        public string mesh;
        public Vector3 pos;
        public float yaw_deg;
        public Vector3 scale = Vector3.one;
        public int sector_id;
    }

    [Serializable]
    public class FloodlightPropData
    {
        public string mesh;
        public Vector3 pos;
        public float yaw_deg;
        public Vector3 light_pos;
        public Vector3 light_dir;
        public int sector_id;
    }

    [Serializable]
    public class TreePropData
    {
        public string mesh_lod0;
        public string mesh_lod1;
        public string mesh_lod2;
        public string variant;
        public Vector3 pos;
        public float yaw_deg;
        public float scale = 1f;
        public int sector_id;
    }

    [Serializable]
    public class BrakeBoardPropData
    {
        public string mesh;
        public string distance_label;
        public Vector3 pos;
        public float yaw_deg;
        public int sector_id;
    }

    [Serializable]
    public class BillboardPropData
    {
        public string mesh;
        public int sponsor_idx;
        public Vector3 pos;
        public float yaw_deg;
        public int sector_id;
    }

    [Serializable]
    public class ReflectionProbePropData
    {
        public string id;
        public Vector3 pos;
        public Vector3 box_size;
        public int sector_id;
    }

    [Serializable]
    public class GridSlotData
    {
        public int slot_idx;
        public float dist_m;
        public float lateral_offset_m;
        public int team_id;
        public int car_number;
    }

    // -------------------------------------------------------------------------
    // cameras.json
    // -------------------------------------------------------------------------
    [Serializable]
    public class CameraConfigData
    {
        public float near_clip_m = 0.08f;
        public float far_clip_m = 2500.0f;
        public string primary_benchmark_camera = "tcam";
        public Dictionary<string, CameraPresetData> cameras = new Dictionary<string, CameraPresetData>(StringComparer.OrdinalIgnoreCase);

        public static CameraConfigData LoadDefaultOrFile()
        {
            string path = ConfigPathResolver.ResolveConfigFile("cameras.json");
            if (File.Exists(path))
            {
                var parsed = Parse(File.ReadAllText(path));
                if (parsed != null) return parsed;
            }
            return CreateContractDefaults();
        }

        public static CameraConfigData Parse(string json)
        {
            var root = JsonHelper.AsDict(MiniJson.Deserialize(json));
            if (root == null) return null;

            var cfg = new CameraConfigData();
            var clips = JsonHelper.AsDict(root.ContainsKey("clip_planes_m") ? root["clip_planes_m"] : null);
            if (clips != null)
            {
                cfg.near_clip_m = JsonHelper.GetFloat(clips, "near", 0.08f);
                cfg.far_clip_m = JsonHelper.GetFloat(clips, "far", 2500.0f);
            }
            cfg.primary_benchmark_camera = JsonHelper.GetString(root, "primary_benchmark_camera", "tcam");

            var camsDict = JsonHelper.AsDict(root.ContainsKey("cameras") ? root["cameras"] : null);
            if (camsDict != null)
            {
                foreach (var kvp in camsDict)
                {
                    var d = JsonHelper.AsDict(kvp.Value);
                    if (d == null) continue;
                    var preset = new CameraPresetData
                    {
                        id = kvp.Key,
                        display_name = JsonHelper.GetString(d, "display_name", kvp.Key),
                        mount = JsonHelper.GetString(d, "mount", "car_local"),
                        local_position_m = JsonHelper.GetVector3(d, "local_position_m", new Vector3(0f, 1.08f, -0.35f)),
                        local_euler_deg = JsonHelper.GetVector3(d, "local_euler_deg", new Vector3(6.5f, 0f, 0f)),
                        vertical_fov_deg = JsonHelper.GetFloat(d, "vertical_fov_deg", 48f),
                        follow_damping = JsonHelper.GetFloat(d, "follow_damping", 0f),
                        orbit_radius_m = JsonHelper.GetFloat(d, "orbit_radius_m", 4.6f),
                        orbit_height_m = JsonHelper.GetFloat(d, "orbit_height_m", 1.15f),
                        look_target_offset_m = JsonHelper.GetVector3(d, "look_target_offset_m", new Vector3(0f, 0.48f, 0.20f)),
                        initial_azimuth_deg = JsonHelper.GetFloat(d, "initial_azimuth_deg", 38f),
                        orbit_speed_deg_per_s = JsonHelper.GetFloat(d, "orbit_speed_deg_per_s", 12f)
                    };

                    var anchors = JsonHelper.AsList(d.ContainsKey("anchors") ? d["anchors"] : null);
                    if (anchors != null)
                    {
                        foreach (object a in anchors)
                        {
                            var ad = JsonHelper.AsDict(a);
                            if (ad == null) continue;
                            preset.anchors.Add(new TracksideAnchorData
                            {
                                id = JsonHelper.GetString(ad, "id"),
                                track_dist_m = JsonHelper.GetFloat(ad, "track_dist_m"),
                                lateral_offset_m = JsonHelper.GetFloat(ad, "lateral_offset_m"),
                                height_m = JsonHelper.GetFloat(ad, "height_m", 4.2f),
                                trigger_start_m = JsonHelper.GetFloat(ad, "trigger_start_m"),
                                trigger_end_m = JsonHelper.GetFloat(ad, "trigger_end_m")
                            });
                        }
                    }

                    cfg.cameras[kvp.Key] = preset;
                }
            }

            return cfg;
        }

        public static CameraConfigData CreateContractDefaults()
        {
            var cfg = new CameraConfigData();
            cfg.cameras["tcam"] = new CameraPresetData
            {
                id = "tcam", display_name = "T-Cam Onboard", mount = "car_local",
                local_position_m = new Vector3(0f, 1.08f, -0.35f),
                local_euler_deg = new Vector3(6.5f, 0f, 0f), vertical_fov_deg = 48f
            };
            cfg.cameras["cockpit"] = new CameraPresetData
            {
                id = "cockpit", display_name = "Driver Cockpit Eye", mount = "car_local",
                local_position_m = new Vector3(0f, 0.64f, 0.08f),
                local_euler_deg = new Vector3(2.0f, 0f, 0f), vertical_fov_deg = 54f
            };
            cfg.cameras["chase"] = new CameraPresetData
            {
                id = "chase", display_name = "Third-Person Chase", mount = "car_local_smoothed",
                local_position_m = new Vector3(0f, 1.55f, -5.20f),
                local_euler_deg = new Vector3(8.0f, 0f, 0f), vertical_fov_deg = 52f, follow_damping = 0f
            };
            var trackside = new CameraPresetData
            {
                id = "trackside", display_name = "Trackside Broadcast Fixed", mount = "world_track_anchored",
                vertical_fov_deg = 28f
            };
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_start_finish", track_dist_m = 120f, lateral_offset_m = 16f, height_m = 4.2f, trigger_start_m = 0f, trigger_end_m = 450f });
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_highspeed_s", track_dist_m = 920f, lateral_offset_m = -18f, height_m = 5.5f, trigger_start_m = 450f, trigger_end_m = 1250f });
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_hairpin", track_dist_m = 1580f, lateral_offset_m = 15f, height_m = 3.5f, trigger_start_m = 1250f, trigger_end_m = 1850f });
            trackside.anchors.Add(new TracksideAnchorData { id = "cam_pit_exit", track_dist_m = 2050f, lateral_offset_m = -16f, height_m = 6.0f, trigger_start_m = 1850f, trigger_end_m = 2600f });
            cfg.cameras["trackside"] = trackside;
            cfg.cameras["showcase"] = new CameraPresetData
            {
                id = "showcase", display_name = "Grid Car Showcase Orbit", mount = "car_orbit",
                orbit_radius_m = 4.6f, orbit_height_m = 1.15f, look_target_offset_m = new Vector3(0f, 0.48f, 0.20f),
                initial_azimuth_deg = 38f, orbit_speed_deg_per_s = 12f, vertical_fov_deg = 38f
            };
            return cfg;
        }
    }

    [Serializable]
    public class CameraPresetData
    {
        public string id;
        public string display_name;
        public string mount;
        public Vector3 local_position_m;
        public Vector3 local_euler_deg;
        public float vertical_fov_deg = 48f;
        public float follow_damping = 0f;
        public float orbit_radius_m = 4.6f;
        public float orbit_height_m = 1.15f;
        public Vector3 look_target_offset_m = new Vector3(0f, 0.48f, 0.20f);
        public float initial_azimuth_deg = 38f;
        public float orbit_speed_deg_per_s = 12f;
        public List<TracksideAnchorData> anchors = new List<TracksideAnchorData>();
    }

    [Serializable]
    public class TracksideAnchorData
    {
        public string id;
        public float track_dist_m;
        public float lateral_offset_m;
        public float height_m;
        public float trigger_start_m;
        public float trigger_end_m;
    }

    // -------------------------------------------------------------------------
    // weather_presets.json
    // -------------------------------------------------------------------------
    [Serializable]
    public class WeatherConfigData
    {
        public Dictionary<string, WeatherPresetData> presets = new Dictionary<string, WeatherPresetData>(StringComparer.OrdinalIgnoreCase);

        public static WeatherConfigData LoadDefaultOrFile()
        {
            string path = ConfigPathResolver.ResolveConfigFile("weather_presets.json");
            if (File.Exists(path))
            {
                var parsed = Parse(File.ReadAllText(path));
                if (parsed != null && parsed.presets.Count > 0) return parsed;
            }
            return CreateContractDefaults();
        }

        public static WeatherConfigData Parse(string json)
        {
            var root = JsonHelper.AsDict(MiniJson.Deserialize(json));
            if (root == null) return null;

            var cfg = new WeatherConfigData();
            var presetsDict = JsonHelper.AsDict(root.ContainsKey("presets") ? root["presets"] : null);
            if (presetsDict != null)
            {
                foreach (var kvp in presetsDict)
                {
                    var d = JsonHelper.AsDict(kvp.Value);
                    if (d == null) continue;
                    cfg.presets[kvp.Key] = new WeatherPresetData
                    {
                        id = kvp.Key,
                        display_name = JsonHelper.GetString(d, "display_name", kvp.Key),
                        sun_elevation_deg = JsonHelper.GetFloat(d, "sun_elevation_deg", 58f),
                        sun_azimuth_deg = JsonHelper.GetFloat(d, "sun_azimuth_deg", 145f),
                        sun_color_kelvin = JsonHelper.GetFloat(d, "sun_color_kelvin", 5800f),
                        sun_color_rgb = JsonHelper.GetColorRgb(d, "sun_color_rgb", Color.white),
                        sun_intensity_lux = JsonHelper.GetFloat(d, "sun_intensity_lux", 95000f),
                        urp_directional_intensity = JsonHelper.GetFloat(d, "urp_directional_intensity", 3.2f),
                        sky_intensity_multiplier = JsonHelper.GetFloat(d, "sky_intensity_multiplier", 1.0f),
                        ambient_color_rgb = JsonHelper.GetColorRgb(d, "ambient_color_rgb", new Color(0.46f, 0.62f, 0.85f)),
                        fog_enabled = JsonHelper.GetBool(d, "fog_enabled", true),
                        fog_density = JsonHelper.GetFloat(d, "fog_density", 0.00025f),
                        fog_color_rgb = JsonHelper.GetColorRgb(d, "fog_color_rgb", new Color(0.72f, 0.82f, 0.94f)),
                        cloud_coverage = JsonHelper.GetFloat(d, "cloud_coverage", 0.22f),
                        wetness = JsonHelper.GetFloat(d, "wetness", 0.0f),
                        puddle_level = JsonHelper.GetFloat(d, "puddle_level", 0.0f),
                        track_lights_on = JsonHelper.GetBool(d, "track_lights_on", false),
                        floodlight_color_kelvin = JsonHelper.GetFloat(d, "floodlight_color_kelvin", 5600f),
                        floodlight_urp_intensity = JsonHelper.GetFloat(d, "floodlight_urp_intensity", 42.0f),
                        floodlight_range_m = JsonHelper.GetFloat(d, "floodlight_range_m", 65.0f),
                        floodlight_spot_angle_deg = JsonHelper.GetFloat(d, "floodlight_spot_angle_deg", 78.0f),
                        exposure_ev100 = JsonHelper.GetFloat(d, "exposure_ev100", 14.5f),
                        urp_post_exposure = JsonHelper.GetFloat(d, "urp_post_exposure", 0.0f),
                        sky_hdr_file = JsonHelper.GetString(d, "sky_hdr_file")
                    };
                }
            }
            return cfg;
        }

        public static WeatherConfigData CreateContractDefaults()
        {
            var cfg = new WeatherConfigData();
            cfg.presets["sunny_noon"] = new WeatherPresetData
            {
                id = "sunny_noon", display_name = "Scene A: Clear Sunny Noon",
                sun_elevation_deg = 58f, sun_azimuth_deg = 145f, sun_color_kelvin = 5800f,
                sun_color_rgb = new Color(1f, 0.985f, 0.955f), urp_directional_intensity = 3.2f,
                sky_intensity_multiplier = 1.0f, ambient_color_rgb = new Color(0.46f, 0.62f, 0.85f),
                fog_enabled = true, fog_density = 0.00025f, fog_color_rgb = new Color(0.72f, 0.82f, 0.94f),
                wetness = 0f, puddle_level = 0f, track_lights_on = false, urp_post_exposure = 0.0f,
                sky_hdr_file = "SharedAssets/Textures/sky_sunny_noon.hdr"
            };
            cfg.presets["sunset_dusk"] = new WeatherPresetData
            {
                id = "sunset_dusk", display_name = "Scene B: Golden Hour Sunset",
                sun_elevation_deg = 11.5f, sun_azimuth_deg = 252f, sun_color_kelvin = 3400f,
                sun_color_rgb = new Color(1f, 0.64f, 0.36f), urp_directional_intensity = 2.1f,
                sky_intensity_multiplier = 0.72f, ambient_color_rgb = new Color(0.42f, 0.34f, 0.45f),
                fog_enabled = true, fog_density = 0.00055f, fog_color_rgb = new Color(0.85f, 0.58f, 0.40f),
                wetness = 0f, puddle_level = 0f, track_lights_on = false, urp_post_exposure = 0.15f,
                sky_hdr_file = "SharedAssets/Textures/sky_sunset_dusk.hdr"
            };
            cfg.presets["overcast_wet"] = new WeatherPresetData
            {
                id = "overcast_wet", display_name = "Scene C: Overcast Post-Rain Wet Track",
                sun_elevation_deg = 34f, sun_azimuth_deg = 190f, sun_color_kelvin = 6800f,
                sun_color_rgb = new Color(0.86f, 0.90f, 0.96f), urp_directional_intensity = 1.15f,
                sky_intensity_multiplier = 0.85f, ambient_color_rgb = new Color(0.48f, 0.52f, 0.58f),
                fog_enabled = true, fog_density = 0.0011f, fog_color_rgb = new Color(0.62f, 0.66f, 0.71f),
                wetness = 0.85f, puddle_level = 0.65f, track_lights_on = false, urp_post_exposure = 0.10f,
                sky_hdr_file = "SharedAssets/Textures/sky_overcast_wet.hdr"
            };
            cfg.presets["night_race"] = new WeatherPresetData
            {
                id = "night_race", display_name = "Scene D: Night Floodlit Circuit",
                sun_elevation_deg = -12f, sun_azimuth_deg = 280f, sun_color_kelvin = 7500f,
                sun_color_rgb = new Color(0.22f, 0.30f, 0.48f), urp_directional_intensity = 0.12f,
                sky_intensity_multiplier = 0.15f, ambient_color_rgb = new Color(0.06f, 0.08f, 0.13f),
                fog_enabled = true, fog_density = 0.00065f, fog_color_rgb = new Color(0.07f, 0.09f, 0.14f),
                wetness = 0.15f, puddle_level = 0f, track_lights_on = true,
                floodlight_color_kelvin = 5600f, floodlight_urp_intensity = 42.0f,
                floodlight_range_m = 65.0f, floodlight_spot_angle_deg = 78.0f,
                urp_post_exposure = 0.25f, sky_hdr_file = "SharedAssets/Textures/sky_night_race.hdr"
            };
            return cfg;
        }
    }

    [Serializable]
    public class WeatherPresetData
    {
        public string id;
        public string display_name;
        public float sun_elevation_deg;
        public float sun_azimuth_deg;
        public float sun_color_kelvin;
        public Color sun_color_rgb;
        public float sun_intensity_lux;
        public float urp_directional_intensity;
        public float sky_intensity_multiplier;
        public Color ambient_color_rgb;
        public bool fog_enabled;
        public float fog_density;
        public Color fog_color_rgb;
        public float cloud_coverage;
        public float wetness;
        public float puddle_level;
        public bool track_lights_on;
        public float floodlight_color_kelvin = 5600f;
        public float floodlight_urp_intensity = 42.0f;
        public float floodlight_range_m = 65.0f;
        public float floodlight_spot_angle_deg = 78.0f;
        public float exposure_ev100;
        public float urp_post_exposure;
        public string sky_hdr_file;
    }

    // -------------------------------------------------------------------------
    // quality_tiers.json
    // -------------------------------------------------------------------------
    [Serializable]
    public class QualityTiersConfigData
    {
        public Dictionary<string, UrpQualityTierData> tiers = new Dictionary<string, UrpQualityTierData>(StringComparer.OrdinalIgnoreCase);

        public static QualityTiersConfigData LoadDefaultOrFile()
        {
            string path = ConfigPathResolver.ResolveConfigFile("quality_tiers.json");
            if (File.Exists(path))
            {
                var parsed = Parse(File.ReadAllText(path));
                if (parsed != null && parsed.tiers.Count > 0) return parsed;
            }
            return CreateContractDefaults();
        }

        public static QualityTiersConfigData Parse(string json)
        {
            var root = JsonHelper.AsDict(MiniJson.Deserialize(json));
            if (root == null) return null;
            var cfg = new QualityTiersConfigData();
            var tiersDict = JsonHelper.AsDict(root.ContainsKey("tiers") ? root["tiers"] : null);
            if (tiersDict != null)
            {
                foreach (var kvp in tiersDict)
                {
                    var tierObj = JsonHelper.AsDict(kvp.Value);
                    var urp = JsonHelper.AsDict(tierObj != null && tierObj.ContainsKey("unity_urp") ? tierObj["unity_urp"] : null);
                    if (urp == null) continue;
                    cfg.tiers[kvp.Key] = new UrpQualityTierData
                    {
                        tier_id = kvp.Key,
                        render_path = JsonHelper.GetString(urp, "render_path", "ForwardPlus"),
                        render_scale = JsonHelper.GetFloat(urp, "render_scale", 1.0f),
                        anti_aliasing = JsonHelper.GetString(urp, "anti_aliasing", "TAA_Balanced"),
                        shadow_resolution = JsonHelper.GetInt(urp, "shadow_resolution", 2048),
                        shadow_cascades = JsonHelper.GetInt(urp, "shadow_cascades", 4),
                        shadow_distance_m = JsonHelper.GetFloat(urp, "shadow_distance_m", 160f),
                        ssao = JsonHelper.GetBool(urp, "ssao", true),
                        ssr = JsonHelper.GetBool(urp, "ssr", true),
                        clear_coat = JsonHelper.GetBool(urp, "clear_coat", true),
                        gpu_resident_drawer = JsonHelper.GetBool(urp, "gpu_resident_drawer", true),
                        lod_bias = JsonHelper.GetFloat(urp, "lod_bias", 1.0f),
                        mirror_resolution = JsonHelper.GetInt(urp, "mirror_resolution", 384),
                        mirror_refresh_hz = JsonHelper.GetInt(urp, "mirror_refresh_hz", 30)
                    };
                }
            }
            return cfg;
        }

        public static QualityTiersConfigData CreateContractDefaults()
        {
            var cfg = new QualityTiersConfigData();
            cfg.tiers["performance"] = new UrpQualityTierData
            {
                tier_id = "performance", render_path = "ForwardPlus", render_scale = 1f,
                anti_aliasing = "SMAA_Medium", shadow_resolution = 2048, shadow_cascades = 2,
                shadow_distance_m = 90f, ssao = false, ssr = false, clear_coat = false,
                gpu_resident_drawer = true, lod_bias = 0.8f, mirror_resolution = 256, mirror_refresh_hz = 20
            };
            cfg.tiers["balanced"] = new UrpQualityTierData
            {
                tier_id = "balanced", render_path = "ForwardPlus", render_scale = 1f,
                anti_aliasing = "TAA_Balanced", shadow_resolution = 2048, shadow_cascades = 4,
                shadow_distance_m = 160f, ssao = true, ssr = true, clear_coat = true,
                gpu_resident_drawer = true, lod_bias = 1.0f, mirror_resolution = 384, mirror_refresh_hz = 30
            };
            cfg.tiers["quality"] = new UrpQualityTierData
            {
                tier_id = "quality", render_path = "ForwardPlus", render_scale = 1f,
                anti_aliasing = "STP_Native", shadow_resolution = 4096, shadow_cascades = 4,
                shadow_distance_m = 240f, ssao = true, ssr = true, clear_coat = true,
                gpu_resident_drawer = true, lod_bias = 1.35f, mirror_resolution = 512, mirror_refresh_hz = 60
            };
            cfg.tiers["ultra"] = new UrpQualityTierData
            {
                tier_id = "ultra", render_path = "ForwardPlus", render_scale = 1f,
                anti_aliasing = "STP_Native", shadow_resolution = 4096, shadow_cascades = 4,
                shadow_distance_m = 320f, ssao = true, ssr = true, clear_coat = true,
                gpu_resident_drawer = true, lod_bias = 1.6f, mirror_resolution = 512, mirror_refresh_hz = 60
            };
            return cfg;
        }
    }

    [Serializable]
    public class UrpQualityTierData
    {
        public string tier_id;
        public string render_path;
        public float render_scale;
        public string anti_aliasing;
        public int shadow_resolution;
        public int shadow_cascades;
        public float shadow_distance_m;
        public bool ssao;
        public bool ssr;
        public bool clear_coat;
        public bool gpu_resident_drawer;
        public float lod_bias;
        public int mirror_resolution;
        public int mirror_refresh_hz;
    }

    // -------------------------------------------------------------------------
    // teams_liveries.json
    // -------------------------------------------------------------------------
    [Serializable]
    public class TeamsLiveriesConfigData
    {
        public List<TeamLiveryData> teams = new List<TeamLiveryData>();

        public TeamLiveryData GetByTeamId(int teamId)
        {
            for (int i = 0; i < teams.Count; i++)
            {
                if (teams[i].id == teamId) return teams[i];
            }
            return teams.Count > 0 ? teams[(Mathf.Abs(teamId - 1)) % teams.Count] : CreateFallbackTeam(teamId);
        }

        public static TeamsLiveriesConfigData LoadDefaultOrFile()
        {
            string path = ConfigPathResolver.ResolveConfigFile("teams_liveries.json");
            if (File.Exists(path))
            {
                var parsed = Parse(File.ReadAllText(path));
                if (parsed != null && parsed.teams.Count > 0) return parsed;
            }
            return CreateContractDefaults();
        }

        public static TeamsLiveriesConfigData Parse(string json)
        {
            var root = JsonHelper.AsDict(MiniJson.Deserialize(json));
            if (root == null) return null;
            var cfg = new TeamsLiveriesConfigData();
            var list = JsonHelper.AsList(root.ContainsKey("teams") ? root["teams"] : null);
            if (list != null)
            {
                foreach (object item in list)
                {
                    var d = JsonHelper.AsDict(item);
                    if (d == null) continue;
                    var team = new TeamLiveryData
                    {
                        id = JsonHelper.GetInt(d, "id", 1),
                        name = JsonHelper.GetString(d, "name", "Apex Sovereign GP"),
                        primary_rgb = JsonHelper.GetColorRgb(d, "primary_rgb", new Color(0.78f, 0.08f, 0.11f)),
                        secondary_rgb = JsonHelper.GetColorRgb(d, "secondary_rgb", new Color(0.10f, 0.11f, 0.13f)),
                        accent_rgb = JsonHelper.GetColorRgb(d, "accent_rgb", new Color(0.96f, 0.80f, 0.22f)),
                        gloss_ratio = JsonHelper.GetFloat(d, "gloss_ratio", 0.85f)
                    };
                    var nums = JsonHelper.AsList(d.ContainsKey("numbers") ? d["numbers"] : null);
                    if (nums != null)
                    {
                        foreach (object n in nums)
                        {
                            team.numbers.Add(Convert.ToInt32(n, CultureInfo.InvariantCulture));
                        }
                    }
                    cfg.teams.Add(team);
                }
            }
            return cfg;
        }

        public static TeamsLiveriesConfigData CreateContractDefaults()
        {
            var cfg = new TeamsLiveriesConfigData();
            cfg.teams.Add(new TeamLiveryData { id = 1, name = "Apex Sovereign GP", primary_rgb = new Color(0.78f, 0.08f, 0.11f), secondary_rgb = new Color(0.10f, 0.11f, 0.13f), accent_rgb = new Color(0.96f, 0.80f, 0.22f), gloss_ratio = 0.85f, numbers = new List<int> { 1, 11 } });
            cfg.teams.Add(new TeamLiveryData { id = 2, name = "Veloce Dynamics", primary_rgb = new Color(0.05f, 0.24f, 0.56f), secondary_rgb = new Color(0.92f, 0.94f, 0.96f), accent_rgb = new Color(0.12f, 0.80f, 0.88f), gloss_ratio = 0.75f, numbers = new List<int> { 4, 24 } });
            cfg.teams.Add(new TeamLiveryData { id = 3, name = "Solaris Motorsport", primary_rgb = new Color(0.94f, 0.42f, 0.04f), secondary_rgb = new Color(0.09f, 0.10f, 0.12f), accent_rgb = new Color(0.14f, 0.68f, 0.92f), gloss_ratio = 0.70f, numbers = new List<int> { 7, 17 } });
            cfg.teams.Add(new TeamLiveryData { id = 4, name = "Silvercrest Works", primary_rgb = new Color(0.74f, 0.77f, 0.80f), secondary_rgb = new Color(0.07f, 0.09f, 0.11f), accent_rgb = new Color(0.04f, 0.76f, 0.68f), gloss_ratio = 0.92f, numbers = new List<int> { 9, 19 } });
            cfg.teams.Add(new TeamLiveryData { id = 5, name = "Verdant Aero", primary_rgb = new Color(0.03f, 0.34f, 0.25f), secondary_rgb = new Color(0.08f, 0.10f, 0.09f), accent_rgb = new Color(0.78f, 0.90f, 0.14f), gloss_ratio = 0.88f, numbers = new List<int> { 14, 28 } });
            cfg.teams.Add(new TeamLiveryData { id = 6, name = "Kronos Racing", primary_rgb = new Color(0.12f, 0.14f, 0.28f), secondary_rgb = new Color(0.85f, 0.12f, 0.18f), accent_rgb = new Color(0.96f, 0.72f, 0.08f), gloss_ratio = 0.35f, numbers = new List<int> { 21, 33 } });
            cfg.teams.Add(new TeamLiveryData { id = 7, name = "Nordic Pulse", primary_rgb = new Color(0.91f, 0.93f, 0.96f), secondary_rgb = new Color(0.08f, 0.16f, 0.36f), accent_rgb = new Color(0.88f, 0.14f, 0.24f), gloss_ratio = 0.80f, numbers = new List<int> { 27, 47 } });
            cfg.teams.Add(new TeamLiveryData { id = 8, name = "Obsidian Works", primary_rgb = new Color(0.11f, 0.11f, 0.12f), secondary_rgb = new Color(0.22f, 0.23f, 0.25f), accent_rgb = new Color(0.95f, 0.26f, 0.42f), gloss_ratio = 0.25f, numbers = new List<int> { 44, 55 } });
            cfg.teams.Add(new TeamLiveryData { id = 9, name = "Aurelia Scuderia", primary_rgb = new Color(0.88f, 0.68f, 0.08f), secondary_rgb = new Color(0.10f, 0.10f, 0.11f), accent_rgb = new Color(0.94f, 0.94f, 0.94f), gloss_ratio = 0.85f, numbers = new List<int> { 63, 73 } });
            cfg.teams.Add(new TeamLiveryData { id = 10, name = "Cobalt Stratos", primary_rgb = new Color(0.10f, 0.44f, 0.82f), secondary_rgb = new Color(0.90f, 0.24f, 0.56f), accent_rgb = new Color(0.96f, 0.96f, 0.98f), gloss_ratio = 0.78f, numbers = new List<int> { 77, 87 } });
            cfg.teams.Add(new TeamLiveryData { id = 11, name = "Helios Prototype", primary_rgb = new Color(0.36f, 0.12f, 0.48f), secondary_rgb = new Color(0.10f, 0.11f, 0.13f), accent_rgb = new Color(0.20f, 0.92f, 0.62f), gloss_ratio = 0.65f, numbers = new List<int> { 88, 99 } });
            return cfg;
        }

        private static TeamLiveryData CreateFallbackTeam(int teamId)
        {
            return new TeamLiveryData
            {
                id = teamId,
                name = $"Team {teamId}",
                primary_rgb = new Color(0.78f, 0.08f, 0.11f),
                secondary_rgb = new Color(0.10f, 0.11f, 0.13f),
                accent_rgb = new Color(0.96f, 0.80f, 0.22f),
                gloss_ratio = 0.85f,
                numbers = new List<int> { teamId, teamId + 10 }
            };
        }
    }

    [Serializable]
    public class TeamLiveryData
    {
        public int id;
        public string name;
        public Color primary_rgb;
        public Color secondary_rgb;
        public Color accent_rgb;
        public float gloss_ratio;
        public List<int> numbers = new List<int>();
    }

    // -------------------------------------------------------------------------
    // benchmark_matrix.json
    // -------------------------------------------------------------------------
    [Serializable]
    public class BenchmarkMatrixConfigData
    {
        public int fixed_seed = 20260101;
        public float warmup_seconds = 30f;
        public float capture_seconds = 60f;
        public float stutter_threshold_ms = 33.33f;
        public float stutter_spike_factor = 2.0f;
        public Dictionary<string, ScenarioConfigData> scenarios = new Dictionary<string, ScenarioConfigData>(StringComparer.OrdinalIgnoreCase);
        public List<ScreenshotShotPlanData> screenshot_capture_plan = new List<ScreenshotShotPlanData>();

        public static BenchmarkMatrixConfigData LoadDefaultOrFile()
        {
            string path = ConfigPathResolver.ResolveConfigFile("benchmark_matrix.json");
            if (File.Exists(path))
            {
                var parsed = Parse(File.ReadAllText(path));
                if (parsed != null) return parsed;
            }
            return CreateContractDefaults();
        }

        public static BenchmarkMatrixConfigData Parse(string json)
        {
            var root = JsonHelper.AsDict(MiniJson.Deserialize(json));
            if (root == null) return null;

            var cfg = new BenchmarkMatrixConfigData();
            var rules = JsonHelper.AsDict(root.ContainsKey("rules") ? root["rules"] : null);
            if (rules != null)
            {
                cfg.fixed_seed = JsonHelper.GetInt(rules, "fixed_seed", 20260101);
                cfg.warmup_seconds = JsonHelper.GetFloat(rules, "warmup_seconds", 30f);
                cfg.capture_seconds = JsonHelper.GetFloat(rules, "capture_seconds", 60f);
                cfg.stutter_threshold_ms = JsonHelper.GetFloat(rules, "stutter_threshold_ms", 33.33f);
                cfg.stutter_spike_factor = JsonHelper.GetFloat(rules, "stutter_spike_factor", 2.0f);
            }

            var scenariosDict = JsonHelper.AsDict(root.ContainsKey("scenarios") ? root["scenarios"] : null);
            if (scenariosDict != null)
            {
                foreach (var kvp in scenariosDict)
                {
                    var d = JsonHelper.AsDict(kvp.Value);
                    if (d == null) continue;
                    cfg.scenarios[kvp.Key] = new ScenarioConfigData
                    {
                        id = kvp.Key,
                        cars = JsonHelper.GetInt(d, "cars", 1),
                        start_dist_m = JsonHelper.GetFloat(d, "start_dist_m", 0f),
                        description = JsonHelper.GetString(d, "description")
                    };
                }
            }

            var shots = JsonHelper.AsList(root.ContainsKey("screenshot_capture_plan") ? root["screenshot_capture_plan"] : null);
            if (shots != null)
            {
                foreach (object item in shots)
                {
                    var d = JsonHelper.AsDict(item);
                    if (d == null) continue;
                    cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData
                    {
                        id = JsonHelper.GetString(d, "id"),
                        weather = JsonHelper.GetString(d, "weather", "sunny_noon"),
                        camera = JsonHelper.GetString(d, "camera", "tcam"),
                        cars = JsonHelper.GetInt(d, "cars", 1),
                        track_dist_m = JsonHelper.GetFloat(d, "track_dist_m", 180f)
                    });
                }
            }

            if (cfg.scenarios.Count == 0 || cfg.screenshot_capture_plan.Count == 0)
            {
                var defaults = CreateContractDefaults();
                if (cfg.scenarios.Count == 0) cfg.scenarios = defaults.scenarios;
                if (cfg.screenshot_capture_plan.Count == 0) cfg.screenshot_capture_plan = defaults.screenshot_capture_plan;
            }

            return cfg;
        }

        public static BenchmarkMatrixConfigData CreateContractDefaults()
        {
            var cfg = new BenchmarkMatrixConfigData();
            cfg.scenarios["single_tt"] = new ScenarioConfigData { id = "single_tt", cars = 1, start_dist_m = 0f };
            cfg.scenarios["pack_5"] = new ScenarioConfigData { id = "pack_5", cars = 5, start_dist_m = 0f };
            cfg.scenarios["pack_10"] = new ScenarioConfigData { id = "pack_10", cars = 10, start_dist_m = 0f };
            cfg.scenarios["grid_22"] = new ScenarioConfigData { id = "grid_22", cars = 22, start_dist_m = 0f };
            cfg.scenarios["pit_complex"] = new ScenarioConfigData { id = "pit_complex", cars = 22, start_dist_m = 2020f };
            cfg.scenarios["showcase"] = new ScenarioConfigData { id = "showcase", cars = 1, start_dist_m = 30f };

            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "01_sunny_cockpit", weather = "sunny_noon", camera = "cockpit", cars = 1, track_dist_m = 180f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "02_sunny_tcam", weather = "sunny_noon", camera = "tcam", cars = 1, track_dist_m = 180f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "03_sunny_chase", weather = "sunny_noon", camera = "chase", cars = 1, track_dist_m = 180f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "04_car_showcase", weather = "sunny_noon", camera = "showcase", cars = 1, track_dist_m = 30f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "05_sunset_straight", weather = "sunset_dusk", camera = "tcam", cars = 1, track_dist_m = 260f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "06_tree_shadows", weather = "sunny_noon", camera = "tcam", cars = 1, track_dist_m = 980f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "07_wet_track", weather = "overcast_wet", camera = "tcam", cars = 5, track_dist_m = 240f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "08_night_race", weather = "night_race", camera = "tcam", cars = 10, track_dist_m = 2120f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "09_grid_22_start", weather = "sunny_noon", camera = "tcam", cars = 22, track_dist_m = 15f });
            cfg.screenshot_capture_plan.Add(new ScreenshotShotPlanData { id = "10_high_speed_320", weather = "sunny_noon", camera = "tcam", cars = 5, track_dist_m = 520f });
            return cfg;
        }
    }

    [Serializable]
    public class ScenarioConfigData
    {
        public string id;
        public int cars;
        public float start_dist_m;
        public string description;
    }

    [Serializable]
    public class ScreenshotShotPlanData
    {
        public string id;
        public string weather;
        public string camera;
        public int cars;
        public float track_dist_m;
    }
}
