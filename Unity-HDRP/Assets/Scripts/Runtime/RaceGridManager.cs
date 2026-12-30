using System;
using System.Collections.Generic;
using UnityEngine;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Deterministic 1 / 5 / 10 / 22-car grid spawner and race pack simulator.
    /// Guarantees identical car counts, team liveries, spacing, and lap progress across runs.
    /// </summary>
    public sealed class RaceGridManager : MonoBehaviour
    {
        [Header("References")]
        public TrackSpline trackSpline;
        public FormulaCarController carPrefab;
        public Transform carsContainer;

        private readonly List<FormulaCarController> _spawnedCars = new List<FormulaCarController>();
        private readonly List<CarAgentState> _carStates = new List<CarAgentState>();
        private List<TeamLiveryData> _teams;

        private bool _isStaticScenario;
        private bool _rainLightEnabled;
        private bool _clearCoatEnabled = true;

        private struct CarAgentState
        {
            public float DistM;
            public float LateralBiasM;
            public float SpeedFactor;
            public float LateralWavePhase;
            public float LateralWaveAmp;
        }

        public IReadOnlyList<FormulaCarController> Cars => _spawnedCars;
        public FormulaCarController HeroCar => _spawnedCars.Count > 0 ? _spawnedCars[0] : null;
        public int ActiveCarCount => _spawnedCars.Count;

        public void InitializeGrid(
            int carCount,
            float startDistM,
            int seed,
            bool isStaticShowcase)
        {
            if (trackSpline == null)
            {
                trackSpline = FindFirstObjectByType<TrackSpline>();
            }

            trackSpline.EnsureInitialized();
            _teams ??= BenchmarkConfigLoader.LoadTeamsLiveries();
            _isStaticScenario = isStaticShowcase;

            int clampedCount = Mathf.Clamp(carCount, 1, 22);
            ClearExistingCars();

            if (carsContainer == null)
            {
                var go = new GameObject("FormulaCars");
                go.transform.SetParent(transform, false);
                carsContainer = go.transform;
            }

            var rng = new System.Random(seed);
            var gridSlots = trackSpline.CircuitData.gridSlots;

            for (int i = 0; i < clampedCount; i++)
            {
                FormulaCarController car = SpawnCarInstance(i);
                _spawnedCars.Add(car);

                // Assign team & livery deterministically
                int teamIdx = (i / 2) % _teams.Count;
                TeamLiveryData team = _teams[teamIdx];
                int numIdx = i % team.numbers.Length;
                int carNum = team.numbers[numIdx];

                if (gridSlots != null && i < gridSlots.Count)
                {
                    int slotTeamIdx = Mathf.Clamp(gridSlots[i].teamId - 1, 0, _teams.Count - 1);
                    team = _teams[slotTeamIdx];
                    carNum = gridSlots[i].carNumber;
                }

                car.carIndex = i;
                car.ApplyLivery(team, carNum);
                car.SetClearCoatEnabled(_clearCoatEnabled);
                car.SetRainLightMode(_rainLightEnabled);

                // Hero car (index 0) starts at exact scenario startDistM;
                // pack cars form realistic staggered F1 grid/slipstream formation ahead and around hero.
                float distOffset;
                float latOffset;
                if (i == 0)
                {
                    distOffset = 0.0f;
                    latOffset = 0.0f;
                }
                else
                {
                    // Place leading pack cars ahead of hero so T-Cam/Cockpit sees rich multi-car traffic
                    int packRank = i;
                    float spacingM = (clampedCount >= 10) ? 9.5f : 12.5f;
                    // 70% ahead of hero for dense forward camera workload, 30% trailing for mirrors/chase
                    if (packRank <= Mathf.CeilToInt((clampedCount - 1) * 0.75f))
                    {
                        distOffset = packRank * spacingM + (float)(rng.NextDouble() * 1.4 - 0.7);
                    }
                    else
                    {
                        int behindIdx = packRank - Mathf.CeilToInt((clampedCount - 1) * 0.75f);
                        distOffset = -behindIdx * spacingM - (float)(rng.NextDouble() * 1.2);
                    }

                    latOffset = ((i % 2 == 0) ? -2.35f : 2.35f) + (float)(rng.NextDouble() * 0.6 - 0.3);
                }

                var state = new CarAgentState
                {
                    DistM = trackSpline.WrapDistance(startDistM + distOffset),
                    LateralBiasM = latOffset,
                    SpeedFactor = (i == 0) ? 1.0f : 0.992f + (float)(rng.NextDouble() * 0.016),
                    LateralWavePhase = (float)(rng.NextDouble() * Math.PI * 2.0),
                    LateralWaveAmp = (i == 0) ? 0.0f : 0.35f
                };
                _carStates.Add(state);

                TrackFrame frame = trackSpline.Evaluate(state.DistM);
                float totalLat = Mathf.Clamp(frame.RacelineOffsetM + state.LateralBiasM, -frame.WidthM * 0.38f, frame.WidthM * 0.38f);
                car.UpdateKinematics(frame, totalLat, isStaticShowcase ? 0.0f : frame.TargetSpeedKmh, 0.0f, isStaticShowcase);
            }
        }

        public void StepSimulation(float deltaTime)
        {
            if (trackSpline == null || _spawnedCars.Count == 0)
            {
                return;
            }

            float dt = Mathf.Clamp(deltaTime, 0.0f, 0.05f);

            for (int i = 0; i < _spawnedCars.Count; i++)
            {
                CarAgentState st = _carStates[i];
                TrackFrame frame = trackSpline.Evaluate(st.DistM);

                float speedKmh = _isStaticScenario ? 0.0f : frame.TargetSpeedKmh * st.SpeedFactor;
                if (!_isStaticScenario && dt > 0.0f)
                {
                    st.DistM = trackSpline.WrapDistance(st.DistM + (speedKmh / 3.6f) * dt);
                    frame = trackSpline.Evaluate(st.DistM);
                }

                float wave = Mathf.Sin(st.DistM * 0.018f + st.LateralWavePhase) * st.LateralWaveAmp;
                float lat = Mathf.Clamp(
                    frame.RacelineOffsetM + st.LateralBiasM + wave,
                    -frame.WidthM * 0.38f,
                    frame.WidthM * 0.38f);

                _carStates[i] = st;
                _spawnedCars[i].UpdateKinematics(frame, lat, speedKmh, dt, _isStaticScenario);
            }
        }

        /// <summary>
        /// Deterministic teleport used by --capture-shots 1 to reproduce exact 10-shot framing.
        /// </summary>
        public void PlaceGridForShot(float heroTrackDistM, int carCount, int seed, bool isStatic)
        {
            InitializeGrid(carCount, heroTrackDistM, seed, isStatic);
            if (!isStatic)
            {
                // Advance 1 micro-step so wheel spin & suspension settle identically
                StepSimulation(1.0f / 60.0f);
            }
        }

        public void SetAllCarsClearCoat(bool enabled)
        {
            _clearCoatEnabled = enabled;
            for (int i = 0; i < _spawnedCars.Count; i++)
            {
                if (_spawnedCars[i] != null)
                {
                    _spawnedCars[i].SetClearCoatEnabled(enabled);
                }
            }
        }

        public void SetAllCarsRainLight(bool active)
        {
            _rainLightEnabled = active;
            for (int i = 0; i < _spawnedCars.Count; i++)
            {
                if (_spawnedCars[i] != null)
                {
                    _spawnedCars[i].SetRainLightMode(active);
                }
            }
        }

        public List<Material> CollectSharedCarPaintMaterials()
        {
            var unique = new HashSet<Material>();
            for (int i = 0; i < _spawnedCars.Count; i++)
            {
                if (_spawnedCars[i] == null) continue;
                var renderers = _spawnedCars[i].GetComponentsInChildren<Renderer>(true);
                for (int r = 0; r < renderers.Length; r++)
                {
                    var mats = renderers[r].sharedMaterials;
                    for (int m = 0; m < mats.Length; m++)
                    {
                        if (mats[m] != null && mats[m].name.Contains("CarPaint"))
                        {
                            unique.Add(mats[m]);
                        }
                    }
                }
            }

            return new List<Material>(unique);
        }

        private FormulaCarController SpawnCarInstance(int index)
        {
            if (carPrefab != null)
            {
                FormulaCarController inst = Instantiate(carPrefab, carsContainer);
                inst.name = $"FormulaCar_{index:D2}";
                return inst;
            }

            // Procedural fallback car if prefab is missing during quick smoke runs
            return CreateProceduralFallbackCar(index);
        }

        private FormulaCarController CreateProceduralFallbackCar(int index)
        {
            var root = new GameObject($"FormulaCar_{index:D2}");
            root.transform.SetParent(carsContainer, false);
            var ctrl = root.AddComponent<FormulaCarController>();

            var visual = new GameObject("ChassisVisual");
            visual.transform.SetParent(root.transform, false);
            ctrl.chassisVisualRoot = visual.transform;

            var body = GameObject.CreatePrimitive(PrimitiveType.Cube);
            body.name = "BodyFallback";
            body.transform.SetParent(visual.transform, false);
            body.transform.localPosition = new Vector3(0.0f, 0.42f, 0.0f);
            body.transform.localScale = new Vector3(1.55f, 0.58f, 5.20f);
            Destroy(body.GetComponent<Collider>());

            Shader lit = Shader.Find("HDRP/Lit");
            if (lit != null)
            {
                var mat = new Material(lit) { name = "MAT_CarPaint_Gloss" };
                body.GetComponent<Renderer>().sharedMaterial = mat;
            }

            ctrl.wheelSteerFL = CreateFallbackWheel(root.transform, "FL", new Vector3(-0.78f, 0.36f, 1.70f), out ctrl.wheelSpinFL);
            ctrl.wheelSteerFR = CreateFallbackWheel(root.transform, "FR", new Vector3(0.78f, 0.36f, 1.70f), out ctrl.wheelSpinFR);
            CreateFallbackWheel(root.transform, "RL", new Vector3(-0.78f, 0.36f, -1.70f), out ctrl.wheelSpinRL);
            CreateFallbackWheel(root.transform, "RR", new Vector3(0.78f, 0.36f, -1.70f), out ctrl.wheelSpinRR);

            ctrl.CacheRenderers();
            return ctrl;
        }

        private static Transform CreateFallbackWheel(Transform parent, string label, Vector3 pos, out Transform spinPivot)
        {
            var steer = new GameObject($"WheelSteer_{label}");
            steer.transform.SetParent(parent, false);
            steer.transform.localPosition = pos;

            var spin = new GameObject($"WheelSpin_{label}");
            spin.transform.SetParent(steer.transform, false);
            spinPivot = spin.transform;

            var cyl = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            cyl.name = $"Tire_{label}";
            cyl.transform.SetParent(spin.transform, false);
            cyl.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
            cyl.transform.localScale = new Vector3(0.72f, 0.16f, 0.72f);
            Destroy(cyl.GetComponent<Collider>());
            return steer.transform;
        }

        private void ClearExistingCars()
        {
            for (int i = 0; i < _spawnedCars.Count; i++)
            {
                if (_spawnedCars[i] != null)
                {
                    Destroy(_spawnedCars[i].gameObject);
                }
            }

            _spawnedCars.Clear();
            _carStates.Clear();
        }
    }
}
