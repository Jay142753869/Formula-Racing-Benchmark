using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using Unity.Profiling;
using UnityEngine;
using UnityEngine.Rendering;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Unified CLI Benchmark Runner implementing 100% of Configs/benchmark_matrix.json:
    /// - Parses all 14 contract CLI arguments (--scenario, --weather, --cars, --camera, --quality,
    ///   --ablation, --width, --height, --warmup, --duration, --seed, --cpu-sim-load, --capture-shots, --output-dir)
    /// - Enforces VSync OFF, FPS cap OFF, dynamic resolution OFF, fixed RNG seed 20260101
    /// - Collects zero-GC per-frame telemetry using ProfilerRecorder + FrameTimingManager
    /// - Outputs exact engine_frames.csv and run_summary.json with explicit Unity metric definitions
    /// - Captures all 10 deterministic PNG screenshots in screenshot_capture_plan when --capture-shots 1
    /// </summary>
    public class BenchmarkRunner : MonoBehaviour
    {
        private struct BenchmarkCliArgs
        {
            public bool automatedMode;
            public string scenario;
            public string weather;
            public int cars;
            public bool carsExplicitlySet;
            public string camera;
            public string quality;
            public string ablation;
            public int width;
            public int height;
            public float warmupSeconds;
            public float durationSeconds;
            public int seed;
            public bool cpuSimLoad;
            public bool captureShots;
            public string outputDir;
        }

        private struct FrameTelemetryRecord
        {
            public int frameIdx;
            public float simTimeS;
            public float trackDistM;
            public float speedKmh;
            public double frameTimeMs;
            public double cpuTimeMs;
            public double gpuTimeMs;
            public double renderThreadMs;
            public long drawCalls;
            public long batches;
            public long setPassCalls;
            public long triangles;
            public double ramMb;
            public double vramMb;
        }

        private enum RunnerPhase
        {
            Interactive,
            Warmup,
            Capturing,
            CapturingScreenshots,
            Finished
        }

        [Header("Scene Subsystems")]
        public TrackSpline trackSpline;
        public RaceGridManager raceGridManager;
        public CameraRigController cameraRigController;
        public EnvironmentController environmentController;
        public TrackSectorOptimizer trackSectorOptimizer;
        public AdaptiveMirrorController mirrorController;
        public CpuSimulationLoad cpuSimulationLoad;
        public UrpQualityAndAblationController qualityController;

        [Header("Interactive Defaults")]
        public bool showInteractiveHud = true;

        private BenchmarkMatrixConfigData m_MatrixConfig;
        private BenchmarkCliArgs m_Args;
        private RunnerPhase m_Phase = RunnerPhase.Interactive;

        private float m_PhaseElapsedS;
        private float m_SimTimeS;
        private int m_CapturedFrameIndex;
        private bool m_UseDrawCallsCounter;

        private readonly List<FrameTelemetryRecord> m_Records = new List<FrameTelemetryRecord>(16384);
        private readonly FrameTiming[] m_FrameTimings = new FrameTiming[1];

        private ProfilerRecorder m_MainThreadRecorder;
        private ProfilerRecorder m_RenderThreadRecorder;
        private ProfilerRecorder m_SetPassRecorder;
        private ProfilerRecorder m_BatchesRecorder;
        private ProfilerRecorder m_DrawCallsRecorder;
        private ProfilerRecorder m_TrianglesRecorder;
        private ProfilerRecorder m_SystemMemoryRecorder;
        private ProfilerRecorder m_TotalReservedMemoryRecorder;
        private ProfilerRecorder m_GfxMemoryRecorder;
        private ProfilerRecorder m_TextureMemoryRecorder;

        private double m_SmoothedFps = 60.0;
        private string m_StatusBanner = "";

        private void Awake()
        {
            ResolveSubsystems();
            m_MatrixConfig = BenchmarkMatrixConfigData.LoadDefaultOrFile();
            m_Args = ParseCommandLine(Environment.GetCommandLineArgs(), m_MatrixConfig);
        }

        private void OnEnable()
        {
            StartProfilerRecorders();
        }

        private void OnDisable()
        {
            DisposeProfilerRecorders();
        }

        private void Start()
        {
            EnforceBenchmarkRules();
            if ((m_Args.automatedMode || m_Args.captureShots) &&
                (raceGridManager == null || raceGridManager.carPrefab == null || cameraRigController == null ||
                 qualityController == null || environmentController == null || trackSpline == null || !trackSpline.HasBenchmarkCircuit ||
                 raceGridManager.trackSpline != trackSpline))
            {
                Debug.LogError("Benchmark requires a complete scene, imported car and original circuit.");
                QuitApplication(2);
                return;
            }

            if (m_Args.captureShots)
            {
                m_Phase = RunnerPhase.CapturingScreenshots;
                StartCoroutine(CaptureAllContractScreenshotsCoroutine());
                return;
            }

            SetupRunScenario();

            if (m_Args.automatedMode)
            {
                if (raceGridManager.ActiveCarCount != m_Args.cars)
                {
                    Debug.LogError("Incomplete racing grid.");
                    QuitApplication(2);
                    return;
                }
                BeginWarmup();
                m_Phase = m_Args.warmupSeconds > 0f ? RunnerPhase.Warmup : RunnerPhase.Capturing;
                m_PhaseElapsedS = 0f;
                m_SimTimeS = 0f;
                m_CapturedFrameIndex = 0;
                m_Records.Clear();
                if (m_Records.Capacity < 16384) m_Records.Capacity = 16384;
                Debug.Log($"[BenchmarkRunner] Automated URP benchmark started: scenario={m_Args.scenario}, weather={m_Args.weather}, " +
                          $"cars={m_Args.cars}, camera={m_Args.camera}, quality={m_Args.quality}, ablation={m_Args.ablation}, " +
                          $"res={m_Args.width}x{m_Args.height}, warmup={m_Args.warmupSeconds}s, duration={m_Args.durationSeconds}s, output={m_Args.outputDir}");
            }
            else
            {
                m_Phase = RunnerPhase.Interactive;
                cameraRigController?.SetInteractiveHotkeys(true);
            }
        }

        // Use raw Windows QPC ticks. Unity's managed Stopwatch may use a scaled frequency.
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        private static extern bool QueryPerformanceCounter(out long ticks);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        private static extern bool QueryPerformanceFrequency(out long ticks);

        private long _readyQpc, _startQpc, _endQpc, _qpcHz;

        private void BeginWarmup()
        {
            if (!QueryPerformanceFrequency(out _qpcHz) || !QueryPerformanceCounter(out _readyQpc))
                throw new InvalidOperationException("Windows QPC unavailable");
            _startQpc = 0;
        }

        private float ReplayClock()
        {
            if (_startQpc == 0)
            {
                raceGridManager?.ResetReplay();
                QueryPerformanceCounter(out _startQpc);
            }
            QueryPerformanceCounter(out _endQpc);
            return (float)((_endQpc - _startQpc) / (double)_qpcHz);
        }

        private void Update()
        {
            if (m_Phase == RunnerPhase.CapturingScreenshots || m_Phase == RunnerPhase.Finished)
            {
                return;
            }

            float unscaledDt = Time.unscaledDeltaTime;
            float clampedSimDt = Mathf.Clamp(unscaledDt, 0.0005f, 0.05f);
            if (m_Phase == RunnerPhase.Capturing)
                m_SimTimeS = m_PhaseElapsedS = ReplayClock();
            else
                m_SimTimeS += clampedSimDt;

            if (m_Phase == RunnerPhase.Interactive)
            {
                HandleInteractiveHotkeys();
            }

            // 1. Optional deterministic CPU simulation load (EXP_CPU_SIM_22CAR)
            if (cpuSimulationLoad != null && cpuSimulationLoad.IsEnabled)
            {
                cpuSimulationLoad.StepWorkload(trackSpline, clampedSimDt);
            }

            // 2. Advance all cars along TrackSpline
            if (raceGridManager != null)
            {
                if (m_Phase == RunnerPhase.Capturing) raceGridManager.SeekReplay(m_SimTimeS);
                else raceGridManager.StepAllCars(clampedSimDt);
            }

            FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;

            // 3. Update active camera with zero damping
            if (cameraRigController != null)
            {
                cameraRigController.UpdateCameraTransform(hero, m_SimTimeS);
            }

            // 4. Sector visibility/shadow optimization & rival LOD tiering
            if (trackSectorOptimizer != null)
            {
                bool nightLights = environmentController != null && environmentController.ActivePreset != null && environmentController.ActivePreset.track_lights_on;
                trackSectorOptimizer.UpdateOptimization(hero, raceGridManager, cameraRigController != null ? cameraRigController.TargetCamera : Camera.main, nightLights);
            }

            // 5. Throttled adaptive rear-view mirror RenderTexture
            if (mirrorController != null)
            {
                mirrorController.TickMirror(hero, cameraRigController != null ? cameraRigController.ActiveCameraId : "tcam", clampedSimDt);
            }

            // 6. Frame timings & telemetry capture
            FrameTimingManager.CaptureFrameTimings();
            double instFps = unscaledDt > 1e-6f ? (1.0 / unscaledDt) : 0.0;
            m_SmoothedFps = m_SmoothedFps * 0.92 + instFps * 0.08;

            if (m_Phase == RunnerPhase.Warmup)
            {
                QueryPerformanceCounter(out long now);
                m_PhaseElapsedS = (float)((now - _readyQpc) / (double)_qpcHz);
                if (m_PhaseElapsedS >= m_Args.warmupSeconds)
                {
                    m_Phase = RunnerPhase.Capturing;
                    m_PhaseElapsedS = 0f;
                    m_CapturedFrameIndex = 0;
                    m_Records.Clear();
                    Debug.Log("[BenchmarkRunner] Warmup complete. Beginning telemetry capture...");
                }
            }
            else if (m_Phase == RunnerPhase.Capturing)
            {
                RecordFrameSample(hero, unscaledDt);
                if (m_PhaseElapsedS >= m_Args.durationSeconds)
                {
                    CompleteAndExitBenchmark();
                }
            }
        }

        private void OnGUI()
        {
            if (m_Phase != RunnerPhase.Interactive || !showInteractiveHud)
            {
                return;
            }

            FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;
            string weather = environmentController != null ? environmentController.ActiveWeatherId : "n/a";
            string cam = cameraRigController != null ? cameraRigController.ActiveCameraId : "n/a";
            string qual = qualityController != null ? qualityController.ActiveQualityTier : "n/a";
            string ablat = qualityController != null ? qualityController.ActiveAblation : "none";
            float speed = hero != null ? hero.SpeedKmh : 0f;
            float dist = hero != null ? hero.TrackDistanceM : 0f;
            int sector = hero != null ? hero.CurrentSectorId : 0;

            GUI.Box(new Rect(14, 14, 470, 152), "Formula-Racing-Benchmark | Unity 6 URP");
            GUI.Label(new Rect(24, 38, 450, 22), $"FPS: {m_SmoothedFps:F1}   Speed: {speed:F0} km/h   Dist: {dist:F0}m (S{sector})");
            GUI.Label(new Rect(24, 60, 450, 22), $"Cars: {(raceGridManager != null ? raceGridManager.ActiveCarCount : 0)}   Cam: {cam}   Weather: {weather}");
            GUI.Label(new Rect(24, 82, 450, 22), $"Quality: {qual}   Ablation: {ablat}   Manual(M): {(hero != null && hero.IsManualMode ? "ON" : "OFF")}");
            GUI.Label(new Rect(24, 106, 450, 22), "Keys: [1-5/C] Cam | [F1-F4] Weather | [F5-F8] Quality | [N] Cars | [M] Drive | [H] HUD | [Esc] Quit");
            if (!string.IsNullOrEmpty(m_StatusBanner))
            {
                GUI.Label(new Rect(24, 128, 450, 22), m_StatusBanner);
            }
        }

        private void HandleInteractiveHotkeys()
        {
            if (Input.GetKeyDown(KeyCode.Escape))
            {
                QuitApplication(0);
                return;
            }

            if (Input.GetKeyDown(KeyCode.H))
            {
                showInteractiveHud = !showInteractiveHud;
            }

            cameraRigController?.HandleInteractiveInput();

            if (Input.GetKeyDown(KeyCode.N) && raceGridManager != null)
            {
                int current = raceGridManager.ActiveCarCount;
                int next = current < 5 ? 5 : (current < 10 ? 10 : (current < 22 ? 22 : 1));
                string scen = next == 1 ? "single_tt" : (next == 5 ? "pack_5" : (next == 10 ? "pack_10" : "grid_22"));
                float dist = raceGridManager.HeroCar != null ? raceGridManager.HeroCar.TrackDistanceM : 0f;
                raceGridManager.SpawnScenarioGrid(scen, next, dist, true);
                m_StatusBanner = $"Grid switched to {next} car(s) ({scen})";
            }

            if (Input.GetKeyDown(KeyCode.F1)) environmentController?.ApplyWeather("sunny_noon");
            else if (Input.GetKeyDown(KeyCode.F2)) environmentController?.ApplyWeather("sunset_dusk");
            else if (Input.GetKeyDown(KeyCode.F3)) environmentController?.ApplyWeather("overcast_wet");
            else if (Input.GetKeyDown(KeyCode.F4)) environmentController?.ApplyWeather("night_race");
            else if (Input.GetKeyDown(KeyCode.F5)) qualityController?.ApplyQualityAndAblation("performance", "none");
            else if (Input.GetKeyDown(KeyCode.F6)) qualityController?.ApplyQualityAndAblation("balanced", "none");
            else if (Input.GetKeyDown(KeyCode.F7)) qualityController?.ApplyQualityAndAblation("quality", "none");
            else if (Input.GetKeyDown(KeyCode.F8)) qualityController?.ApplyQualityAndAblation("ultra", "none");
            else if (Input.GetKeyDown(KeyCode.F9))
            {
                string shotDir = Path.Combine(Application.persistentDataPath, "Screenshots");
                Directory.CreateDirectory(shotDir);
                string file = Path.Combine(shotDir, $"urp_manual_{DateTime.Now:yyyyMMdd_HHmmss}.png");
                ScreenCapture.CaptureScreenshot(file);
                m_StatusBanner = $"Saved screenshot: {file}";
            }
        }

        private void ResolveSubsystems()
        {
            if (trackSpline == null) trackSpline = FindFirstObjectByType<TrackSpline>();
            if (raceGridManager == null) raceGridManager = FindFirstObjectByType<RaceGridManager>();
            if (cameraRigController == null) cameraRigController = FindFirstObjectByType<CameraRigController>();
            if (environmentController == null) environmentController = FindFirstObjectByType<EnvironmentController>();
            if (trackSectorOptimizer == null) trackSectorOptimizer = FindFirstObjectByType<TrackSectorOptimizer>();
            if (mirrorController == null) mirrorController = FindFirstObjectByType<AdaptiveMirrorController>();
            if (cpuSimulationLoad == null) cpuSimulationLoad = FindFirstObjectByType<CpuSimulationLoad>();
            if (qualityController == null) qualityController = FindFirstObjectByType<UrpQualityAndAblationController>();
        }

        private void EnforceBenchmarkRules()
        {
            // Strictly enforce Configs/benchmark_matrix.json rules
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1;
            Application.runInBackground = true;
            ScalableBufferManager.ResizeBuffers(1.0f, 1.0f);
            UnityEngine.Random.InitState(m_Args.seed);

            if (m_Args.automatedMode || m_Args.captureShots)
            {
                Screen.SetResolution(m_Args.width, m_Args.height, FullScreenMode.FullScreenWindow);
            }
        }

        private void SetupRunScenario()
        {
            trackSpline?.EnsureInitialized();

            int carCount = m_Args.cars;
            float startDist = -1f;
            if (m_MatrixConfig.scenarios.TryGetValue(m_Args.scenario, out ScenarioConfigData scen))
            {
                if (!m_Args.carsExplicitlySet)
                {
                    carCount = scen.cars;
                }
                startDist = scen.start_dist_m;
            }

            raceGridManager?.SpawnScenarioGrid(m_Args.scenario, carCount, startDist, !m_Args.automatedMode);
            environmentController?.ApplyWeather(m_Args.weather);
            cameraRigController?.SetCameraMode(m_Args.camera);
            qualityController?.ApplyQualityAndAblation(m_Args.quality, m_Args.ablation);
            cpuSimulationLoad?.SetEnabled(m_Args.cpuSimLoad, m_Args.seed);

            FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;
            cameraRigController?.UpdateCameraTransform(hero, 0f);
            bool nightLights = environmentController != null && environmentController.ActivePreset != null && environmentController.ActivePreset.track_lights_on;
            trackSectorOptimizer?.ForceRefresh(hero, raceGridManager, cameraRigController != null ? cameraRigController.TargetCamera : Camera.main, nightLights);
        }

        private void StartProfilerRecorders()
        {
            m_MainThreadRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Internal, "Main Thread", 15);
            m_RenderThreadRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Render Thread", 15);
            if (!m_RenderThreadRecorder.Valid)
            {
                m_RenderThreadRecorder.Dispose();
                m_RenderThreadRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Internal, "Render Thread", 15);
            }

            m_SetPassRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "SetPass Calls Count");
            m_BatchesRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Batches Count");
            m_DrawCallsRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Draw Calls Count");
            m_TrianglesRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Triangles Count");
            m_SystemMemoryRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Memory, "System Used Memory");
            m_TotalReservedMemoryRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Memory, "Total Reserved Memory");
            m_GfxMemoryRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Memory, "Gfx Reserved Memory");
            m_TextureMemoryRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Memory, "Texture Memory");
            m_UseDrawCallsCounter = m_DrawCallsRecorder.Valid;
        }

        private void DisposeProfilerRecorders()
        {
            if (m_MainThreadRecorder.Valid) m_MainThreadRecorder.Dispose();
            if (m_RenderThreadRecorder.Valid) m_RenderThreadRecorder.Dispose();
            if (m_SetPassRecorder.Valid) m_SetPassRecorder.Dispose();
            if (m_BatchesRecorder.Valid) m_BatchesRecorder.Dispose();
            if (m_DrawCallsRecorder.Valid) m_DrawCallsRecorder.Dispose();
            if (m_TrianglesRecorder.Valid) m_TrianglesRecorder.Dispose();
            if (m_SystemMemoryRecorder.Valid) m_SystemMemoryRecorder.Dispose();
            if (m_TotalReservedMemoryRecorder.Valid) m_TotalReservedMemoryRecorder.Dispose();
            if (m_GfxMemoryRecorder.Valid) m_GfxMemoryRecorder.Dispose();
            if (m_TextureMemoryRecorder.Valid) m_TextureMemoryRecorder.Dispose();
        }

        private void RecordFrameSample(FormulaCarController hero, float unscaledDt)
        {
            double frameMs = unscaledDt * 1000.0;
            double cpuMs = m_MainThreadRecorder.Valid ? m_MainThreadRecorder.LastValue * 1e-6 : frameMs;
            double gpuMs = 0.0;

            uint timingsRead = FrameTimingManager.GetLatestTimings(1, m_FrameTimings);
            if (timingsRead > 0)
            {
                if (m_FrameTimings[0].gpuFrameTime > 0.0)
                {
                    gpuMs = m_FrameTimings[0].gpuFrameTime;
                }
                if (m_FrameTimings[0].cpuFrameTime > 0.0 && (!m_MainThreadRecorder.Valid || cpuMs <= 0.0))
                {
                    cpuMs = m_FrameTimings[0].cpuFrameTime;
                }
            }

            double renderThreadMs = m_RenderThreadRecorder.Valid ? m_RenderThreadRecorder.LastValue * 1e-6 : 0.0;
            long batches = m_BatchesRecorder.Valid ? m_BatchesRecorder.LastValue : 0;
            long setPass = m_SetPassRecorder.Valid ? m_SetPassRecorder.LastValue : 0;
            long drawCalls = (m_UseDrawCallsCounter && m_DrawCallsRecorder.LastValue > 0) ? m_DrawCallsRecorder.LastValue : batches;
            long triangles = m_TrianglesRecorder.Valid ? m_TrianglesRecorder.LastValue : 0;

            long ramBytes = m_SystemMemoryRecorder.Valid && m_SystemMemoryRecorder.LastValue > 0
                ? m_SystemMemoryRecorder.LastValue
                : (m_TotalReservedMemoryRecorder.Valid ? m_TotalReservedMemoryRecorder.LastValue : 0);
            double ramMb = ramBytes / (1024.0 * 1024.0);

            long vramBytes = m_GfxMemoryRecorder.Valid && m_GfxMemoryRecorder.LastValue > 0
                ? m_GfxMemoryRecorder.LastValue
                : (m_TextureMemoryRecorder.Valid ? m_TextureMemoryRecorder.LastValue : 0);
            double vramMb = vramBytes / (1024.0 * 1024.0);

            m_Records.Add(new FrameTelemetryRecord
            {
                frameIdx = m_CapturedFrameIndex++,
                simTimeS = m_PhaseElapsedS,
                trackDistM = hero != null ? hero.TrackDistanceM : 0f,
                speedKmh = hero != null ? hero.SpeedKmh : 0f,
                frameTimeMs = frameMs,
                cpuTimeMs = cpuMs,
                gpuTimeMs = gpuMs,
                renderThreadMs = renderThreadMs,
                drawCalls = drawCalls,
                batches = batches,
                setPassCalls = setPass,
                triangles = triangles,
                ramMb = ramMb,
                vramMb = vramMb
            });
        }

        private void CompleteAndExitBenchmark()
        {
            m_Phase = RunnerPhase.Finished;

            string outDir = string.IsNullOrEmpty(m_Args.outputDir)
                ? Path.Combine(Application.persistentDataPath, "BenchmarkRun")
                : m_Args.outputDir;

            try
            {
                Directory.CreateDirectory(outDir);
                WriteTelemetryCsv(Path.Combine(outDir, "engine_frames.csv"));
                WriteRunSummaryJson(Path.Combine(outDir, "run_summary.json"));
                Debug.Log($"[BenchmarkRunner] Wrote {m_Records.Count} frames to '{outDir}'. Exiting with code 0.");
            }
            catch (Exception ex)
            {
                Debug.LogError($"[BenchmarkRunner] Failed to write benchmark telemetry: {ex}");
                QuitApplication(1);
                return;
            }

            QuitApplication(0);
        }

        private void WriteTelemetryCsv(string csvPath)
        {
            // Exact columns locked in Configs/benchmark_matrix.json -> telemetry_csv_columns
            using (var writer = new StreamWriter(csvPath, false, new UTF8Encoding(false), 65536))
            {
                writer.WriteLine("frame_idx,sim_time_s,track_dist_m,speed_kmh,frame_time_ms,cpu_time_ms,gpu_time_ms,render_thread_ms,draw_calls,triangles,ram_mb,vram_mb");
                var ci = CultureInfo.InvariantCulture;

                for (int i = 0; i < m_Records.Count; i++)
                {
                    FrameTelemetryRecord r = m_Records[i];
                    writer.Write(r.frameIdx.ToString(ci)); writer.Write(',');
                    writer.Write(r.simTimeS.ToString("F4", ci)); writer.Write(',');
                    writer.Write(r.trackDistM.ToString("F2", ci)); writer.Write(',');
                    writer.Write(r.speedKmh.ToString("F2", ci)); writer.Write(',');
                    writer.Write(r.frameTimeMs.ToString("F4", ci)); writer.Write(',');
                    writer.Write(r.cpuTimeMs.ToString("F4", ci)); writer.Write(',');
                    writer.Write(r.gpuTimeMs.ToString("F4", ci)); writer.Write(',');
                    writer.Write(r.renderThreadMs.ToString("F4", ci)); writer.Write(',');
                    writer.Write(r.drawCalls.ToString(ci)); writer.Write(',');
                    writer.Write(r.triangles.ToString(ci)); writer.Write(',');
                    writer.Write(r.ramMb.ToString("F2", ci)); writer.Write(',');
                    writer.WriteLine(r.vramMb.ToString("F2", ci));
                }
            }
        }

        private void WriteRunSummaryJson(string jsonPath)
        {
            int n = m_Records.Count;
            double[] frameTimes = new double[n];
            double sumFrame = 0, sumCpu = 0, sumGpu = 0, sumRender = 0;
            double sumDrawCalls = 0, sumBatches = 0, sumSetPass = 0, sumTris = 0;
            double sumRam = 0, peakRam = 0, sumVram = 0, peakVram = 0;
            int stutter33 = 0;
            int stutterSpike2x = 0;

            double stutterThreshMs = m_MatrixConfig != null ? m_MatrixConfig.stutter_threshold_ms : 33.33;
            double spikeFactor = m_MatrixConfig != null ? m_MatrixConfig.stutter_spike_factor : 2.0;

            // Rolling 30-frame window for 2x spike detection
            double rollingSum = 0.0;
            const int rollingWindow = 30;

            for (int i = 0; i < n; i++)
            {
                FrameTelemetryRecord r = m_Records[i];
                frameTimes[i] = r.frameTimeMs;
                sumFrame += r.frameTimeMs;
                sumCpu += r.cpuTimeMs;
                sumGpu += r.gpuTimeMs;
                sumRender += r.renderThreadMs;
                sumDrawCalls += r.drawCalls;
                sumBatches += r.batches;
                sumSetPass += r.setPassCalls;
                sumTris += r.triangles;
                sumRam += r.ramMb;
                if (r.ramMb > peakRam) peakRam = r.ramMb;
                sumVram += r.vramMb;
                if (r.vramMb > peakVram) peakVram = r.vramMb;

                if (r.frameTimeMs > stutterThreshMs) stutter33++;

                if (i >= rollingWindow)
                {
                    double rollingAvg = rollingSum / rollingWindow;
                    if (rollingAvg > 0.0 && r.frameTimeMs > rollingAvg * spikeFactor)
                    {
                        stutterSpike2x++;
                    }
                    rollingSum -= m_Records[i - rollingWindow].frameTimeMs;
                }
                rollingSum += r.frameTimeMs;
            }

            Array.Sort(frameTimes);
            double avgFrameMs = n > 0 ? sumFrame / n : 0.0;
            double avgFps = avgFrameMs > 0.0 ? 1000.0 / avgFrameMs : 0.0;
            double p50 = Percentile(frameTimes, 0.50);
            double p95 = Percentile(frameTimes, 0.95);
            double p99 = Percentile(frameTimes, 0.99);
            double p999 = Percentile(frameTimes, 0.999);
            double low1PctFps = p99 > 0.0 ? 1000.0 / p99 : 0.0;
            double low01PctFps = p999 > 0.0 ? 1000.0 / p999 : 0.0;

            var summary = new Dictionary<string, object>
            {
                { "schema_version", "1.0.0" },
                { "engine", "Unity-URP" },
                { "ready_qpc", _readyQpc }, { "start_qpc", _startQpc }, { "end_qpc", _endQpc },
                { "render_pid", System.Diagnostics.Process.GetCurrentProcess().Id },
                { "presentation", Screen.fullScreenMode.ToString() },
                { "unity_version", Application.unityVersion },
                { "timestamp_utc", DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture) },
                { "is_development_build", Debug.isDebugBuild },
                {
                    "cli_args", new Dictionary<string, object>
                    {
                        { "scenario", m_Args.scenario },
                        { "weather", m_Args.weather },
                        { "cars", raceGridManager != null ? raceGridManager.ActiveCarCount : m_Args.cars },
                        { "camera", m_Args.camera },
                        { "quality", m_Args.quality },
                        { "ablation", m_Args.ablation },
                        { "width", m_Args.width },
                        { "height", m_Args.height },
                        { "actual_width", Screen.width },
                        { "actual_height", Screen.height },
                        { "internal_render_width", Mathf.RoundToInt(Screen.width * ((GraphicsSettings.currentRenderPipeline as UnityEngine.Rendering.Universal.UniversalRenderPipelineAsset)?.renderScale ?? 1.0f)) },
                        { "internal_render_height", Mathf.RoundToInt(Screen.height * ((GraphicsSettings.currentRenderPipeline as UnityEngine.Rendering.Universal.UniversalRenderPipelineAsset)?.renderScale ?? 1.0f)) },
                        { "vsync", QualitySettings.vSyncCount },
                        { "fps_cap", Application.targetFrameRate },
                        { "warmup_s", m_Args.warmupSeconds },
                        { "duration_s", m_Args.durationSeconds },
                        { "seed", m_Args.seed },
                        { "cpu_sim_load", m_Args.cpuSimLoad ? 1 : 0 }
                    }
                },
                {
                    "hardware", new Dictionary<string, object>
                    {
                        { "gpu_name", SystemInfo.graphicsDeviceName },
                        { "gpu_api", SystemInfo.graphicsDeviceType.ToString() },
                        { "gpu_vram_total_mb", SystemInfo.graphicsMemorySize },
                        { "cpu_name", SystemInfo.processorType },
                        { "cpu_cores", SystemInfo.processorCount },
                        { "system_ram_total_mb", SystemInfo.systemMemorySize },
                        { "os", SystemInfo.operatingSystem }
                    }
                },
                {
                    "metrics", new Dictionary<string, object>
                    {
                        { "captured_frames", n },
                        { "avg_fps", Math.Round(avgFps, 3) },
                        { "avg_frame_time_ms", Math.Round(avgFrameMs, 4) },
                        { "p50_frame_time_ms", Math.Round(p50, 4) },
                        { "p95_frame_time_ms", Math.Round(p95, 4) },
                        { "p99_frame_time_ms", Math.Round(p99, 4) },
                        { "p99_9_frame_time_ms", Math.Round(p999, 4) },
                        { "low_1pct_fps", Math.Round(low1PctFps, 3) },
                        { "low_0_1pct_fps", Math.Round(low01PctFps, 3) },
                        { "min_frame_time_ms", n > 0 ? Math.Round(frameTimes[0], 4) : 0.0 },
                        { "max_frame_time_ms", n > 0 ? Math.Round(frameTimes[n - 1], 4) : 0.0 },
                        { "stutter_count_gt_33_33ms", stutter33 },
                        { "stutter_spike_count_2x_rolling", stutterSpike2x },
                        { "avg_cpu_time_ms", n > 0 ? Math.Round(sumCpu / n, 4) : 0.0 },
                        { "avg_gpu_time_ms", n > 0 ? Math.Round(sumGpu / n, 4) : 0.0 },
                        { "avg_render_thread_ms", n > 0 ? Math.Round(sumRender / n, 4) : 0.0 },
                        { "avg_draw_calls", n > 0 ? Math.Round(sumDrawCalls / n, 2) : 0.0 },
                        { "avg_batches", n > 0 ? Math.Round(sumBatches / n, 2) : 0.0 },
                        { "avg_setpass_calls", n > 0 ? Math.Round(sumSetPass / n, 2) : 0.0 },
                        { "avg_triangles", n > 0 ? Math.Round(sumTris / n, 1) : 0.0 },
                        { "avg_ram_mb", n > 0 ? Math.Round(sumRam / n, 2) : 0.0 },
                        { "peak_ram_mb", Math.Round(peakRam, 2) },
                        { "avg_vram_mb_engine_est", n > 0 ? Math.Round(sumVram / n, 2) : 0.0 },
                        { "peak_vram_mb_engine_est", Math.Round(peakVram, 2) },
                        { "cpu_sim_load_avg_ms", cpuSimulationLoad != null && cpuSimulationLoad.IsEnabled ? Math.Round(cpuSimulationLoad.AverageStepMs, 4) : 0.0 }
                    }
                },
                {
                    "unity_metric_definitions", new Dictionary<string, object>
                    {
                        { "draw_calls_csv_source", m_UseDrawCallsCounter ? "Unity Profiler 'Draw Calls Count' (fallback to 'Batches Count' if 0)" : "Unity Profiler 'Batches Count'" },
                        { "batches_definition", "Unity Render 'Batches Count' (post-SRP-Batcher & instancing submission batches; note GPU Resident Drawer indirect batches differ from legacy Draw Calls)" },
                        { "setpass_calls_definition", "Unity Render 'SetPass Calls Count' (shader pass / state switches per frame)" },
                        { "gpu_time_definition", "Unity FrameTimingManager.gpuFrameTime (requires PlayerSettings.enableFrameTimingStats=true in Release builds)" },
                        { "vram_mb_definition", "Unity Profiler 'Gfx Reserved Memory' engine-side estimate; external nvidia-smi / NVML log is authoritative VRAM ground truth" },
                        { "authoritative_frametime_note", "External PresentMon capture is authoritative cross-engine presentation frame-time truth" }
                    }
                },
                {
                    "pipeline_state", qualityController != null
                        ? qualityController.GetActivePipelineTelemetry()
                        : new Dictionary<string, object>()
                }
            };

            File.WriteAllText(jsonPath, MiniJson.Serialize(summary, true), new UTF8Encoding(false));
        }

        private IEnumerator CaptureAllContractScreenshotsCoroutine()
        {
            trackSpline?.EnsureInitialized();
            qualityController?.ApplyQualityAndAblation(m_Args.quality, m_Args.ablation);

            string baseOut = string.IsNullOrEmpty(m_Args.outputDir)
                ? Path.Combine(Application.persistentDataPath, "Screenshots")
                : m_Args.outputDir;

            string folderName = Path.GetFileName(baseOut.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
            string shotsDir = (!string.IsNullOrEmpty(baseOut) &&
                (baseOut.IndexOf("screenshot", StringComparison.OrdinalIgnoreCase) >= 0 ||
                 (!string.IsNullOrEmpty(folderName) && folderName.IndexOf("shots", StringComparison.OrdinalIgnoreCase) >= 0)))
                ? baseOut
                : Path.Combine(baseOut, "screenshots");

            Directory.CreateDirectory(shotsDir);

            // Allow initial resolution switch & pipeline warmup
            for (int f = 0; f < 8; f++) yield return null;

            var manifestEntries = new List<object>();
            List<ScreenshotShotPlanData> plan = m_MatrixConfig.screenshot_capture_plan;

            for (int i = 0; i < plan.Count; i++)
            {
                ScreenshotShotPlanData shot = plan[i];
                bool isShowcase = string.Equals(shot.camera, "showcase", StringComparison.OrdinalIgnoreCase);

                raceGridManager?.SpawnScenarioGrid(isShowcase ? "showcase" : "grid_22", shot.cars, shot.track_dist_m, false);
                raceGridManager?.SetPackAtDistance(shot.track_dist_m, isShowcase);
                environmentController?.ApplyWeather(shot.weather);
                cameraRigController?.SetCameraMode(shot.camera);
                qualityController?.ApplyQualityAndAblation(m_Args.quality, m_Args.ablation);

                FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;
                cameraRigController?.UpdateCameraTransform(hero, 0f);
                bool nightLights = environmentController != null && environmentController.ActivePreset != null && environmentController.ActivePreset.track_lights_on;
                trackSectorOptimizer?.ForceRefresh(hero, raceGridManager, cameraRigController != null ? cameraRigController.TargetCamera : Camera.main, nightLights);

                // Wait 12 frames for TAA/STP history, shadow cascades, and mipmap streaming to stabilize
                for (int settle = 0; settle < 12; settle++)
                {
                    cameraRigController?.UpdateCameraTransform(hero, 0f);
                    mirrorController?.TickMirror(hero, shot.camera, 0.05f);
                    yield return null;
                }

                yield return new WaitForEndOfFrame();

                string filePath = Path.Combine(shotsDir, shot.id + ".png");
                Texture2D captured = ScreenCapture.CaptureScreenshotAsTexture();
                if (captured != null)
                {
                    byte[] pngBytes = captured.EncodeToPNG();
                    File.WriteAllBytes(filePath, pngBytes);
                    Destroy(captured);
                    Debug.Log($"[BenchmarkRunner] Captured screenshot {i + 1}/{plan.Count}: {filePath}");
                }

                manifestEntries.Add(new Dictionary<string, object>
                {
                    { "id", shot.id },
                    { "file", filePath },
                    { "weather", shot.weather },
                    { "camera", shot.camera },
                    { "cars", shot.cars },
                    { "track_dist_m", shot.track_dist_m },
                    { "width", Screen.width },
                    { "height", Screen.height }
                });
            }

            var manifest = new Dictionary<string, object>
            {
                { "engine", "Unity-URP" },
                { "render_pid", System.Diagnostics.Process.GetCurrentProcess().Id },
                { "presentation", Screen.fullScreenMode.ToString() },
                { "quality", m_Args.quality },
                { "ablation", m_Args.ablation },
                { "timestamp_utc", DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture) },
                { "shots", manifestEntries }
            };
            File.WriteAllText(Path.Combine(shotsDir, "screenshots_manifest.json"), MiniJson.Serialize(manifest, true), new UTF8Encoding(false));

            m_Phase = RunnerPhase.Finished;
            QuitApplication(0);
        }

        private static double Percentile(double[] sorted, double p)
        {
            if (sorted == null || sorted.Length == 0) return 0.0;
            if (sorted.Length == 1) return sorted[0];
            double idx = p * (sorted.Length - 1);
            int lo = (int)Math.Floor(idx);
            int hi = (int)Math.Ceiling(idx);
            if (lo == hi) return sorted[lo];
            double frac = idx - lo;
            return sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
        }

        private static BenchmarkCliArgs ParseCommandLine(string[] args, BenchmarkMatrixConfigData matrix)
        {
            var parsed = new BenchmarkCliArgs
            {
                automatedMode = false,
                scenario = "single_tt",
                weather = "sunny_noon",
                cars = 1,
                carsExplicitlySet = false,
                camera = "tcam",
                quality = "balanced",
                ablation = "none",
                width = 1920,
                height = 1200,
                warmupSeconds = matrix != null ? matrix.warmup_seconds : 30f,
                durationSeconds = matrix != null ? matrix.capture_seconds : 60f,
                seed = matrix != null ? matrix.fixed_seed : 20260101,
                cpuSimLoad = false,
                captureShots = false,
                outputDir = ""
            };

            if (args == null) return parsed;

            for (int i = 0; i < args.Length; i++)
            {
                string raw = args[i];
                if (string.IsNullOrEmpty(raw) || !raw.StartsWith("--", StringComparison.Ordinal))
                {
                    continue;
                }

                string key = raw;
                string value = null;
                int eqIdx = raw.IndexOf('=');
                if (eqIdx > 0)
                {
                    key = raw.Substring(0, eqIdx);
                    value = raw.Substring(eqIdx + 1);
                }
                else if (i + 1 < args.Length && !args[i + 1].StartsWith("--", StringComparison.Ordinal))
                {
                    value = args[++i];
                }

                switch (key.ToLowerInvariant())
                {
                    case "--scenario":
                        if (!string.IsNullOrEmpty(value)) parsed.scenario = value.Trim();
                        parsed.automatedMode = true;
                        break;
                    case "--weather":
                        if (!string.IsNullOrEmpty(value)) parsed.weather = value.Trim();
                        break;
                    case "--cars":
                        if (int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int c))
                        {
                            parsed.cars = Mathf.Clamp(c, 1, 22);
                            parsed.carsExplicitlySet = true;
                        }
                        break;
                    case "--camera":
                        if (!string.IsNullOrEmpty(value)) parsed.camera = value.Trim();
                        break;
                    case "--quality":
                        if (!string.IsNullOrEmpty(value)) parsed.quality = value.Trim();
                        break;
                    case "--ablation":
                        if (!string.IsNullOrEmpty(value)) parsed.ablation = value.Trim();
                        break;
                    case "--width":
                        if (int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int w))
                        {
                            parsed.width = Mathf.Clamp(w, 640, 7680);
                        }
                        break;
                    case "--height":
                        if (int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int h))
                        {
                            parsed.height = Mathf.Clamp(h, 480, 4320);
                        }
                        break;
                    case "--warmup":
                        if (float.TryParse(value, NumberStyles.Float, CultureInfo.InvariantCulture, out float wu))
                        {
                            parsed.warmupSeconds = Mathf.Max(0f, wu);
                        }
                        break;
                    case "--duration":
                        if (float.TryParse(value, NumberStyles.Float, CultureInfo.InvariantCulture, out float dur))
                        {
                            parsed.durationSeconds = Mathf.Max(1f, dur);
                        }
                        parsed.automatedMode = true;
                        break;
                    case "--seed":
                        if (int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int sd))
                        {
                            parsed.seed = sd;
                        }
                        break;
                    case "--cpu-sim-load":
                        parsed.cpuSimLoad = value == "1" || string.Equals(value, "true", StringComparison.OrdinalIgnoreCase);
                        break;
                    case "--capture-shots":
                        parsed.captureShots = value == "1" || string.Equals(value, "true", StringComparison.OrdinalIgnoreCase);
                        if (parsed.captureShots) parsed.automatedMode = true;
                        break;
                    case "--output-dir":
                        if (!string.IsNullOrEmpty(value))
                        {
                            parsed.outputDir = value.Trim();
                            parsed.automatedMode = true;
                        }
                        break;
                }
            }

            return parsed;
        }

        private static void QuitApplication(int exitCode)
        {
#if UNITY_EDITOR
            UnityEditor.EditorApplication.isPlaying = false;
#else
            Application.Quit(exitCode);
#endif
        }
    }
}
