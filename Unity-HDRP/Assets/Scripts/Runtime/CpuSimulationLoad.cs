using System;
using UnityEngine;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Deterministic synthetic 22-car physics + Pacejka tire slip + aerodynamics + AI lookahead
    /// CPU workload enabled via --cpu-sim-load 1 to evaluate CPU frame-time headroom identically
    /// across Unity URP, Unity HDRP, and Unreal Engine 5. Zero GC allocations per frame.
    /// </summary>
    public sealed class CpuSimulationLoad : MonoBehaviour
    {
        private const int SimulatedCarCount = 22;
        private const int PhysicsSubsteps = 8;
        private const int TireContactSamples = 4;
        private const int AiLookaheadNodes = 16;

        private readonly double[] _carSpeeds = new double[SimulatedCarCount];
        private readonly double[] _carSlipAngles = new double[SimulatedCarCount];
        private readonly double[] _tireTempsC = new double[SimulatedCarCount * TireContactSamples];
        private readonly double[] _suspensionCompression = new double[SimulatedCarCount * TireContactSamples];

        private bool _enabled;
        private double _checksumSink;

        public bool IsEnabled => _enabled;
        public double ChecksumSink => _checksumSink;

        public void Configure(bool enable, int seed)
        {
            _enabled = enable;
            var rng = new System.Random(seed ^ 0x51A7F00D);
            for (int c = 0; c < SimulatedCarCount; c++)
            {
                _carSpeeds[c] = 55.0 + rng.NextDouble() * 32.0;
                _carSlipAngles[c] = (rng.NextDouble() - 0.5) * 0.12;
                for (int w = 0; w < TireContactSamples; w++)
                {
                    int idx = c * TireContactSamples + w;
                    _tireTempsC[idx] = 88.0 + rng.NextDouble() * 14.0;
                    _suspensionCompression[idx] = 0.015 + rng.NextDouble() * 0.01;
                }
            }
        }

        public void StepSyntheticWorkload(float deltaTime, float heroDistM)
        {
            if (!_enabled)
            {
                return;
            }

            double dt = Math.Max(0.001, Math.Min(0.033, (double)deltaTime)) / PhysicsSubsteps;
            double accum = 0.0;

            for (int step = 0; step < PhysicsSubsteps; step++)
            {
                for (int c = 0; c < SimulatedCarCount; c++)
                {
                    double v = _carSpeeds[c];
                    double slip = _carSlipAngles[c];

                    // Aerodynamic downforce & drag model (F = 0.5 * rho * Cl/Cd * A * v^2)
                    double q = 0.5 * 1.225 * v * v;
                    double downforce = q * 3.85;
                    double drag = q * 0.94;
                    double normalLoadPerWheel = (798.0 * 9.81 + downforce) * 0.25;

                    // 4-wheel simplified Pacejka Magic Formula + suspension spring-damper integration
                    double totalLateralForce = 0.0;
                    for (int w = 0; w < TireContactSamples; w++)
                    {
                        int idx = c * TireContactSamples + w;
                        double tempFactor = 1.0 - Math.Abs(_tireTempsC[idx] - 96.0) * 0.004;
                        double b = 10.2;
                        double cShape = 1.9;
                        double dPeak = normalLoadPerWheel * 1.68 * tempFactor;
                        double eCurv = 0.97;
                        double x = slip + (w < 2 ? 0.008 : -0.004);
                        double bx = b * x;
                        double fy = dPeak * Math.Sin(cShape * Math.Atan(bx - eCurv * (bx - Math.Atan(bx))));
                        totalLateralForce += fy;

                        // Spring-damper heave integration
                        double targetComp = Math.Min(0.045, normalLoadPerWheel / 210000.0);
                        double compErr = targetComp - _suspensionCompression[idx];
                        _suspensionCompression[idx] += compErr * 28.0 * dt;
                        _tireTempsC[idx] += (Math.Abs(fy) * 0.000012 - (_tireTempsC[idx] - 25.0) * 0.015) * dt;
                    }

                    // Tactical AI lookahead spline curvature & overtaking corridor evaluation
                    double bestCorridorScore = -1e9;
                    double basePhase = (heroDistM + c * 11.3) * 0.012;
                    for (int n = 0; n < AiLookaheadNodes; n++)
                    {
                        double curvature = Math.Sin(basePhase + n * 0.17) * 0.014;
                        double safeSpeed = Math.Sqrt(Math.Max(20.0, 42.0 / (Math.Abs(curvature) + 0.004)));
                        double slipstreamBonus = (c > 0 && n < 6) ? 1.8 : 0.0;
                        double score = safeSpeed + slipstreamBonus - Math.Abs(curvature) * 140.0;
                        if (score > bestCorridorScore)
                        {
                            bestCorridorScore = score;
                        }
                    }

                    double netAccel = (bestCorridorScore - v) * 0.45 - drag / 798.0;
                    _carSpeeds[c] = Math.Max(22.0, Math.Min(92.0, v + netAccel * dt));
                    _carSlipAngles[c] = Math.Max(-0.18, Math.Min(0.18, slip * 0.96 + (totalLateralForce / 140000.0) * dt));
                    accum += _carSpeeds[c] + bestCorridorScore * 0.01 + totalLateralForce * 1e-5;
                }
            }

            // Store checksum so JIT cannot optimize away synthetic workload
            _checksumSink = accum;
        }
    }
}
