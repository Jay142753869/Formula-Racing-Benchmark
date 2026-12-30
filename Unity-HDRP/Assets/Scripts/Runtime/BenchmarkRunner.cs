using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using Unity.Profiling;
using UnityEngine;
using UnityEngine.Profiling;
using UnityEngine.Rendering;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Unified headless/standalone benchmark orchestrator for Unity 6 HDRP.
    /// Implements the exact CLI contract, 12-column telemetry CSV, run_summary.json,
    /// 30s warmup + 60-120s capture lifecycle, and deterministic 10-shot PNG capture
    /// specified in Configs/benchmark_matrix.json.
    /// </summary>
    public sealed class BenchmarkRunner : MonoBehaviour
    {
        [Header("Core Subsystems")]
        public TrackSpline trackSpline;
        public RaceGridManager raceGridManager;
        public CameraRigController cameraRig;
        public HdrpEnvironmentController environmentController;
        public HdrpQualityAndAblationController qualityAblationController;
        public TrackSectorOptimizer sectorOptimizer;
        public AdaptiveMirrorController mirrorController;
        public CpuSimulationLoad cpuSimulationLoad;

        [Header("Default Interactive Settings (Overridden by CLI)")]
        public string defaultScenario = "single_tt";
        public string defaultWeather = "sunny_noon";
        public int defaultCars = 1;
        public string defaultCamera = "tcam";
        public string defaultQuality = "balanced";
        public string defaultAblation = "none";
        public int defaultWidth = 1920;
        public int defaultHeight = 1200;
        public float defaultWarmupSeconds = 30.0f;
        public float defaultDurationSeconds = 60.0f;
        public int defaultSeed = 20260101;
        public bool defaultCpuSimLoad = false;
        public bool defaultCaptureShots = false;

        private struct CliOptions
        {
            public string Scenario;
            public string Weather;
            public int Cars;
            public bool CarsExplicitlySet;
            public string Camera;
            public string Quality;
            public string Ablation;
            public int Width;
            public int Height;
            public float WarmupSeconds;
            public float DurationSeconds;
            public int Seed;
            public bool CpuSimLoad;
            public bool CaptureShots;
            public string OutputDir;
            public bool AutomatedRun;
        }

        private struct FrameSample
        {
            public int FrameIdx;
            public float SimTimeS;
            public float TrackDistM;
            public float SpeedKmh;
            public double FrameTimeMs;
            public double CpuTimeMs;
            public double GpuTimeMs;
            public double RenderThreadMs;
            public long DrawCalls;
            public long SetPassCalls;
            public long Triangles;
            public double RamMb;
            public double VramMb;
        }

        private CliOptions _cli;
        private BenchmarkMatrixConfig _matrixConfig;
        private CircuitData _circuitData;
        private CameraConfigCollection _cameraConfig;
        private Dictionary<string, WeatherPresetData> _weatherPresets;
        private Dictionary<string, HdrpQualityTierData> _qualityTiers;

        private readonly List<FrameSample> _capturedSamples = new List<FrameSample>(16384);
        private readonly FrameTiming[] _frameTimings = new FrameTiming[1];

        private ProfilerRecorder _mainThreadRecorder;
        private ProfilerRecorder _renderThreadRecorder;
        private ProfilerRecorder _drawCallsRecorder;
        private ProfilerRecorder _setPassCallsRecorder;
        private ProfilerRecorder _trianglesRecorder;
        private ProfilerRecorder _systemMemRecorder;
        private ProfilerRecorder _gfxMemRecorder;

        private bool _isCapturingMode;
        private bool _isBenchmarkActive;
        private bool _warmupCompleted;
        private bool _hasFinished;

        private float _sceneStartRealtime;
        private float _sceneLoadTimeMs;
        private float _firstFrameTimeMs;
        private bool _recordedFirstFrame;
        private float _phaseElapsedS;
        private float _simTimeS;
        private int _warmupFrameCount;
        private int _capturedFrameIndex;
        private bool _showInteractiveHud = true;
        private double _smoothedFps = 60.0;
        private string _interactiveStatus = "";
        private static readonly string[] InteractiveCameraOrder = { "tcam", "cockpit", "chase", "trackside", "showcase" };

        private void Awake()
        {
            _sceneStartRealtime = Time.realtimeSinceStartup;
            Application.runInBackground = true;
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1;

            // Lock native resolution scale 1.0 (dynamic resolution OFF per benchmark rules)
            DynamicResolutionHandler.SetDynamicResScaler(() => 100.0f, DynamicResScalePolicyType.ReturnsPercentage);

            ParseCommandLine();
            ResolveSubsystems();
            LoadAllConfigs();
        }

        private void Start()
        {
            // Apply target resolution early in standalone release runs
            if (!Application.isEditor && _cli.Width > 0 && _cli.Height > 0)
            {
                Screen.SetResolution(_cli.Width, _cli.Height, FullScreenMode.FullScreenWindow);
            }

            UnityEngine.Random.InitState(_cli.Seed);
            InitializeSubsystems();
            if ((_cli.AutomatedRun || _cli.CaptureShots) &&
                (raceGridManager == null || raceGridManager.carPrefab == null || cameraRig == null ||
                 qualityAblationController == null || environmentController == null || trackSpline == null || !trackSpline.HasBenchmarkCircuit ||
                 raceGridManager.trackSpline != trackSpline))
            {
                Debug.LogError("Benchmark requires a complete scene, imported car and original circuit.");
                ExitCleanly(2);
                return;
            }
            StartProfilerRecorders();

            _sceneLoadTimeMs = (Time.realtimeSinceStartup - _sceneStartRealtime) * 1000.0f;

            if (_cli.CaptureShots)
            {
                _isCapturingMode = true;
                StartCoroutine(RunDeterministicScreenshotPlan());
            }
            else
            {
                ApplyScenarioRuntimeConfig();
                _isBenchmarkActive = true;
                _phaseElapsedS = 0.0f;
                _simTimeS = 0.0f;
                if (_cli.AutomatedRun && raceGridManager.ActiveCarCount != _cli.Cars)
                {
                    Debug.LogError("Incomplete racing grid.");
                    ExitCleanly(2);
                    return;
                }
                BeginWarmup();
                _warmupCompleted = (_cli.WarmupSeconds <= 0.001f);
                Debug.Log(
                    $"[BenchmarkRunner] HDRP benchmark started | scenario={_cli.Scenario} weather={_cli.Weather} " +
                    $"cars={_cli.Cars} camera={_cli.Camera} quality={_cli.Quality} ablation={_cli.Ablation} " +
                    $"res={_cli.Width}x{_cli.Height} warmup={_cli.WarmupSeconds}s duration={_cli.DurationSeconds}s " +
                    $"cpuSimLoad={_cli.CpuSimLoad} outputDir={_cli.OutputDir}");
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
            if (!_recordedFirstFrame)
            {
                _firstFrameTimeMs = (Time.realtimeSinceStartup - _sceneStartRealtime) * 1000.0f;
                _recordedFirstFrame = true;
            }

            if (_isCapturingMode || !_isBenchmarkActive || _hasFinished)
            {
                return;
            }

            // Re-enforce benchmark frame-pacing invariants
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1;

            float unscaledDt = Time.unscaledDeltaTime;
            float simDt = Mathf.Clamp(unscaledDt, 0.0005f, 0.05f);
            if (_warmupCompleted && _cli.AutomatedRun)
                _simTimeS = _phaseElapsedS = ReplayClock();
            else
                _simTimeS += simDt;

            if (!_cli.AutomatedRun)
            {
                HandleInteractiveHotkeys();
            }

            // 1. Step deterministic race pack kinematics
            if (raceGridManager != null)
            {
                if (_warmupCompleted && _cli.AutomatedRun) raceGridManager.SeekReplay(_simTimeS);
                else raceGridManager.StepSimulation(simDt);
            }

            FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;
            float heroDist = hero != null ? hero.TrackDistanceM : 0.0f;
            float heroSpeed = hero != null ? hero.CurrentSpeedKmh : 0.0f;

            // 2. Step optional synthetic 22-car CPU physics/AI headroom workload
            if (cpuSimulationLoad != null)
            {
                cpuSimulationLoad.StepSyntheticWorkload(simDt, heroDist);
            }

            // 3. Update locked camera pose (zero benchmark damping)
            if (cameraRig != null)
            {
                cameraRig.UpdateCameraPose(heroDist, simDt, false);
            }

            // 4. Update racing-specific 6-sector optimizer & dynamic mirror RTs
            if (sectorOptimizer != null && cameraRig != null)
            {
                sectorOptimizer.UpdateOptimization(heroDist, cameraRig.transform.position, false);
            }

            if (mirrorController != null)
            {
                mirrorController.TickMirrors(unscaledDt);
            }

            // 5. Phase progression & telemetry capture
            FrameTimingManager.CaptureFrameTimings();
            double instFps = unscaledDt > 1e-6f ? (1.0 / unscaledDt) : 0.0;
            _smoothedFps = _smoothedFps * 0.92 + instFps * 0.08;

            if (!_cli.AutomatedRun)
            {
                return;
            }

            if (!_warmupCompleted)
            {
                QueryPerformanceCounter(out long now);
                _phaseElapsedS = (float)((now - _readyQpc) / (double)_qpcHz);
            }

            if (!_warmupCompleted)
            {
                _warmupFrameCount++;
                if (_phaseElapsedS >= _cli.WarmupSeconds)
                {
                    _warmupCompleted = true;
                    _phaseElapsedS = 0.0f;
                    _capturedFrameIndex = 0;
                    _capturedSamples.Clear();
                    Debug.Log($"[BenchmarkRunner] Warmup complete ({_warmupFrameCount} frames). Starting {_cli.DurationSeconds:F1}s telemetry capture.");
                }

                return;
            }

            RecordTelemetryFrame(_capturedFrameIndex, _simTimeS, heroDist, heroSpeed, unscaledDt * 1000.0);
            _capturedFrameIndex++;

            if (_cli.AutomatedRun && _phaseElapsedS >= _cli.DurationSeconds)
            {
                FinishBenchmarkAndExit();
            }
        }

        private void RecordTelemetryFrame(
            int frameIdx,
            float simTimeS,
            float trackDistM,
            float speedKmh,
            double wallFrameMs)
        {
            double cpuMs = _mainThreadRecorder.Valid ? _mainThreadRecorder.LastValue * 1e-6 : wallFrameMs;
            double renderThreadMs = _renderThreadRecorder.Valid ? _renderThreadRecorder.LastValue * 1e-6 : 0.0;
            double gpuMs = 0.0;

            uint timingCount = FrameTimingManager.GetLatestTimings(1, _frameTimings);
            if (timingCount > 0)
            {
                if (_frameTimings[0].gpuFrameTime > 0.0)
                {
                    gpuMs = _frameTimings[0].gpuFrameTime;
                }

                if (_frameTimings[0].cpuFrameTime > 0.0 && !_mainThreadRecorder.Valid)
                {
                    cpuMs = _frameTimings[0].cpuFrameTime;
                }
            }

            long drawCalls = _drawCallsRecorder.Valid ? _drawCallsRecorder.LastValue : 0L;
            long setPassCalls = _setPassCallsRecorder.Valid ? _setPassCallsRecorder.LastValue : 0L;
            long triangles = _trianglesRecorder.Valid ? _trianglesRecorder.LastValue : 0L;

            double ramMb;
            if (_systemMemRecorder.Valid && _systemMemRecorder.LastValue > 0)
            {
                ramMb = _systemMemRecorder.LastValue / (1024.0 * 1024.0);
            }
            else
            {
                ramMb = Profiler.GetTotalAllocatedMemoryLong() / (1024.0 * 1024.0);
            }

            double vramMb;
            if (_gfxMemRecorder.Valid && _gfxMemRecorder.LastValue > 0)
            {
                vramMb = _gfxMemRecorder.LastValue / (1024.0 * 1024.0);
            }
            else
            {
                vramMb = Profiler.GetAllocatedMemoryForGraphicsDriver() / (1024.0 * 1024.0);
            }

            _capturedSamples.Add(new FrameSample
            {
                FrameIdx = frameIdx,
                SimTimeS = simTimeS,
                TrackDistM = trackDistM,
                SpeedKmh = speedKmh,
                FrameTimeMs = wallFrameMs,
                CpuTimeMs = cpuMs,
                GpuTimeMs = gpuMs,
                RenderThreadMs = renderThreadMs,
                DrawCalls = drawCalls,
                SetPassCalls = setPassCalls,
                Triangles = triangles,
                RamMb = ramMb,
                VramMb = vramMb
            });
        }

        private void FinishBenchmarkAndExit()
        {
            _hasFinished = true;
            _isBenchmarkActive = false;

            try
            {
                string outDir = EnsureOutputDirectory();
                WriteTelemetryCsv(Path.Combine(outDir, "engine_frames.csv"));
                WriteRunSummaryJson(Path.Combine(outDir, "run_summary.json"));
                Debug.Log($"[BenchmarkRunner] Saved {_capturedSamples.Count} frames to {outDir}.");
            }
            catch (Exception ex)
            {
                Debug.LogException(ex);
                ExitCleanly(1);
                return;
            }
            ExitCleanly();
        }

        private void WriteTelemetryCsv(string csvPath)
        {
            try
            {
                using (var writer = new StreamWriter(csvPath, false, new UTF8Encoding(false), 65536))
                {
                    // Exact 12-column contract from Configs/benchmark_matrix.json
                    writer.WriteLine("frame_idx,sim_time_s,track_dist_m,speed_kmh,frame_time_ms,cpu_time_ms,gpu_time_ms,render_thread_ms,draw_calls,triangles,ram_mb,vram_mb");

                    var ci = CultureInfo.InvariantCulture;
                    for (int i = 0; i < _capturedSamples.Count; i++)
                    {
                        FrameSample s = _capturedSamples[i];
                        writer.WriteLine(string.Format(
                            ci,
                            "{0},{1:F4},{2:F3},{3:F2},{4:F4},{5:F4},{6:F4},{7:F4},{8},{9},{10:F2},{11:F2}",
                            s.FrameIdx,
                            s.SimTimeS,
                            s.TrackDistM,
                            s.SpeedKmh,
                            s.FrameTimeMs,
                            s.CpuTimeMs,
                            s.GpuTimeMs,
                            s.RenderThreadMs,
                            s.DrawCalls,
                            s.Triangles,
                            s.RamMb,
                            s.VramMb));
                    }
                }
            }
            catch (Exception ex)
            {
                Debug.LogError($"[BenchmarkRunner] Failed writing engine_frames.csv: {ex.Message}");
                throw;
            }
        }

        private void WriteRunSummaryJson(string jsonPath)
        {
            int n = _capturedSamples.Count;
            var frameTimes = new List<double>(n);
            double sumFrame = 0.0;
            double sumCpu = 0.0;
            double sumGpu = 0.0;
            double sumRender = 0.0;
            double sumDraw = 0.0;
            double sumSetPass = 0.0;
            double sumTris = 0.0;
            double sumRam = 0.0;
            double peakRam = 0.0;
            double sumVram = 0.0;
            double peakVram = 0.0;

            for (int i = 0; i < n; i++)
            {
                FrameSample s = _capturedSamples[i];
                frameTimes.Add(s.FrameTimeMs);
                sumFrame += s.FrameTimeMs;
                sumCpu += s.CpuTimeMs;
                sumGpu += s.GpuTimeMs;
                sumRender += s.RenderThreadMs;
                sumDraw += s.DrawCalls;
                sumSetPass += s.SetPassCalls;
                sumTris += s.Triangles;
                sumRam += s.RamMb;
                if (s.RamMb > peakRam) peakRam = s.RamMb;
                sumVram += s.VramMb;
                if (s.VramMb > peakVram) peakVram = s.VramMb;
            }

            frameTimes.Sort();
            double avgFrameMs = n > 0 ? sumFrame / n : 0.0;
            double medianFrameMs = Percentile(frameTimes, 0.50);
            double p95FrameMs = Percentile(frameTimes, 0.95);
            double p99FrameMs = Percentile(frameTimes, 0.99);
            double p999FrameMs = Percentile(frameTimes, 0.999);

            double avgFps = avgFrameMs > 1e-6 ? 1000.0 / avgFrameMs : 0.0;
            double low1PctFps = p99FrameMs > 1e-6 ? 1000.0 / p99FrameMs : 0.0;
            double low01PctFps = p999FrameMs > 1e-6 ? 1000.0 / p999FrameMs : 0.0;

            double stutterThresh = _matrixConfig != null ? _matrixConfig.stutterThresholdMs : 33.33;
            double spikeFactor = _matrixConfig != null ? _matrixConfig.stutterSpikeFactor : 2.0;
            int stutterCount = 0;
            for (int i = 0; i < n; i++)
            {
                double ft = _capturedSamples[i].FrameTimeMs;
                if (ft > stutterThresh || (medianFrameMs > 0.0 && ft > medianFrameMs * spikeFactor))
                {
                    stutterCount++;
                }
            }

            var summary = new Dictionary<string, object>
            {
                ["schema_version"] = "1.0.0",
                ["engine"] = "Unity-HDRP",
                ["ready_qpc"] = _readyQpc, ["start_qpc"] = _startQpc, ["end_qpc"] = _endQpc,
                ["render_pid"] = System.Diagnostics.Process.GetCurrentProcess().Id,
                ["presentation"] = Screen.fullScreenMode.ToString(),
                ["unity_version"] = Application.unityVersion,
                ["is_development_build"] = Debug.isDebugBuild,
                ["render_pipeline"] = GraphicsSettings.currentRenderPipeline != null
                    ? GraphicsSettings.currentRenderPipeline.name
                    : "None",
                ["timestamp_utc"] = DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture),
                ["hardware"] = new Dictionary<string, object>
                {
                    ["gpu_name"] = SystemInfo.graphicsDeviceName,
                    ["gpu_vram_mb"] = SystemInfo.graphicsMemorySize,
                    ["graphics_api"] = SystemInfo.graphicsDeviceType.ToString(),
                    ["supports_ray_tracing"] = SystemInfo.supportsRayTracing,
                    ["ray_tracing_active"] = qualityAblationController != null && qualityAblationController.IsRayTracingActuallyActive,
                    ["cpu_name"] = SystemInfo.processorType,
                    ["cpu_logical_cores"] = SystemInfo.processorCount,
                    ["system_ram_mb"] = SystemInfo.systemMemorySize,
                    ["os"] = SystemInfo.operatingSystem
                },
                ["config"] = new Dictionary<string, object>
                {
                    ["scenario"] = _cli.Scenario,
                    ["weather"] = _cli.Weather,
                    ["cars"] = _cli.Cars,
                    ["camera"] = _cli.Camera,
                    ["quality"] = _cli.Quality,
                    ["ablation"] = _cli.Ablation,
                    ["width"] = _cli.Width,
                    ["height"] = _cli.Height,
                    ["actual_width"] = Screen.width,
                    ["actual_height"] = Screen.height,
                    ["requested_width"] = _cli.Width,
                    ["requested_height"] = _cli.Height,
                    ["warmup_s"] = _cli.WarmupSeconds,
                    ["duration_s"] = _cli.DurationSeconds,
                    ["seed"] = _cli.Seed,
                    ["cpu_sim_load"] = _cli.CpuSimLoad ? 1 : 0,
                    ["vsync"] = QualitySettings.vSyncCount,
                    ["fps_cap"] = Application.targetFrameRate
                },
                ["timing"] = new Dictionary<string, object>
                {
                    ["scene_load_time_ms"] = Math.Round(_sceneLoadTimeMs, 2),
                    ["first_frame_time_ms"] = Math.Round(_firstFrameTimeMs, 2),
                    ["warmup_frames"] = _warmupFrameCount,
                    ["captured_frames"] = n,
                    ["capture_elapsed_s"] = Math.Round(_phaseElapsedS, 3)
                },
                ["metrics"] = new Dictionary<string, object>
                {
                    ["avg_fps"] = Math.Round(avgFps, 2),
                    ["low_1pct_fps"] = Math.Round(low1PctFps, 2),
                    ["low_0_1pct_fps"] = Math.Round(low01PctFps, 2),
                    ["avg_frame_time_ms"] = Math.Round(avgFrameMs, 3),
                    ["median_frame_time_ms"] = Math.Round(medianFrameMs, 3),
                    ["p95_frame_time_ms"] = Math.Round(p95FrameMs, 3),
                    ["p99_frame_time_ms"] = Math.Round(p99FrameMs, 3),
                    ["stutter_count"] = stutterCount,
                    ["avg_cpu_time_ms"] = n > 0 ? Math.Round(sumCpu / n, 3) : 0.0,
                    ["avg_gpu_time_ms"] = n > 0 ? Math.Round(sumGpu / n, 3) : 0.0,
                    ["avg_render_thread_ms"] = n > 0 ? Math.Round(sumRender / n, 3) : 0.0,
                    ["avg_draw_calls"] = n > 0 ? Math.Round(sumDraw / n, 1) : 0.0,
                    ["avg_setpass_calls"] = n > 0 ? Math.Round(sumSetPass / n, 1) : 0.0,
                    ["avg_triangles"] = n > 0 ? Math.Round(sumTris / n, 1) : 0.0,
                    ["avg_ram_mb"] = n > 0 ? Math.Round(sumRam / n, 2) : 0.0,
                    ["peak_ram_mb"] = Math.Round(peakRam, 2),
                    ["avg_vram_mb"] = n > 0 ? Math.Round(sumVram / n, 2) : 0.0,
                    ["peak_vram_mb"] = Math.Round(peakVram, 2)
                }
            };

            try
            {
                File.WriteAllText(jsonPath, MiniJson.Serialize(summary, true), new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                Debug.LogError($"[BenchmarkRunner] Failed writing run_summary.json: {ex.Message}");
                throw;
            }
        }

        // =====================================================================
        // Deterministic 10-Shot PNG Capture (--capture-shots 1)
        // =====================================================================

        private IEnumerator RunDeterministicScreenshotPlan()
        {
            string outDir = EnsureOutputDirectory();
            string leaf = Path.GetFileName(outDir.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
            string shotsDir = (!string.IsNullOrEmpty(outDir) &&
                (outDir.IndexOf("screenshot", StringComparison.OrdinalIgnoreCase) >= 0 ||
                 (!string.IsNullOrEmpty(leaf) && leaf.IndexOf("shots", StringComparison.OrdinalIgnoreCase) >= 0)))
                ? outDir
                : Path.Combine(outDir, "Screenshots");
            Directory.CreateDirectory(shotsDir);

            var plan = (_matrixConfig != null && _matrixConfig.screenshotPlan.Count > 0)
                ? _matrixConfig.screenshotPlan
                : BenchmarkConfigLoader.BuildDefaultBenchmarkMatrix().screenshotPlan;

            var shotRecords = new List<object>();

            for (int i = 0; i < plan.Count; i++)
            {
                ScreenshotShotSpec shot = plan[i];
                bool isShowcase = shot.camera.Equals("showcase", StringComparison.OrdinalIgnoreCase);

                if (environmentController != null)
                {
                    environmentController.ApplyWeatherPreset(shot.weather);
                }

                if (raceGridManager != null)
                {
                    raceGridManager.PlaceGridForShot(shot.trackDistM, shot.cars, _cli.Seed, isShowcase);
                    bool rainLightOn = shot.weather.Equals("overcast_wet", StringComparison.OrdinalIgnoreCase) ||
                                       shot.weather.Equals("night_race", StringComparison.OrdinalIgnoreCase);
                    raceGridManager.SetAllCarsRainLight(rainLightOn);
                }

                if (qualityAblationController != null)
                {
                    qualityAblationController.ApplyTierAndAblation(_cli.Quality, _cli.Ablation);
                }

                FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;
                if (cameraRig != null && hero != null)
                {
                    cameraRig.SetHeroCar(hero.transform);
                    cameraRig.SetCameraPreset(shot.camera);
                    cameraRig.ResetOrbit();
                    cameraRig.UpdateCameraPose(shot.trackDistM, 0.0f, true);
                }

                if (mirrorController != null && hero != null)
                {
                    mirrorController.BindToHeroCar(hero);
                    mirrorController.SetMirrorsActiveForCamera(shot.camera);
                }

                if (sectorOptimizer != null && cameraRig != null)
                {
                    sectorOptimizer.UpdateOptimization(shot.trackDistM, cameraRig.transform.position, true);
                }

                // Settle HDRP temporal history (TAA, SSR, SSGI, Volumetric Clouds, Planar Reflection, Probes)
                const int settleFrames = 18;
                for (int f = 0; f < settleFrames; f++)
                {
                    if (cameraRig != null)
                    {
                        cameraRig.UpdateCameraPose(shot.trackDistM, 0.0f, true);
                    }

                    if (mirrorController != null)
                    {
                        mirrorController.TickMirrors(0.05f);
                    }

                    yield return new WaitForEndOfFrame();
                }

                string filePath = Path.Combine(shotsDir, $"{shot.id}.png");
                CaptureBackbufferPng(filePath);

                shotRecords.Add(new Dictionary<string, object>
                {
                    ["id"] = shot.id,
                    ["file"] = filePath,
                    ["weather"] = shot.weather,
                    ["camera"] = shot.camera,
                    ["cars"] = shot.cars,
                    ["track_dist_m"] = shot.trackDistM,
                    ["quality"] = _cli.Quality,
                    ["ablation"] = _cli.Ablation,
                    ["width"] = Screen.width,
                    ["height"] = Screen.height
                });

                Debug.Log($"[BenchmarkRunner] Captured deterministic HDRP shot {i + 1}/{plan.Count}: {filePath}");
            }

            var manifest = new Dictionary<string, object>
            {
                ["engine"] = "Unity-HDRP",
                ["render_pid"] = System.Diagnostics.Process.GetCurrentProcess().Id,
                ["presentation"] = Screen.fullScreenMode.ToString(),
                ["unity_version"] = Application.unityVersion,
                ["is_development_build"] = Debug.isDebugBuild,
                ["quality"] = _cli.Quality,
                ["ablation"] = _cli.Ablation,
                ["timestamp_utc"] = DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture),
                ["shots"] = shotRecords
            };
            File.WriteAllText(Path.Combine(outDir, "shots_manifest.json"), MiniJson.Serialize(manifest, true), new UTF8Encoding(false));

            Debug.Log($"[BenchmarkRunner] Completed all {plan.Count} deterministic HDRP screenshots.");
            ExitCleanly();
        }

        private static void CaptureBackbufferPng(string filePath)
        {
            int w = Mathf.Max(Screen.width, 1);
            int h = Mathf.Max(Screen.height, 1);
            var tex = new Texture2D(w, h, TextureFormat.RGB24, false);
            try
            {
                tex.ReadPixels(new Rect(0, 0, w, h), 0, 0, false);
                tex.Apply(false, false);
                byte[] pngBytes = tex.EncodeToPNG();
                File.WriteAllBytes(filePath, pngBytes);
            }
            finally
            {
                Destroy(tex);
            }
        }

        // =====================================================================
        // Initialization & CLI Parsing
        // =====================================================================

        private void ResolveSubsystems()
        {
            if (trackSpline == null) trackSpline = FindFirstObjectByType<TrackSpline>();
            if (raceGridManager == null) raceGridManager = FindFirstObjectByType<RaceGridManager>();
            if (cameraRig == null) cameraRig = FindFirstObjectByType<CameraRigController>();
            if (environmentController == null) environmentController = FindFirstObjectByType<HdrpEnvironmentController>();
            if (qualityAblationController == null) qualityAblationController = FindFirstObjectByType<HdrpQualityAndAblationController>();
            if (sectorOptimizer == null) sectorOptimizer = FindFirstObjectByType<TrackSectorOptimizer>();
            if (mirrorController == null) mirrorController = FindFirstObjectByType<AdaptiveMirrorController>();
            if (cpuSimulationLoad == null) cpuSimulationLoad = FindFirstObjectByType<CpuSimulationLoad>();
        }

        private void LoadAllConfigs()
        {
            _matrixConfig = BenchmarkConfigLoader.LoadBenchmarkMatrix();
            _circuitData = BenchmarkConfigLoader.LoadCircuitData();
            _cameraConfig = BenchmarkConfigLoader.LoadCameraConfigs();
            _weatherPresets = BenchmarkConfigLoader.LoadWeatherPresets();
            _qualityTiers = BenchmarkConfigLoader.LoadQualityTiers();
        }

        private void InitializeSubsystems()
        {
            if (trackSpline != null) trackSpline.Initialize(_circuitData);
            if (environmentController != null) environmentController.Initialize(_weatherPresets);
            if (qualityAblationController != null) qualityAblationController.Initialize(_qualityTiers);
            if (sectorOptimizer != null)
            {
                sectorOptimizer.trackSpline = trackSpline;
                sectorOptimizer.raceGridManager = raceGridManager;
                sectorOptimizer.AutoDiscoverSectors();
            }

            if (cpuSimulationLoad != null)
            {
                cpuSimulationLoad.Configure(_cli.CpuSimLoad, _cli.Seed);
            }
        }

        private void ApplyScenarioRuntimeConfig()
        {
            float startDistM = 0.0f;
            int scenarioCars = _cli.Cars;
            bool isShowcase = _cli.Scenario.Equals("showcase", StringComparison.OrdinalIgnoreCase);

            if (_matrixConfig != null && _matrixConfig.scenarios.TryGetValue(_cli.Scenario, out ScenarioConfig sc))
            {
                startDistM = sc.startDistM;
                if (!_cli.CarsExplicitlySet)
                {
                    scenarioCars = sc.cars;
                    _cli.Cars = sc.cars;
                }
            }

            if (environmentController != null)
            {
                environmentController.ApplyWeatherPreset(_cli.Weather);
            }

            if (raceGridManager != null)
            {
                raceGridManager.InitializeGrid(scenarioCars, startDistM, _cli.Seed, isShowcase);
                bool rainLightOn = _cli.Weather.Equals("overcast_wet", StringComparison.OrdinalIgnoreCase) ||
                                   _cli.Weather.Equals("night_race", StringComparison.OrdinalIgnoreCase);
                raceGridManager.SetAllCarsRainLight(rainLightOn);
            }

            FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;
            if (cameraRig != null)
            {
                cameraRig.Initialize(_cameraConfig, trackSpline, hero != null ? hero.transform : null);
                cameraRig.SetCameraPreset(_cli.Camera);
                cameraRig.UpdateCameraPose(startDistM, 0.0f, isShowcase);
            }

            if (mirrorController != null && hero != null)
            {
                mirrorController.BindToHeroCar(hero);
                mirrorController.SetMirrorsActiveForCamera(_cli.Camera);
            }

            if (qualityAblationController != null)
            {
                qualityAblationController.ApplyTierAndAblation(_cli.Quality, _cli.Ablation);
            }

            if (sectorOptimizer != null && cameraRig != null)
            {
                sectorOptimizer.UpdateOptimization(startDistM, cameraRig.transform.position, true);
            }
        }

        private void ParseCommandLine()
        {
            _cli = new CliOptions
            {
                Scenario = defaultScenario,
                Weather = defaultWeather,
                Cars = defaultCars,
                CarsExplicitlySet = false,
                Camera = defaultCamera,
                Quality = defaultQuality,
                Ablation = defaultAblation,
                Width = defaultWidth,
                Height = defaultHeight,
                WarmupSeconds = defaultWarmupSeconds,
                DurationSeconds = defaultDurationSeconds,
                Seed = defaultSeed,
                CpuSimLoad = defaultCpuSimLoad,
                CaptureShots = defaultCaptureShots,
                OutputDir = string.Empty,
                AutomatedRun = false
            };

            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length; i++)
            {
                string key = args[i];
                if (!key.StartsWith("--", StringComparison.Ordinal))
                {
                    continue;
                }

                string val = (i + 1 < args.Length && !args[i + 1].StartsWith("--", StringComparison.Ordinal))
                    ? args[++i]
                    : string.Empty;

                switch (key.ToLowerInvariant())
                {
                    case "--scenario":
                        if (!string.IsNullOrEmpty(val)) _cli.Scenario = val;
                        _cli.AutomatedRun = true;
                        break;
                    case "--weather":
                        if (!string.IsNullOrEmpty(val)) _cli.Weather = val;
                        _cli.AutomatedRun = true;
                        break;
                    case "--cars":
                        if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out int c))
                        {
                            _cli.Cars = Mathf.Clamp(c, 1, 22);
                            _cli.CarsExplicitlySet = true;
                        }
                        _cli.AutomatedRun = true;
                        break;
                    case "--camera":
                        if (!string.IsNullOrEmpty(val)) _cli.Camera = val;
                        _cli.AutomatedRun = true;
                        break;
                    case "--quality":
                        if (!string.IsNullOrEmpty(val)) _cli.Quality = val;
                        _cli.AutomatedRun = true;
                        break;
                    case "--ablation":
                        if (!string.IsNullOrEmpty(val)) _cli.Ablation = val;
                        _cli.AutomatedRun = true;
                        break;
                    case "--width":
                        if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out int w)) _cli.Width = w;
                        break;
                    case "--height":
                        if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out int h)) _cli.Height = h;
                        break;
                    case "--warmup":
                        if (float.TryParse(val, NumberStyles.Float, CultureInfo.InvariantCulture, out float wu)) _cli.WarmupSeconds = Mathf.Max(0f, wu);
                        _cli.AutomatedRun = true;
                        break;
                    case "--duration":
                        if (float.TryParse(val, NumberStyles.Float, CultureInfo.InvariantCulture, out float dur)) _cli.DurationSeconds = Mathf.Max(1f, dur);
                        _cli.AutomatedRun = true;
                        break;
                    case "--seed":
                        if (int.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out int sd)) _cli.Seed = sd;
                        break;
                    case "--cpu-sim-load":
                        _cli.CpuSimLoad = ParseBoolFlag(val, true);
                        break;
                    case "--capture-shots":
                        _cli.CaptureShots = ParseBoolFlag(val, true);
                        _cli.AutomatedRun = true;
                        break;
                    case "--output-dir":
                        _cli.OutputDir = val;
                        _cli.AutomatedRun = true;
                        break;
                }
            }
        }

        private static bool ParseBoolFlag(string val, bool defaultIfEmpty)
        {
            if (string.IsNullOrEmpty(val)) return defaultIfEmpty;
            if (val == "1" || val.Equals("true", StringComparison.OrdinalIgnoreCase) || val.Equals("yes", StringComparison.OrdinalIgnoreCase)) return true;
            if (val == "0" || val.Equals("false", StringComparison.OrdinalIgnoreCase) || val.Equals("no", StringComparison.OrdinalIgnoreCase)) return false;
            return defaultIfEmpty;
        }

        private string EnsureOutputDirectory()
        {
            string dir = _cli.OutputDir;
            if (string.IsNullOrWhiteSpace(dir))
            {
                dir = Path.Combine(
                    Application.persistentDataPath,
                    "HDRP_Benchmark_" + DateTime.UtcNow.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture));
            }

            Directory.CreateDirectory(dir);
            return dir;
        }

        private void StartProfilerRecorders()
        {
            _mainThreadRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Internal, "Main Thread", 15);
            _renderThreadRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Internal, "Render Thread", 15);
            _drawCallsRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Draw Calls Count");
            _setPassCallsRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "SetPass Calls Count");
            _trianglesRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Triangles Count");
            _systemMemRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Memory, "System Used Memory");
            _gfxMemRecorder = ProfilerRecorder.StartNew(ProfilerCategory.Memory, "Gfx Used Memory");
        }

        private void DisposeProfilerRecorders()
        {
            if (_mainThreadRecorder.Valid) _mainThreadRecorder.Dispose();
            if (_renderThreadRecorder.Valid) _renderThreadRecorder.Dispose();
            if (_drawCallsRecorder.Valid) _drawCallsRecorder.Dispose();
            if (_setPassCallsRecorder.Valid) _setPassCallsRecorder.Dispose();
            if (_trianglesRecorder.Valid) _trianglesRecorder.Dispose();
            if (_systemMemRecorder.Valid) _systemMemRecorder.Dispose();
            if (_gfxMemRecorder.Valid) _gfxMemRecorder.Dispose();
        }

        private static double Percentile(List<double> sorted, double p)
        {
            if (sorted == null || sorted.Count == 0)
            {
                return 0.0;
            }

            double idx = p * (sorted.Count - 1);
            int lo = Mathf.Clamp((int)Math.Floor(idx), 0, sorted.Count - 1);
            int hi = Mathf.Clamp((int)Math.Ceiling(idx), 0, sorted.Count - 1);
            double frac = idx - lo;
            return sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
        }

        private static void ExitCleanly(int status = 0)
        {
#if UNITY_EDITOR
            UnityEditor.EditorApplication.isPlaying = false;
#else
            Application.Quit(status);
#endif
        }

        private void OnGUI()
        {
            if (_cli.AutomatedRun || _cli.CaptureShots || !_showInteractiveHud)
            {
                return;
            }

            FormulaCarController hero = raceGridManager != null ? raceGridManager.HeroCar : null;
            float speed = hero != null ? hero.CurrentSpeedKmh : 0.0f;
            float dist = hero != null ? hero.TrackDistanceM : 0.0f;
            string cam = cameraRig != null ? cameraRig.ActiveCameraId : _cli.Camera;
            string weather = environmentController != null && environmentController.ActivePreset != null ? environmentController.ActivePreset.id : _cli.Weather;
            string qual = qualityAblationController != null && qualityAblationController.ActiveTier != null ? qualityAblationController.ActiveTier.id : _cli.Quality;

            GUI.Box(new Rect(14, 14, 480, 148), "Formula-Racing-Benchmark | Unity 6 HDRP");
            GUI.Label(new Rect(24, 38, 460, 22), $"FPS: {_smoothedFps:F1}   Speed: {speed:F0} km/h   Dist: {dist:F0}m");
            GUI.Label(new Rect(24, 60, 460, 22), $"Cars: {(raceGridManager != null ? raceGridManager.ActiveCarCount : 0)}   Cam: {cam}   Weather: {weather}");
            GUI.Label(new Rect(24, 82, 460, 22), $"Quality: {qual}   Ablation: {_cli.Ablation}");
            GUI.Label(new Rect(24, 106, 460, 22), "Keys: [1-5/C] Cam | [F1-F4] Weather | [F5-F8] Quality | [N] Cars | [H] HUD | [Esc] Quit");
            if (!string.IsNullOrEmpty(_interactiveStatus))
            {
                GUI.Label(new Rect(24, 128, 460, 22), _interactiveStatus);
            }
        }

        private void HandleInteractiveHotkeys()
        {
            if (Input.GetKeyDown(KeyCode.Escape))
            {
                ExitCleanly(0);
                return;
            }

            if (Input.GetKeyDown(KeyCode.H))
            {
                _showInteractiveHud = !_showInteractiveHud;
            }

            if (cameraRig != null)
            {
                if (Input.GetKeyDown(KeyCode.Alpha1)) cameraRig.SetCameraPreset("tcam");
                else if (Input.GetKeyDown(KeyCode.Alpha2)) cameraRig.SetCameraPreset("cockpit");
                else if (Input.GetKeyDown(KeyCode.Alpha3)) cameraRig.SetCameraPreset("chase");
                else if (Input.GetKeyDown(KeyCode.Alpha4)) cameraRig.SetCameraPreset("trackside");
                else if (Input.GetKeyDown(KeyCode.Alpha5)) cameraRig.SetCameraPreset("showcase");
                else if (Input.GetKeyDown(KeyCode.C))
                {
                    int idx = Array.IndexOf(InteractiveCameraOrder, cameraRig.ActiveCameraId);
                    cameraRig.SetCameraPreset(InteractiveCameraOrder[(idx + 1) % InteractiveCameraOrder.Length]);
                }
            }

            if (Input.GetKeyDown(KeyCode.N) && raceGridManager != null)
            {
                int current = raceGridManager.ActiveCarCount;
                int next = current < 5 ? 5 : (current < 10 ? 10 : (current < 22 ? 22 : 1));
                float dist = raceGridManager.HeroCar != null ? raceGridManager.HeroCar.TrackDistanceM : 0.0f;
                raceGridManager.InitializeGrid(next, dist, _cli.Seed, false);
                if (cameraRig != null && raceGridManager.HeroCar != null)
                {
                    cameraRig.SetHeroCar(raceGridManager.HeroCar.transform);
                }
                _interactiveStatus = $"Grid switched to {next} car(s)";
            }

            if (environmentController != null)
            {
                if (Input.GetKeyDown(KeyCode.F1)) environmentController.ApplyWeatherPreset("sunny_noon");
                else if (Input.GetKeyDown(KeyCode.F2)) environmentController.ApplyWeatherPreset("sunset_dusk");
                else if (Input.GetKeyDown(KeyCode.F3)) environmentController.ApplyWeatherPreset("overcast_wet");
                else if (Input.GetKeyDown(KeyCode.F4)) environmentController.ApplyWeatherPreset("night_race");
            }

            if (qualityAblationController != null)
            {
                if (Input.GetKeyDown(KeyCode.F5)) qualityAblationController.ApplyTierAndAblation("performance", "none");
                else if (Input.GetKeyDown(KeyCode.F6)) qualityAblationController.ApplyTierAndAblation("balanced", "none");
                else if (Input.GetKeyDown(KeyCode.F7)) qualityAblationController.ApplyTierAndAblation("quality", "none");
                else if (Input.GetKeyDown(KeyCode.F8)) qualityAblationController.ApplyTierAndAblation("ultra", "none");
            }
        }

        private void OnDestroy()
        {
            DisposeProfilerRecorders();
        }
    }
}
