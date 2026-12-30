using System;

// Kept identical in both Unity players. See FormulaRaceManager.cpp for UE.
namespace FormulaBenchmark
{
    internal sealed class PackReplay
    {
        public const float GridPitchM = 8.0f;
        private readonly double[] time;
        private readonly double[] speed;
        private readonly double step;
        private readonly double length;

        // A rolling formation follows the hero speed profile. Resolving the lap
        // once avoids per-frame integration drift and preserves car spacing.
        public PackReplay(float lengthM, Func<float, float> speedKmhAtOffset)
        {
            // Circuit samples are spaced every 2 m. Sample the knots directly to avoid
            // half-cent rounding differences from interpolation on alternate metres.
            int n = Math.Max(1, (int)Math.Ceiling(lengthM / 2.0));
            length = lengthM;
            step = length / n;
            time = new double[n + 1];
            speed = new double[n + 1];
            for (int i = 0; i < n; i++)
            {
                double kmh = speedKmhAtOffset((float)(i * step));
                speed[i] = Math.Max(1.0, Math.Floor(kmh * 100 + 0.5) / 360.0);
            }

            // Two circular passes propagate acceleration and braking limits across start/finish.
            for (int i = 0; i < 2 * n; i++)
            {
                double v = speed[i % n];
                int next = (i + 1) % n;
                speed[next] = Math.Min(speed[next], Math.Sqrt(v * v + 2 * 14 * step));
            }
            for (int i = 2 * n; i > 0; i--)
            {
                double v = speed[i % n];
                int prev = (i - 1) % n;
                speed[prev] = Math.Min(speed[prev], Math.Sqrt(v * v + 2 * 32 * step));
            }
            speed[n] = speed[0];
            for (int i = 0; i < n; i++)
                time[i + 1] = time[i] + 2 * step / (speed[i] + speed[i + 1]);
        }

        public double Sample(double seconds, out float speedMps, out float accelMps2)
        {
            double lap = time[time.Length - 1];
            double laps = Math.Floor(seconds / lap);
            double local = seconds - laps * lap;
            int index = Array.BinarySearch(time, local);
            int i = Math.Min(time.Length - 2, Math.Max(index < 0 ? ~index - 1 : index, 0));
            double dt = local - time[i];
            double a = (speed[i + 1] - speed[i]) / (time[i + 1] - time[i]);
            speedMps = (float)(speed[i] + a * dt);
            accelMps2 = (float)a;
            return laps * length + i * step + dt * (speed[i] + 0.5 * a * dt);
        }

        public static float Lateral(int i, int count, float line, float width)
        {
            float lane = (i % 2 == 0) ? -2.9f : 2.9f;
            float offset = count == 1 ? line : lane + 0.45f * line;
            return Math.Min(0.38f * width, Math.Max(offset, -0.38f * width));
        }
    }
}
