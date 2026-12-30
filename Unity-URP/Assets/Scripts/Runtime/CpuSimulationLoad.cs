using System;
using System.Diagnostics;
using UnityEngine;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Deterministic, zero-GC synthetic 22-car motorsport CPU workload simulator
    /// enabled via --cpu-sim-load 1 (EXP_CPU_SIM_22CAR) to measure remaining CPU headroom
    /// for future Phase 1+ physics, Pacejka tire thermodynamics, slipstream aero, and AI racecraft.
    /// </summary>
    public class CpuSimulationLoad : MonoBehaviour
    {
        private const int CarCount = 22;
        private const int WheelsPerCar = 4;
        private const int PhysicsSubsteps = 4;

        private struct TireState
        {
            public double slipRatio;
            public double slipAngleRad;
            public double coreTempC;
            public double surfaceTempC;
            public double wear;
            public double normalLoadN;
            public double fxN;
            public double fyN;
        }

        private struct CarPhysicsState
        {
            public double distM;
            public double speedMps;
            public double lateralM;
            public double throttle;
            public double brake;
            public double steerRad;
            public double downforceN;
            public double dragN;
            public double wakeFactor;
            public double ersEnergyMJ;
            public int gear;
            public double rpm;
        }

        private readonly CarPhysicsState[] m_Cars = new CarPhysicsState[CarCount];
        private readonly TireState[] m_Tires = new TireState[CarCount * WheelsPerCar];
        private readonly Stopwatch m_Stopwatch = new Stopwatch();

        private bool m_Enabled;
        private double m_AccumulatorChecksum;
        private double m_TotalStepMs;
        private int m_StepSamples;

        public bool IsEnabled => m_Enabled;
        public float LastStepMs { get; private set; }
        public float AverageStepMs => m_StepSamples > 0 ? (float)(m_TotalStepMs / m_StepSamples) : 0f;
        public double Checksum => m_AccumulatorChecksum;

        public void SetEnabled(bool enabled, int seed)
        {
            m_Enabled = enabled;
            m_TotalStepMs = 0.0;
            m_StepSamples = 0;
            LastStepMs = 0f;

            var rng = new System.Random(seed);
            for (int c = 0; c < CarCount; c++)
            {
                m_Cars[c] = new CarPhysicsState
                {
                    distM = c * 8.2,
                    speedMps = 55.0 + rng.NextDouble() * 10.0,
                    lateralM = (c % 2 == 0) ? -2.2 : 2.2,
                    ersEnergyMJ = 4.0,
                    gear = 5,
                    rpm = 11200.0
                };

                for (int w = 0; w < WheelsPerCar; w++)
                {
                    m_Tires[c * WheelsPerCar + w] = new TireState
                    {
                        coreTempC = 92.0 + rng.NextDouble() * 6.0,
                        surfaceTempC = 96.0 + rng.NextDouble() * 8.0,
                        wear = 0.02,
                        normalLoadN = 2600.0
                    };
                }
            }
        }

        public void StepWorkload(TrackSpline spline, float dt)
        {
            if (!m_Enabled) return;

            m_Stopwatch.Restart();

            double subDt = Math.Max(0.001, Math.Min(dt, 0.05)) / PhysicsSubsteps;
            double trackLen = spline != null ? spline.TotalLengthM : 2250.0;
            double checksum = 0.0;

            for (int step = 0; step < PhysicsSubsteps; step++)
            {
                // 1. Pairwise 22x22 aerodynamic wake / slipstream coupling + AI gap evaluation
                for (int i = 0; i < CarCount; i++)
                {
                    double wake = 0.0;
                    double targetOffset = 0.0;
                    double di = m_Cars[i].distM;
                    double li = m_Cars[i].lateralM;

                    for (int j = 0; j < CarCount; j++)
                    {
                        if (i == j) continue;
                        double ahead = m_Cars[j].distM - di;
                        if (ahead < -trackLen * 0.5) ahead += trackLen;
                        if (ahead > trackLen * 0.5) ahead -= trackLen;

                        if (ahead > 2.0 && ahead < 45.0)
                        {
                            double latGap = Math.Abs(m_Cars[j].lateralM - li);
                            double slipWake = Math.Exp(-ahead * 0.06) * Math.Exp(-latGap * latGap * 0.35);
                            wake += slipWake;

                            if (ahead < 14.0 && latGap < 2.1)
                            {
                                targetOffset += (li >= m_Cars[j].lateralM ? 0.65 : -0.65);
                            }
                        }
                    }

                    m_Cars[i].wakeFactor = Math.Min(0.42, wake);
                    m_Cars[i].lateralM = Math.Max(-5.2, Math.Min(5.2, m_Cars[i].lateralM + targetOffset * subDt));
                }

                // 2. Per-car aero, powertrain, 4-wheel Pacejka Magic Formula & thermodynamics
                for (int c = 0; c < CarCount; c++)
                {
                    ref CarPhysicsState car = ref m_Cars[c];

                    double speed2 = car.speedMps * car.speedMps;
                    double airDensity = 1.225;
                    double cl = 3.45 * (1.0 - 0.32 * car.wakeFactor);
                    double cd = 0.92 * (1.0 - 0.18 * car.wakeFactor);
                    car.downforceN = 0.5 * airDensity * cl * 1.48 * speed2;
                    car.dragN = 0.5 * airDensity * cd * 1.48 * speed2;

                    double curvature = 0.0;
                    double targetSpeed = 68.0;
                    if (spline != null)
                    {
                        TrackSplineSample s = spline.SampleAtDistance((float)car.distM);
                        curvature = s.curvature;
                        targetSpeed = s.targetSpeedKmh / 3.6;
                    }

                    double speedError = targetSpeed - car.speedMps;
                    car.throttle = speedError > 0.0 ? Math.Min(1.0, speedError * 0.25) : 0.0;
                    car.brake = speedError < 0.0 ? Math.Min(1.0, -speedError * 0.18) : 0.0;
                    car.steerRad = Math.Max(-0.35, Math.Min(0.35, curvature * 3.4));

                    // 8-gear powertrain + ERS deployment
                    car.gear = Math.Max(1, Math.Min(8, 1 + (int)(car.speedMps / 11.5)));
                    car.rpm = 7500.0 + (car.speedMps / (car.gear * 11.8)) * 5500.0;
                    double enginePowerW = (735000.0 + (car.ersEnergyMJ > 0.1 ? 120000.0 : 0.0)) * car.throttle;
                    car.ersEnergyMJ = Math.Max(0.0, Math.Min(4.0, car.ersEnergyMJ + (car.brake * 0.18 - car.throttle * 0.05) * subDt));

                    double totalFx = 0.0;
                    double baseMassN = 798.0 * 9.81;
                    double totalNormalN = baseMassN + car.downforceN;

                    for (int w = 0; w < WheelsPerCar; w++)
                    {
                        ref TireState tire = ref m_Tires[c * WheelsPerCar + w];
                        bool isFront = w < 2;
                        double weightSplit = isFront ? 0.46 : 0.54;
                        tire.normalLoadN = Math.Max(400.0, totalNormalN * weightSplit * 0.5);

                        tire.slipRatio = (car.throttle * 0.085 - car.brake * 0.12) * (isFront ? 0.55 : 1.0);
                        tire.slipAngleRad = car.steerRad * (isFront ? 0.32 : 0.16);

                        // Pacejka Magic Formula MF 6.1 simplified evaluation
                        double b = 11.2;
                        double cShape = 1.65;
                        double tempOpt = Math.Exp(-Math.Pow((tire.surfaceTempC - 102.0) / 38.0, 2.0));
                        double mu = (1.68 - tire.wear * 0.28) * (0.82 + 0.18 * tempOpt);
                        double dPeak = mu * tire.normalLoadN;
                        double eCurv = 0.52;

                        double bx = b * tire.slipRatio;
                        tire.fxN = dPeak * Math.Sin(cShape * Math.Atan(bx - eCurv * (bx - Math.Atan(bx))));

                        double by = b * tire.slipAngleRad;
                        tire.fyN = dPeak * Math.Sin(cShape * Math.Atan(by - eCurv * (by - Math.Atan(by))));

                        // Thermal diffusion between tread surface, carcass core, and ambient air cooling
                        double frictionHeatW = Math.Abs(tire.fxN * tire.slipRatio * car.speedMps) * 0.0012
                                             + Math.Abs(tire.fyN * tire.slipAngleRad * car.speedMps) * 0.0015;
                        double cooling = (tire.surfaceTempC - 26.0) * (0.04 + 0.002 * car.speedMps);
                        double coreTransfer = (tire.surfaceTempC - tire.coreTempC) * 0.12;
                        tire.surfaceTempC += (frictionHeatW - cooling - coreTransfer) * subDt;
                        tire.coreTempC += (coreTransfer - (tire.coreTempC - 26.0) * 0.008) * subDt;
                        tire.wear = Math.Min(0.95, tire.wear + frictionHeatW * 1.5e-7 * subDt);

                        totalFx += tire.fxN;
                        checksum += tire.fxN * 1e-6 + tire.fyN * 1e-6 + tire.surfaceTempC * 1e-4;
                    }

                    double netForce = Math.Min(totalFx, enginePowerW / Math.Max(8.0, car.speedMps)) - car.dragN - car.brake * 32000.0;
                    car.speedMps = Math.Max(15.0, Math.Min(92.0, car.speedMps + (netForce / 798.0) * subDt));
                    car.distM = (car.distM + car.speedMps * subDt) % trackLen;
                }
            }

            m_Stopwatch.Stop();
            m_AccumulatorChecksum = checksum;
            LastStepMs = (float)m_Stopwatch.Elapsed.TotalMilliseconds;
            m_TotalStepMs += LastStepMs;
            m_StepSamples++;
        }
    }
}
