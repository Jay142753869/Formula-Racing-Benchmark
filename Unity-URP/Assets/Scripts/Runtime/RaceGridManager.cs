using System.Collections.Generic;
using UnityEngine;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Spawns and manages 1 / 5 / 10 / 22 Formula cars along the circuit spline using
    /// Configs/teams_liveries.json and SharedAssets/Tracks/circuit_data.json grid_slots.
    /// Positions the camera hero car at the rear of multi-car packs so all N-1 rival cars
    /// start ahead by a whole number of grid pitches. Actual visibility depends on the camera.
    /// </summary>
    public class RaceGridManager : MonoBehaviour
    {
        private PackReplay replay;
        private float startM;
        private double replaySeconds;
        private bool staticPose;

        [Header("References")]
        public TrackSpline trackSpline;
        public FormulaCarController carPrefab;
        public Material baseCarPaintGlossMaterial;
        public Material baseCarPaintMatteMaterial;
        public Transform carsParent;

        [Header("Batching & Instancing Policy")]
        [Tooltip("Uses MaterialPropertyBlock per car to preserve GPU Instancing; set false to use 11 shared per-team Materials for GPU Resident Drawer.")]
        public bool useMaterialPropertyBlock = true;

        private TeamsLiveriesConfigData m_TeamsConfig;
        private readonly List<FormulaCarController> m_ActiveCars = new List<FormulaCarController>(22);
        private readonly Dictionary<int, Material> m_SharedTeamMaterials = new Dictionary<int, Material>();
        private FormulaCarController m_HeroCar;
        private bool m_CurrentRainLightOn;
        private bool m_CurrentRainLightBlink;

        public IReadOnlyList<FormulaCarController> ActiveCars => m_ActiveCars;
        public FormulaCarController HeroCar => m_HeroCar;
        public int ActiveCarCount => m_ActiveCars.Count;

        private void Awake()
        {
            if (trackSpline == null)
            {
                trackSpline = FindFirstObjectByType<TrackSpline>();
            }
            m_TeamsConfig = TeamsLiveriesConfigData.LoadDefaultOrFile();
        }

        public void SpawnScenarioGrid(string scenarioId, int requestedCarCount, float startDistOverrideM = -1f, bool allowManualLead = false)
        {
            if (trackSpline == null)
            {
                trackSpline = FindFirstObjectByType<TrackSpline>();
            }
            trackSpline?.EnsureInitialized();

            if (m_TeamsConfig == null)
            {
                m_TeamsConfig = TeamsLiveriesConfigData.LoadDefaultOrFile();
            }

            ClearExistingCars();

            bool isShowcase = string.Equals(scenarioId, "showcase", System.StringComparison.OrdinalIgnoreCase);
            int carCount = isShowcase ? 1 : Mathf.Clamp(requestedCarCount, 1, 22);

            float heroStartDistM = startDistOverrideM >= 0f ? startDistOverrideM : ResolveScenarioStartDist(scenarioId);

            if (carsParent == null)
            {
                var container = new GameObject("RaceGrid_Cars");
                carsParent = container.transform;
            }

            CircuitData circuit = trackSpline != null ? trackSpline.Data : null;
            List<GridSlotData> gridSlots = circuit != null ? circuit.grid_slots : null;

            for (int i = 0; i < carCount; i++)
            {
                bool isHero = (i == 0);
                float distM = heroStartDistM + i * PackReplay.GridPitchM;

                int teamId = ((i / 2) % 11) + 1;
                int carNum = i + 1;
                float lateralOffsetM = PackReplay.Lateral(i, carCount, 0f, 13f);

                if (gridSlots != null && i < gridSlots.Count)
                {
                    GridSlotData slot = gridSlots[i];
                    teamId = slot.team_id > 0 ? slot.team_id : teamId;
                    carNum = slot.car_number > 0 ? slot.car_number : carNum;
                }

                TeamLiveryData team = m_TeamsConfig.GetByTeamId(teamId);
                FormulaCarController car = InstantiateCarInstance(i, team, carNum);
                car.allowManualOverride = isHero && allowManualLead;
                car.racelineFollowWeight = carCount == 1 ? 1.0f : 0.45f;

                // Keep all cars at unified 1.0x speed profile so 22-car pack stays dense & comparable across engines
                car.Initialize(trackSpline, i, distM, lateralOffsetM, 1.0f, isShowcase);

                Material sharedMat = useMaterialPropertyBlock ? null : GetOrCreateTeamMaterial(team);
                car.ApplyTeamLivery(team, carNum, sharedMat, useMaterialPropertyBlock);
                car.SetRainLightState(m_CurrentRainLightOn, m_CurrentRainLightBlink);

                m_ActiveCars.Add(car);
                if (isHero)
                {
                    m_HeroCar = car;
                }
            }
            SetPackAtDistance(heroStartDistM, isShowcase);
        }

        public void SetPackAtDistance(float heroDistM, bool staticPose)
        {
            startM = heroDistM;
            this.staticPose = staticPose;
            replay = new PackReplay(trackSpline.TotalLengthM, d => trackSpline.SampleAtDistance(startM + d).targetSpeedKmh);
            ResetReplay();
        }

        public void StepAllCars(float dt)
        {
            if (HeroCar != null && HeroCar.allowManualOverride)
            {
                // Interactive keyboard control is separate from measured replay.
                foreach (var car in m_ActiveCars) car.StepSimulation(dt);
                return;
            }
            SeekReplay(replaySeconds + dt);
        }

        public void ResetReplay() => SeekReplay(0.0);

        public void SeekReplay(double elapsedSeconds)
        {
            if (replay == null) return;
            replaySeconds = System.Math.Max(0.0, elapsedSeconds);
            float speed = 0f, accel = 0f;
            double travel = staticPose ? 0.0 : replay.Sample(replaySeconds, out speed, out accel);
            float hero = (float)(travel % trackSpline.TotalLengthM) + startM;
            float spin = (float)((travel / 0.36 * 180.0 / System.Math.PI) % 360.0);
            for (int i = 0; i < m_ActiveCars.Count; i++)
            {
                float distance = hero + i * PackReplay.GridPitchM;
                var frame = trackSpline.SampleAtDistance(distance);
                float lateral = staticPose ? 0f : PackReplay.Lateral(i, m_ActiveCars.Count, frame.racelineOffsetM, frame.widthM);
                m_ActiveCars[i].ApplyReplay(frame, lateral, speed, accel, spin, (float)replaySeconds, staticPose);
            }
        }

        public void SetWeatherRainLights(bool active, bool blink)
        {
            m_CurrentRainLightOn = active;
            m_CurrentRainLightBlink = blink;
            for (int i = 0; i < m_ActiveCars.Count; i++)
            {
                if (m_ActiveCars[i] != null)
                {
                    m_ActiveCars[i].SetRainLightState(active, blink);
                }
            }
        }

        public void SetOptimizedBatching(bool enabled)
        {
            useMaterialPropertyBlock = !enabled;
            if (m_TeamsConfig == null)
            {
                m_TeamsConfig = TeamsLiveriesConfigData.LoadDefaultOrFile();
            }
            for (int i = 0; i < m_ActiveCars.Count; i++)
            {
                FormulaCarController car = m_ActiveCars[i];
                if (car == null) continue;
                car.useOptimizedBatching = enabled;
                TeamLiveryData team = m_TeamsConfig.GetByTeamId(car.TeamId);
                Material sharedMat = useMaterialPropertyBlock ? null : GetOrCreateTeamMaterial(team);
                car.ApplyTeamLivery(team, car.CarNumber, sharedMat, useMaterialPropertyBlock);
                car.RefreshRainLightBatching();
            }
        }

        public List<Material> CollectAllCarPaintMaterials()
        {
            var result = new List<Material>();
            var unique = new HashSet<Material>();

            void TryAdd(Material m)
            {
                if (m != null && unique.Add(m))
                {
                    result.Add(m);
                }
            }

            TryAdd(baseCarPaintGlossMaterial);
            TryAdd(baseCarPaintMatteMaterial);
            foreach (var kvp in m_SharedTeamMaterials)
            {
                TryAdd(kvp.Value);
            }

            for (int i = 0; i < m_ActiveCars.Count; i++)
            {
                FormulaCarController car = m_ActiveCars[i];
                if (car == null || car.paintRenderers == null) continue;
                for (int r = 0; r < car.paintRenderers.Length; r++)
                {
                    if (car.paintRenderers[r] == null) continue;
                    var mats = car.paintRenderers[r].sharedMaterials;
                    for (int m = 0; m < mats.Length; m++)
                    {
                        if (mats[m] != null && (mats[m].name.Contains("MAT_CarPaint") || (mats[m].shader != null && mats[m].shader.name == "FormulaBenchmark/CarPaintURP")))
                        {
                            TryAdd(mats[m]);
                        }
                    }
                }
            }
            return result;
        }

        private float ResolveScenarioStartDist(string scenarioId)
        {
            if (string.Equals(scenarioId, "pit_complex", System.StringComparison.OrdinalIgnoreCase))
            {
                return 2020.0f;
            }
            if (string.Equals(scenarioId, "showcase", System.StringComparison.OrdinalIgnoreCase))
            {
                return 30.0f;
            }
            return 0.0f;
        }

        private Material GetOrCreateTeamMaterial(TeamLiveryData team)
        {
            if (m_SharedTeamMaterials.TryGetValue(team.id, out Material existing) && existing != null)
            {
                return existing;
            }

            Material template = team.gloss_ratio >= 0.55f ? baseCarPaintGlossMaterial : baseCarPaintMatteMaterial;
            if (template == null)
            {
                Shader s = Shader.Find("FormulaBenchmark/CarPaintURP") ?? Shader.Find("Universal Render Pipeline/Lit");
                template = new Material(s);
            }

            Material instance = new Material(template)
            {
                name = $"MAT_CarPaint_Team{team.id:00}_{team.name.Replace(" ", "_")}"
            };
            instance.SetColor("_BaseColor", team.primary_rgb);
            instance.SetColor("_SecondaryColor", team.secondary_rgb);
            instance.SetColor("_AccentColor", team.accent_rgb);
            instance.SetFloat("_GlossRatio", team.gloss_ratio);
            instance.enableInstancing = true;

            m_SharedTeamMaterials[team.id] = instance;
            return instance;
        }

        private FormulaCarController InstantiateCarInstance(int slotIndex, TeamLiveryData team, int carNum)
        {
            FormulaCarController instance;
            if (carPrefab != null)
            {
                instance = Instantiate(carPrefab, carsParent);
            }
            else
            {
                instance = CreateProceduralFallbackCar(carsParent);
            }

            instance.name = $"FormulaCar_{slotIndex:00}_T{team.id:00}_No{carNum:00}";
            return instance;
        }

        private void ClearExistingCars()
        {
            for (int i = 0; i < m_ActiveCars.Count; i++)
            {
                if (m_ActiveCars[i] != null)
                {
                    Destroy(m_ActiveCars[i].gameObject);
                }
            }
            m_ActiveCars.Clear();
            m_HeroCar = null;
        }

        /// <summary>
        /// Emergency runtime fallback car geometry strictly matching coordinate_and_asset_spec.json
        /// dimensions (5.40m x 1.90m, wheelbase 3.40m, wheel_radius 0.36m) if prefab was not assigned.
        /// </summary>
        private FormulaCarController CreateProceduralFallbackCar(Transform parent)
        {
            var root = new GameObject("FormulaCar_ProceduralFallback");
            root.transform.SetParent(parent, false);
            var controller = root.AddComponent<FormulaCarController>();

            var visual = new GameObject("ChassisVisual");
            visual.transform.SetParent(root.transform, false);
            controller.chassisVisualRoot = visual.transform;

            Material paintMat = baseCarPaintGlossMaterial != null
                ? baseCarPaintGlossMaterial
                : new Material(Shader.Find("FormulaBenchmark/CarPaintURP") ?? Shader.Find("Universal Render Pipeline/Lit")) { name = "MAT_CarPaint_Gloss" };
            Material darkMat = new Material(Shader.Find("Universal Render Pipeline/Lit")) { color = new Color(0.08f, 0.08f, 0.09f) };

            var body = GameObject.CreatePrimitive(PrimitiveType.Cube);
            body.name = "MonocoqueBody";
            body.transform.SetParent(visual.transform, false);
            body.transform.localPosition = new Vector3(0f, 0.42f, 0f);
            body.transform.localScale = new Vector3(1.15f, 0.48f, 4.6f);
            Destroy(body.GetComponent<Collider>());
            var bodyRenderer = body.GetComponent<Renderer>();
            bodyRenderer.sharedMaterial = paintMat;
            controller.paintRenderers = new[] { bodyRenderer };

            // 4 independent wheels at exact contract coordinates (front_axle_z=+1.70, rear_axle_z=-1.70, half_track=0.78, radius=0.36)
            controller.frontLeftSteerPivot = CreateFallbackWheel(root.transform, "Wheel_FL", new Vector3(-0.78f, 0.36f, 1.70f), 0.305f, darkMat, out controller.frontLeftWheelMesh);
            controller.frontRightSteerPivot = CreateFallbackWheel(root.transform, "Wheel_FR", new Vector3(0.78f, 0.36f, 1.70f), 0.305f, darkMat, out controller.frontRightWheelMesh);
            CreateFallbackWheel(root.transform, "Wheel_RL", new Vector3(-0.78f, 0.36f, -1.70f), 0.375f, darkMat, out controller.rearLeftWheelMesh);
            CreateFallbackWheel(root.transform, "Wheel_RR", new Vector3(0.78f, 0.36f, -1.70f), 0.375f, darkMat, out controller.rearRightWheelMesh);

            controller.CaptureBaseTransforms();
            return controller;
        }

        private static Transform CreateFallbackWheel(Transform parent, string name, Vector3 localPos, float width, Material mat, out Transform spinMesh)
        {
            var pivot = new GameObject(name + "_Pivot");
            pivot.transform.SetParent(parent, false);
            pivot.transform.localPosition = localPos;

            var wheel = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            wheel.name = name + "_Mesh";
            wheel.transform.SetParent(pivot.transform, false);
            wheel.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
            wheel.transform.localScale = new Vector3(0.72f, width * 0.5f, 0.72f);
            Destroy(wheel.GetComponent<Collider>());
            wheel.GetComponent<Renderer>().sharedMaterial = mat;

            spinMesh = wheel.transform;
            return pivot.transform;
        }
    }
}
