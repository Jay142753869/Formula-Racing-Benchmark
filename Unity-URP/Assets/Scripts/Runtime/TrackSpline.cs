using System;
using System.Collections.Generic;
using UnityEngine;

namespace FormulaBenchmark.URP
{
    public struct TrackSplineSample
    {
        public float distM;
        public Vector3 position;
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

        public Quaternion GetRoadRotation()
        {
            Vector3 fwd = tangent.sqrMagnitude > 1e-6f ? tangent.normalized : Vector3.forward;
            Vector3 up = normal.sqrMagnitude > 1e-6f ? normal.normalized : Vector3.up;
            return Quaternion.LookRotation(fwd, up);
        }
    }

    /// <summary>
    /// Loads SharedAssets/Tracks/circuit_data.json (via StreamingAssets in builds or SharedAssets in Editor)
    /// and provides O(log N) distance-to-transform interpolation along the closed circuit spline.
    /// </summary>
    public class TrackSpline : MonoBehaviour
    {
        private CircuitData m_CircuitData;
        private float[] m_SampleDistances;
        private bool m_IsInitialized;

        public CircuitData Data
        {
            get
            {
                EnsureInitialized();
                return m_CircuitData;
            }
        }

        public float TotalLengthM
        {
            get
            {
                EnsureInitialized();
                return m_CircuitData != null ? Mathf.Max(1f, m_CircuitData.total_length_m) : 2250f;
            }
        }

        public int SectorCount
        {
            get
            {
                EnsureInitialized();
                return m_CircuitData != null ? Mathf.Max(1, m_CircuitData.sector_count) : 6;
            }
        }

        private void Awake()
        {
            EnsureInitialized();
        }

        // Check provenance as well as structure. The debug oval can have the same sample count.
        public bool HasBenchmarkCircuit
        {
            get
            {
                EnsureInitialized();
                var data = m_CircuitData;
                if (data == null || !data.loadedFromFile || data.name != "Apex Sovereign Circuit" ||
                    data.total_length_m != 2250f || data.sectors.Count != 6 ||
                    data.samples.Count != 1125 || data.grid_slots.Count != 22) return false;
                for (int i = 0; i < data.samples.Count; i++)
                {
                    var sample = data.samples[i];
                    if (sample.dist_m != 2f * i || !(sample.target_speed_kmh >= 3.6f) ||
                        !(sample.width_m > 0f) || !(Vector3.Cross(sample.normal, sample.tangent).sqrMagnitude > 0.9f))
                        return false;
                }
                return true;
            }
        }

        public void EnsureInitialized()
        {
            if (m_IsInitialized && m_CircuitData != null && m_SampleDistances != null && m_SampleDistances.Length > 1)
            {
                return;
            }

            string path = ConfigPathResolver.ResolveCircuitDataFile();
            CircuitData loaded = CircuitData.LoadFromFile(path);
            if (loaded != null && loaded.samples != null && loaded.samples.Count >= 2)
            {
                InitializeWithData(loaded);
            }
            else
            {
                Debug.LogWarning($"[TrackSpline] circuit_data.json not found or empty at '{path}'. Generating deterministic fallback oval/circuit spline.");
                InitializeWithData(BuildDeterministicFallbackCircuit());
            }
        }

        public void InitializeWithData(CircuitData data)
        {
            m_CircuitData = data ?? BuildDeterministicFallbackCircuit();
            if (m_CircuitData.samples == null || m_CircuitData.samples.Count < 2)
            {
                m_CircuitData = BuildDeterministicFallbackCircuit();
            }

            m_CircuitData.samples.Sort((a, b) => a.dist_m.CompareTo(b.dist_m));
            int count = m_CircuitData.samples.Count;
            m_SampleDistances = new float[count];
            for (int i = 0; i < count; i++)
            {
                m_SampleDistances[i] = m_CircuitData.samples[i].dist_m;
            }

            if (m_CircuitData.total_length_m <= 1f)
            {
                m_CircuitData.total_length_m = m_SampleDistances[count - 1];
            }

            m_IsInitialized = true;
        }

        public float WrapDistance(float distM)
        {
            EnsureInitialized();
            float len = TotalLengthM;
            float wrapped = distM % len;
            return wrapped < 0f ? wrapped + len : wrapped;
        }

        /// <summary>
        /// O(log N) binary-search interpolation at exact arc-length mileage distM (meters).
        /// </summary>
        public TrackSplineSample SampleAtDistance(float distM)
        {
            EnsureInitialized();
            List<TrackSampleData> samples = m_CircuitData.samples;
            int count = samples.Count;
            float totalLen = TotalLengthM;
            float d = WrapDistance(distM);

            int idx = Array.BinarySearch(m_SampleDistances, d);
            int i0;
            int i1;
            float t;

            if (idx >= 0)
            {
                i0 = idx;
                i1 = (idx + 1) % count;
                t = 0f;
            }
            else
            {
                int nextIdx = ~idx;
                if (nextIdx <= 0)
                {
                    i0 = count - 1;
                    i1 = 0;
                    float segLen = (totalLen - m_SampleDistances[i0]) + m_SampleDistances[i1];
                    float localDist = (totalLen - m_SampleDistances[i0]) + d;
                    t = segLen > 1e-4f ? Mathf.Clamp01(localDist / segLen) : 0f;
                }
                else if (nextIdx >= count)
                {
                    i0 = count - 1;
                    i1 = 0;
                    float segLen = (totalLen - m_SampleDistances[i0]) + m_SampleDistances[i1];
                    float localDist = d - m_SampleDistances[i0];
                    t = segLen > 1e-4f ? Mathf.Clamp01(localDist / segLen) : 0f;
                }
                else
                {
                    i0 = nextIdx - 1;
                    i1 = nextIdx;
                    float segLen = m_SampleDistances[i1] - m_SampleDistances[i0];
                    t = segLen > 1e-4f ? Mathf.Clamp01((d - m_SampleDistances[i0]) / segLen) : 0f;
                }
            }

            TrackSampleData a = samples[i0];
            TrackSampleData b = samples[i1];

            Vector3 tangent = Vector3.Lerp(a.tangent, b.tangent, t).normalized;
            Vector3 normal = Vector3.Lerp(a.normal, b.normal, t).normalized;
            Vector3 right = Vector3.Cross(normal, tangent).normalized;
            if (right.sqrMagnitude < 1e-5f)
            {
                right = Vector3.Lerp(a.right, b.right, t).normalized;
            }
            else
            {
                normal = Vector3.Cross(tangent, right).normalized;
            }

            return new TrackSplineSample
            {
                distM = d,
                position = Vector3.Lerp(a.pos, b.pos, t),
                tangent = tangent,
                normal = normal,
                right = right,
                widthM = Mathf.Lerp(a.width_m, b.width_m, t),
                bankingDeg = Mathf.Lerp(a.banking_deg, b.banking_deg, t),
                curvature = Mathf.Lerp(a.curvature, b.curvature, t),
                racelineOffsetM = Mathf.Lerp(a.raceline_offset_m, b.raceline_offset_m, t),
                targetSpeedKmh = Mathf.Lerp(a.target_speed_kmh, b.target_speed_kmh, t),
                steerAngleDeg = Mathf.Lerp(a.steer_angle_deg, b.steer_angle_deg, t),
                sectorId = a.sector_id
            };
        }

        public void SampleWorldTransform(float distM, float lateralOffsetM, float verticalOffsetM, out Vector3 position, out Quaternion rotation)
        {
            TrackSplineSample s = SampleAtDistance(distM);
            position = s.position + s.right * lateralOffsetM + s.normal * verticalOffsetM;
            rotation = s.GetRoadRotation();
        }

        /// <summary>
        /// Synthesizes a valid 2250m fallback circuit matching circuit_data_schema.json if
        /// SharedAssets/Tracks/circuit_data.json has not yet been generated by Agent 1.
        /// </summary>
        private static CircuitData BuildDeterministicFallbackCircuit()
        {
            var data = new CircuitData
            {
                name = "Apex Sovereign Circuit (Fallback)",
                total_length_m = 2250f,
                main_straight_length_m = 680f,
                road_width_m = 13.0f,
                sector_count = 6
            };

            const int numSamples = 1125;
            float rx = 420f;
            float rz = 290f;
            for (int i = 0; i < numSamples; i++)
            {
                float frac = (float)i / numSamples;
                float theta = frac * Mathf.PI * 2f;
                float dist = frac * data.total_length_m;

                float x = Mathf.Sin(theta) * rx + Mathf.Sin(theta * 2f) * 45f;
                float z = Mathf.Cos(theta) * rz;
                float y = Mathf.Sin(theta * 2f) * 4.5f;

                float dTheta = 0.001f;
                float x2 = Mathf.Sin(theta + dTheta) * rx + Mathf.Sin((theta + dTheta) * 2f) * 45f;
                float z2 = Mathf.Cos(theta + dTheta) * rz;
                float y2 = Mathf.Sin((theta + dTheta) * 2f) * 4.5f;

                Vector3 pos = new Vector3(x, y, z);
                Vector3 tangent = (new Vector3(x2, y2, z2) - pos).normalized;
                Vector3 right = Vector3.Cross(Vector3.up, tangent).normalized;
                Vector3 normal = Vector3.Cross(tangent, right).normalized;

                float speedKmh = Mathf.Lerp(110f, 320f, 0.5f + 0.5f * Mathf.Cos(theta * 2f));
                float curvature = Mathf.Sin(theta * 2f) * 0.006f;

                data.samples.Add(new TrackSampleData
                {
                    dist_m = dist,
                    pos = pos,
                    tangent = tangent,
                    normal = normal,
                    right = right,
                    width_m = 13.0f,
                    banking_deg = curvature * 400f,
                    curvature = curvature,
                    raceline_offset_m = Mathf.Clamp(-curvature * 350f, -4.5f, 4.5f),
                    target_speed_kmh = speedKmh,
                    steer_angle_deg = Mathf.Clamp(curvature * 1400f, -20f, 20f),
                    sector_id = Mathf.Clamp(Mathf.FloorToInt(frac * 6f), 0, 5)
                });
            }

            for (int s = 0; s < 6; s++)
            {
                data.sectors.Add(new TrackSectorData
                {
                    id = s,
                    name = $"S{s}_Sector",
                    start_dist_m = s * (data.total_length_m / 6f),
                    end_dist_m = (s + 1) * (data.total_length_m / 6f),
                    bounds_center = Vector3.zero,
                    bounds_radius_m = 250f
                });
            }

            for (int i = 0; i < 22; i++)
            {
                data.grid_slots.Add(new GridSlotData
                {
                    slot_idx = i,
                    dist_m = (data.total_length_m - 12f - i * 8f) % data.total_length_m,
                    lateral_offset_m = (i % 2 == 0) ? -2.4f : 2.4f,
                    team_id = (i / 2) + 1,
                    car_number = i + 1
                });
            }

            return data;
        }
    }
}
