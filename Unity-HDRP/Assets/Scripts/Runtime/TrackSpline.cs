using System;
using UnityEngine;

namespace FormulaBenchmark.HDRP
{
    public struct TrackFrame
    {
        public float DistanceM;
        public Vector3 Position;
        public Vector3 Tangent;
        public Vector3 Normal;
        public Vector3 Right;
        public Quaternion Rotation;
        public float WidthM;
        public float BankingDeg;
        public float Curvature;
        public float RacelineOffsetM;
        public float TargetSpeedKmh;
        public float SteerAngleDeg;
        public int SectorId;
    }

    /// <summary>
    /// Deterministic spline evaluator over SharedAssets/Tracks/circuit_data.json.
    /// Maps 1:1 to Unity's left-handed Y-up meter frame per Configs/coordinate_and_asset_spec.json.
    /// </summary>
    public sealed class TrackSpline : MonoBehaviour
    {
        private CircuitData _circuitData;
        private float[] _sampleDistances;

        public CircuitData CircuitData => _circuitData;
        public float TotalLengthM => _circuitData != null ? _circuitData.totalLengthM : 2250.0f;
        public int SectorCount => _circuitData != null ? _circuitData.sectorCount : 6;
        public bool IsInitialized => _circuitData != null && _circuitData.samples != null && _circuitData.samples.Count >= 2;

        public void Initialize(CircuitData data)
        {
            _circuitData = data ?? BenchmarkConfigLoader.LoadCircuitData();
            int count = _circuitData.samples.Count;
            _sampleDistances = new float[count];
            for (int i = 0; i < count; i++)
            {
                _sampleDistances[i] = _circuitData.samples[i].distM;
            }
        }

        // Check provenance as well as structure. The debug oval can have the same sample count.
        public bool HasBenchmarkCircuit
        {
            get
            {
                EnsureInitialized();
                var data = _circuitData;
                if (data == null || !data.loadedFromFile || data.name != "Apex Sovereign Circuit" ||
                    data.totalLengthM != 2250f || data.sectors.Count != 6 ||
                    data.samples.Count != 1125 || data.gridSlots.Count != 22) return false;
                for (int i = 0; i < data.samples.Count; i++)
                {
                    var sample = data.samples[i];
                    if (sample.distM != 2f * i || !(sample.targetSpeedKmh >= 3.6f) ||
                        !(sample.widthM > 0f) || !(Vector3.Cross(sample.normal, sample.tangent).sqrMagnitude > 0.9f))
                        return false;
                }
                return true;
            }
        }

        public void EnsureInitialized()
        {
            if (!IsInitialized)
            {
                Initialize(BenchmarkConfigLoader.LoadCircuitData());
            }
        }

        public float WrapDistance(float distanceM)
        {
            float len = Mathf.Max(TotalLengthM, 1.0f);
            float d = distanceM % len;
            return d < 0.0f ? d + len : d;
        }

        public TrackFrame Evaluate(float distanceM)
        {
            EnsureInitialized();

            float totalLen = Mathf.Max(_circuitData.totalLengthM, 1.0f);
            float d = WrapDistance(distanceM);
            var samples = _circuitData.samples;
            int count = samples.Count;

            int idx0 = FindLowerIndex(d);
            int idx1 = (idx0 + 1) % count;

            TrackSample s0 = samples[idx0];
            TrackSample s1 = samples[idx1];

            float d0 = s0.distM;
            float d1 = (idx1 == 0) ? totalLen : s1.distM;
            float span = Mathf.Max(d1 - d0, 1e-4f);
            float t = Mathf.Clamp01((d - d0) / span);

            Vector3 pos = Vector3.Lerp(s0.pos, s1.pos, t);
            Vector3 tan = Vector3.Lerp(s0.tangent, s1.tangent, t).normalized;
            Vector3 nrm = Vector3.Lerp(s0.normal, s1.normal, t).normalized;

            float bankingDeg = Mathf.Lerp(s0.bankingDeg, s1.bankingDeg, t);
            // The exported normal already includes banking. Match URP and UE's road basis.
            Vector3 bankedUp = nrm;
            Vector3 right = Vector3.Cross(bankedUp, tan).normalized;
            bankedUp = Vector3.Cross(tan, right).normalized;

            Quaternion rot = Quaternion.LookRotation(tan, bankedUp);

            return new TrackFrame
            {
                DistanceM = d,
                Position = pos,
                Tangent = tan,
                Normal = bankedUp,
                Right = right,
                Rotation = rot,
                WidthM = Mathf.Lerp(s0.widthM, s1.widthM, t),
                BankingDeg = bankingDeg,
                Curvature = Mathf.Lerp(s0.curvature, s1.curvature, t),
                RacelineOffsetM = Mathf.Lerp(s0.racelineOffsetM, s1.racelineOffsetM, t),
                TargetSpeedKmh = Mathf.Lerp(s0.targetSpeedKmh, s1.targetSpeedKmh, t),
                SteerAngleDeg = Mathf.Lerp(s0.steerAngleDeg, s1.steerAngleDeg, t),
                SectorId = s0.sectorId
            };
        }

        public Vector3 EvaluateWorldPoint(float distanceM, float lateralOffsetM, float heightOffsetM)
        {
            TrackFrame frame = Evaluate(distanceM);
            return frame.Position + frame.Right * lateralOffsetM + frame.Normal * heightOffsetM;
        }

        public int GetSectorAtDistance(float distanceM)
        {
            return Evaluate(distanceM).SectorId;
        }

        private int FindLowerIndex(float dist)
        {
            int lo = 0;
            int hi = _sampleDistances.Length - 1;
            if (dist >= _sampleDistances[hi])
            {
                return hi;
            }

            while (lo <= hi)
            {
                int mid = (lo + hi) >> 1;
                if (_sampleDistances[mid] <= dist)
                {
                    lo = mid + 1;
                }
                else
                {
                    hi = mid - 1;
                }
            }

            return Mathf.Clamp(hi, 0, _sampleDistances.Length - 1);
        }
    }
}
