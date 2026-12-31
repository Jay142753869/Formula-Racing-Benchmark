using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Deterministic Formula car controller driving along TrackSpline (with optional M-key manual control
    /// for interactive QA), animating 4 independent wheels (spin + front steering knuckles),
    /// steering wheel rotation, subtle visual suspension heave/pitch/roll, 3-level LODs,
    /// team livery styling (shared team material OR MaterialPropertyBlock), and rain light state.
    /// </summary>
    public class FormulaCarController : MonoBehaviour
    {
        public const float WheelRadiusM = 0.36f; // Locked in Configs/coordinate_and_asset_spec.json

        [Header("Hierarchy References")]
        public Transform chassisVisualRoot;
        public Transform frontLeftSteerPivot;
        public Transform frontRightSteerPivot;
        public Transform frontLeftWheelMesh;
        public Transform frontRightWheelMesh;
        public Transform rearLeftWheelMesh;
        public Transform rearRightWheelMesh;
        public Transform steeringWheelTransform;
        public Renderer rainLightRenderer;
        public LODGroup carLodGroup;

        [Header("Material Renderers")]
        public Renderer[] paintRenderers;
        public Renderer[] detailShadowRenderers;

        [Header("Autonomous & Driving Parameters")]
        public bool allowManualOverride = false;
        public bool isStaticShowcase = false;
        public bool useOptimizedBatching = false;
        public float speedMultiplier = 1.0f;
        public float lateralOffsetBiasM = 0.0f;
        public float racelineFollowWeight = 1.0f;

        private TrackSpline m_TrackSpline;
        private float m_CurrentDistM;
        private float m_CurrentSpeedMps;
        private float m_PreviousSpeedMps;
        private float m_CurrentSteerDeg;
        private float m_WheelSpinAngleDeg;
        private float m_CurrentLateralM;
        private bool m_ManualMode;
        private float m_ManualSpeedMps;
        private float m_ManualLateralM;
        private float m_SimClockS;
        private bool m_RainLightActive;
        private bool m_RainLightBlink;

        private MaterialPropertyBlock m_PaintPropertyBlock;
        private MaterialPropertyBlock m_RainLightBlock;
        private Renderer[] m_FlWheelRenderers;
        private Renderer[] m_FrWheelRenderers;
        private Renderer[] m_RlWheelRenderers;
        private Renderer[] m_RrWheelRenderers;
        private bool m_WheelRenderersCached;
        private bool m_ShadowTierApplied;
        private bool m_LastHighDetailShadows;
        private bool m_LastAllowWheelShadows;
        private bool m_RainLightStateApplied;
        private bool m_LastRainLightLit;
        private static Material s_SharedRainLightOnMat;
        private static Material s_SharedRainLightOffMat;
        private Vector3 m_ChassisBaseLocalPos;
        private Quaternion m_ChassisBaseLocalRot;
        private Quaternion m_SteeringBaseLocalRot;
        private bool m_BaseTransformsCaptured;

        private static readonly int PropBaseColor = Shader.PropertyToID("_BaseColor");
        private static readonly int PropSecondaryColor = Shader.PropertyToID("_SecondaryColor");
        private static readonly int PropAccentColor = Shader.PropertyToID("_AccentColor");
        private static readonly int PropGlossRatio = Shader.PropertyToID("_GlossRatio");
        private static readonly int PropEmissionColor = Shader.PropertyToID("_EmissionColor");

        public int CarSlotIndex { get; private set; }
        public int TeamId { get; private set; } = 1;
        public int CarNumber { get; private set; } = 1;
        public float TrackDistanceM => m_CurrentDistM;
        public float SpeedKmh => m_CurrentSpeedMps * 3.6f;
        public float SpeedMps => m_CurrentSpeedMps;
        public int CurrentSectorId { get; private set; }
        public bool IsManualMode => m_ManualMode;

        private void Awake()
        {
            CaptureBaseTransforms();
        }

        public void CaptureBaseTransforms()
        {
            if (m_BaseTransformsCaptured) return;
            if (chassisVisualRoot != null)
            {
                m_ChassisBaseLocalPos = chassisVisualRoot.localPosition;
                m_ChassisBaseLocalRot = chassisVisualRoot.localRotation;
            }
            if (steeringWheelTransform != null)
            {
                m_SteeringBaseLocalRot = steeringWheelTransform.localRotation;
            }
            m_BaseTransformsCaptured = true;
        }

        public void Initialize(TrackSpline spline, int slotIndex, float startDistM, float lateralBiasM, float speedScale, bool staticMode)
        {
            CaptureBaseTransforms();
            m_TrackSpline = spline;
            CarSlotIndex = slotIndex;
            lateralOffsetBiasM = lateralBiasM;
            speedMultiplier = speedScale;
            isStaticShowcase = staticMode;
            m_ManualMode = false;
            m_SimClockS = 0f;

            TeleportToDistance(startDistM, lateralBiasM, staticMode);
        }

        public void TeleportToDistance(float distM, float lateralOffsetM, bool staticPose)
        {
            if (m_TrackSpline == null) return;
            m_CurrentDistM = m_TrackSpline.WrapDistance(distM);
            m_CurrentLateralM = lateralOffsetM;
            m_ManualLateralM = lateralOffsetM;
            isStaticShowcase = staticPose;

            TrackSplineSample sample = m_TrackSpline.SampleAtDistance(m_CurrentDistM);
            CurrentSectorId = sample.sectorId;
            float speedKmh = staticPose ? 0f : sample.targetSpeedKmh * speedMultiplier;
            m_CurrentSpeedMps = speedKmh / 3.6f;
            m_PreviousSpeedMps = m_CurrentSpeedMps;
            m_ManualSpeedMps = m_CurrentSpeedMps;
            m_CurrentSteerDeg = staticPose ? 0f : sample.steerAngleDeg;

            ApplyWorldPose(sample, m_CurrentLateralM, 0f, 0f);
            UpdateWheelMeshes(0f);
        }

        public void ApplyTeamLivery(TeamLiveryData team, int carNumber, Material sharedTeamMaterial = null, bool usePropertyBlock = true)
        {
            if (team == null) return;
            TeamId = team.id;
            CarNumber = carNumber;

            if (paintRenderers == null || paintRenderers.Length == 0)
            {
                FindPaintRenderers();
            }

            if (sharedTeamMaterial != null && !usePropertyBlock)
            {
                for (int i = 0; i < paintRenderers.Length; i++)
                {
                    Renderer r = paintRenderers[i];
                    if (r == null) continue;
                    r.SetPropertyBlock(null);
                    Material[] mats = r.sharedMaterials;
                    bool modified = false;
                    for (int m = 0; m < mats.Length; m++)
                    {
                        r.SetPropertyBlock(null, m);
                        if (mats[m] != null && IsCarPaintMaterial(mats[m]))
                        {
                            mats[m] = sharedTeamMaterial;
                            modified = true;
                        }
                    }
                    if (modified)
                    {
                        r.sharedMaterials = mats;
                    }
                }
                return;
            }

            if (m_PaintPropertyBlock == null)
            {
                m_PaintPropertyBlock = new MaterialPropertyBlock();
            }

            m_PaintPropertyBlock.SetColor(PropBaseColor, team.primary_rgb);
            m_PaintPropertyBlock.SetColor(PropSecondaryColor, team.secondary_rgb);
            m_PaintPropertyBlock.SetColor(PropAccentColor, team.accent_rgb);
            m_PaintPropertyBlock.SetFloat(PropGlossRatio, team.gloss_ratio);

            for (int i = 0; i < paintRenderers.Length; i++)
            {
                Renderer r = paintRenderers[i];
                if (r == null) continue;
                Material[] mats = r.sharedMaterials;
                bool appliedSubmesh = false;
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] != null && IsCarPaintMaterial(mats[m]))
                    {
                        r.SetPropertyBlock(m_PaintPropertyBlock, m);
                        appliedSubmesh = true;
                    }
                }
                if (!appliedSubmesh && mats.Length == 1)
                {
                    r.SetPropertyBlock(m_PaintPropertyBlock);
                }
            }
        }

        private static bool IsCarPaintMaterial(Material mat)
        {
            if (mat == null) return false;
            if (mat.name.Contains("MAT_CarPaint")) return true;
            return mat.shader != null && mat.shader.name == "FormulaBenchmark/CarPaintURP";
        }

        public void SetRainLightState(bool active, bool blink)
        {
            m_RainLightActive = active;
            m_RainLightBlink = blink;
            UpdateRainLightVisual();
        }

        public void SetDistanceLodTier(bool highDetailShadows, bool allowWheelShadows)
        {
            if (useOptimizedBatching)
            {
                if (m_ShadowTierApplied && m_LastHighDetailShadows == highDetailShadows && m_LastAllowWheelShadows == allowWheelShadows)
                {
                    return;
                }
                EnsureWheelRenderersCached();
                m_ShadowTierApplied = true;
                m_LastHighDetailShadows = highDetailShadows;
                m_LastAllowWheelShadows = allowWheelShadows;

                if (detailShadowRenderers != null)
                {
                    ShadowCastingMode mode = highDetailShadows ? ShadowCastingMode.On : ShadowCastingMode.Off;
                    for (int i = 0; i < detailShadowRenderers.Length; i++)
                    {
                        if (detailShadowRenderers[i] != null)
                        {
                            detailShadowRenderers[i].shadowCastingMode = mode;
                        }
                    }
                }

                ShadowCastingMode wheelShadowOpt = allowWheelShadows ? ShadowCastingMode.On : ShadowCastingMode.Off;
                ApplyShadowModeCached(m_FlWheelRenderers, wheelShadowOpt);
                ApplyShadowModeCached(m_FrWheelRenderers, wheelShadowOpt);
                ApplyShadowModeCached(m_RlWheelRenderers, wheelShadowOpt);
                ApplyShadowModeCached(m_RrWheelRenderers, wheelShadowOpt);
                return;
            }

            if (detailShadowRenderers != null)
            {
                ShadowCastingMode mode = highDetailShadows ? ShadowCastingMode.On : ShadowCastingMode.Off;
                for (int i = 0; i < detailShadowRenderers.Length; i++)
                {
                    if (detailShadowRenderers[i] != null)
                    {
                        detailShadowRenderers[i].shadowCastingMode = mode;
                    }
                }
            }

            ShadowCastingMode wheelShadow = allowWheelShadows ? ShadowCastingMode.On : ShadowCastingMode.Off;
            SetHierarchyShadowMode(frontLeftWheelMesh, wheelShadow);
            SetHierarchyShadowMode(frontRightWheelMesh, wheelShadow);
            SetHierarchyShadowMode(rearLeftWheelMesh, wheelShadow);
            SetHierarchyShadowMode(rearRightWheelMesh, wheelShadow);
        }

        private void EnsureWheelRenderersCached()
        {
            if (m_WheelRenderersCached) return;
            m_FlWheelRenderers = frontLeftWheelMesh != null ? frontLeftWheelMesh.GetComponentsInChildren<Renderer>(true) : System.Array.Empty<Renderer>();
            m_FrWheelRenderers = frontRightWheelMesh != null ? frontRightWheelMesh.GetComponentsInChildren<Renderer>(true) : System.Array.Empty<Renderer>();
            m_RlWheelRenderers = rearLeftWheelMesh != null ? rearLeftWheelMesh.GetComponentsInChildren<Renderer>(true) : System.Array.Empty<Renderer>();
            m_RrWheelRenderers = rearRightWheelMesh != null ? rearRightWheelMesh.GetComponentsInChildren<Renderer>(true) : System.Array.Empty<Renderer>();
            m_WheelRenderersCached = true;
        }

        private static void ApplyShadowModeCached(Renderer[] renderers, ShadowCastingMode mode)
        {
            if (renderers == null) return;
            for (int i = 0; i < renderers.Length; i++)
            {
                if (renderers[i] != null && renderers[i].shadowCastingMode != mode)
                {
                    renderers[i].shadowCastingMode = mode;
                }
            }
        }

        public void RefreshRainLightBatching()
        {
            m_RainLightStateApplied = false;
            UpdateRainLightVisual();
        }

        private static void SetHierarchyShadowMode(Transform root, ShadowCastingMode mode)
        {
            if (root == null) return;
            var renderers = root.GetComponentsInChildren<Renderer>(true);
            for (int i = 0; i < renderers.Length; i++)
            {
                renderers[i].shadowCastingMode = mode;
            }
        }

        public void ApplyReplay(TrackSplineSample sample, float lateral, float speedMps, float accelMps2,
            float spinDeg, float elapsed, bool staticPose)
        {
            m_CurrentDistM = sample.distM;
            CurrentSectorId = sample.sectorId;
            m_CurrentSpeedMps = m_PreviousSpeedMps = speedMps;
            m_CurrentLateralM = lateral;
            m_CurrentSteerDeg = staticPose ? 0f : Mathf.Clamp(sample.steerAngleDeg, -22f, 22f);
            m_SimClockS = elapsed;
            m_WheelSpinAngleDeg = spinDeg;
            ApplyWorldPose(sample, lateral, accelMps2, speedMps * speedMps * sample.curvature);
            UpdateWheelMeshes(0f);
            UpdateRainLightVisual();
        }

        public void StepSimulation(float dt)
        {
            if (m_TrackSpline == null) return;

            m_SimClockS += dt;

            if (allowManualOverride && Input.GetKeyDown(KeyCode.M))
            {
                m_ManualMode = !m_ManualMode;
                m_ManualSpeedMps = m_CurrentSpeedMps;
                m_ManualLateralM = m_CurrentLateralM;
                Debug.Log($"[FormulaCarController] Manual driving mode: {(m_ManualMode ? "ON" : "OFF")}");
            }

            if (isStaticShowcase)
            {
                m_CurrentSpeedMps = 0f;
                m_CurrentSteerDeg = 0f;
                UpdateRainLightVisual();
                return;
            }

            TrackSplineSample sample = m_TrackSpline.SampleAtDistance(m_CurrentDistM);
            float safeHalfWidth = Mathf.Max(2.0f, sample.widthM * 0.5f - 1.35f);

            if (m_ManualMode)
            {
                float throttle = Input.GetAxisRaw("Vertical");
                float steer = Input.GetAxisRaw("Horizontal");

                float accel = throttle >= 0f ? throttle * 16f : throttle * 32f;
                m_ManualSpeedMps = Mathf.Clamp(m_ManualSpeedMps + accel * dt, 0f, 330f / 3.6f);
                m_ManualLateralM = Mathf.Clamp(m_ManualLateralM + steer * 5.2f * dt, -safeHalfWidth, safeHalfWidth);

                m_CurrentSpeedMps = m_ManualSpeedMps;
                m_CurrentLateralM = m_ManualLateralM;
                m_CurrentSteerDeg = steer * 18f;
            }
            else
            {
                float targetSpeedMps = Mathf.Max(0f, (sample.targetSpeedKmh * speedMultiplier) / 3.6f);
                // Smooth realistic longitudinal acceleration / braking ramp while remaining 100% deterministic
                float maxRate = targetSpeedMps > m_CurrentSpeedMps ? 18.0f : 38.0f;
                m_CurrentSpeedMps = Mathf.MoveTowards(m_CurrentSpeedMps, targetSpeedMps, maxRate * dt);

                float desiredLateral = Mathf.Clamp(sample.racelineOffsetM * racelineFollowWeight + lateralOffsetBiasM, -safeHalfWidth, safeHalfWidth);
                m_CurrentLateralM = Mathf.MoveTowards(m_CurrentLateralM, desiredLateral, 3.8f * dt);
                m_CurrentSteerDeg = sample.steerAngleDeg;
            }

            m_CurrentDistM = m_TrackSpline.WrapDistance(m_CurrentDistM + m_CurrentSpeedMps * dt);
            sample = m_TrackSpline.SampleAtDistance(m_CurrentDistM);
            CurrentSectorId = sample.sectorId;

            float longAccelMps2 = dt > 1e-5f ? (m_CurrentSpeedMps - m_PreviousSpeedMps) / dt : 0f;
            float latAccelMps2 = m_CurrentSpeedMps * m_CurrentSpeedMps * sample.curvature;
            m_PreviousSpeedMps = m_CurrentSpeedMps;

            ApplyWorldPose(sample, m_CurrentLateralM, longAccelMps2, latAccelMps2);
            UpdateWheelMeshes(dt);
            UpdateRainLightVisual();
        }

        private void ApplyWorldPose(TrackSplineSample sample, float lateralM, float longAccelMps2, float latAccelMps2)
        {
            Vector3 worldPos = sample.position + sample.right * lateralM;
            Quaternion roadRot = sample.GetRoadRotation();
            transform.SetPositionAndRotation(worldPos, roadRot);

            if (chassisVisualRoot != null)
            {
                float pitchDeg = Mathf.Clamp(-longAccelMps2 * 0.045f, -0.85f, 1.15f);
                float rollDeg = Mathf.Clamp(latAccelMps2 * (0.35f / 9.81f), -1.25f, 1.25f);
                float speedNorm = Mathf.Clamp01(m_CurrentSpeedMps / 88.89f);
                float aeroSquat = -0.014f * speedNorm * speedNorm;
                float microHeave = Mathf.Sin(m_CurrentDistM * 0.95f) * 0.0045f * speedNorm;

                chassisVisualRoot.localPosition = m_ChassisBaseLocalPos + new Vector3(0f, aeroSquat + microHeave, 0f);
                chassisVisualRoot.localRotation = m_ChassisBaseLocalRot * Quaternion.Euler(pitchDeg, 0f, rollDeg);
            }
        }

        private void UpdateWheelMeshes(float dt)
        {
            // Spin angular velocity omega = v / wheel_radius (rad/s)
            float omegaRadPerSec = m_CurrentSpeedMps / WheelRadiusM;
            m_WheelSpinAngleDeg = (m_WheelSpinAngleDeg + omegaRadPerSec * Mathf.Rad2Deg * dt) % 360f;
            Quaternion spinRot = Quaternion.Euler(m_WheelSpinAngleDeg, 0f, 0f);
            Quaternion steerRot = Quaternion.Euler(0f, m_CurrentSteerDeg, 0f);

            if (frontLeftSteerPivot != null) frontLeftSteerPivot.localRotation = steerRot;
            if (frontRightSteerPivot != null) frontRightSteerPivot.localRotation = steerRot;

            if (frontLeftWheelMesh != null) frontLeftWheelMesh.localRotation = spinRot;
            if (frontRightWheelMesh != null) frontRightWheelMesh.localRotation = spinRot;
            if (rearLeftWheelMesh != null) rearLeftWheelMesh.localRotation = spinRot;
            if (rearRightWheelMesh != null) rearRightWheelMesh.localRotation = spinRot;

            if (steeringWheelTransform != null)
            {
                // Formula steering wheel rotates around local forward/Z axis (multiplier ~5.5x wheel angle)
                steeringWheelTransform.localRotation = m_SteeringBaseLocalRot * Quaternion.Euler(0f, 0f, -m_CurrentSteerDeg * 6.5f);
            }
        }

        private void UpdateRainLightVisual()
        {
            if (rainLightRenderer == null) return;

            bool lit = m_RainLightActive && (!m_RainLightBlink || Mathf.Sin(m_SimClockS * Mathf.PI * 8f) > 0f);

            if (useOptimizedBatching)
            {
                if (m_RainLightStateApplied && m_LastRainLightLit == lit)
                {
                    return;
                }
                m_RainLightStateApplied = true;
                m_LastRainLightLit = lit;

                Material[] optMats = rainLightRenderer.sharedMaterials;
                if (optMats == null || optMats.Length == 0) return;

                int rainSlot = optMats.Length == 1 ? 0 : -1;
                if (rainSlot < 0)
                {
                    for (int m = 0; m < optMats.Length; m++)
                    {
                        if (optMats[m] != null && optMats[m].name.IndexOf("RainLight", System.StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            rainSlot = m;
                            break;
                        }
                    }
                }
                if (rainSlot < 0) return;

                if (s_SharedRainLightOnMat == null || s_SharedRainLightOffMat == null)
                {
                    Material src = optMats[rainSlot];
                    s_SharedRainLightOffMat = new Material(src) { name = "MAT_Emissive_RainLight_Off", enableInstancing = true };
                    s_SharedRainLightOffMat.EnableKeyword("_EMISSION");
                    s_SharedRainLightOffMat.SetColor(PropEmissionColor, Color.black);

                    s_SharedRainLightOnMat = new Material(src) { name = "MAT_Emissive_RainLight_On", enableInstancing = true };
                    s_SharedRainLightOnMat.EnableKeyword("_EMISSION");
                    s_SharedRainLightOnMat.SetColor(PropEmissionColor, new Color(6.0f, 0.15f, 0.08f, 1.0f));
                }

                // Clear MaterialPropertyBlock so renderer remains SRP Batcher & GPU Resident Drawer eligible
                rainLightRenderer.SetPropertyBlock(null);
                rainLightRenderer.SetPropertyBlock(null, rainSlot);
                optMats[rainSlot] = lit ? s_SharedRainLightOnMat : s_SharedRainLightOffMat;
                rainLightRenderer.sharedMaterials = optMats;
                return;
            }

            if (m_RainLightBlock == null) m_RainLightBlock = new MaterialPropertyBlock();

            Color emissive = lit ? new Color(6.0f, 0.15f, 0.08f, 1.0f) : Color.black;
            m_RainLightBlock.SetColor(PropEmissionColor, emissive);

            Material[] mats = rainLightRenderer.sharedMaterials;
            if (mats != null && mats.Length > 1)
            {
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] != null && mats[m].name.IndexOf("RainLight", System.StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        rainLightRenderer.SetPropertyBlock(m_RainLightBlock, m);
                        return;
                    }
                }
            }
            else
            {
                rainLightRenderer.SetPropertyBlock(m_RainLightBlock);
            }
        }

        public void FindPaintRenderers()
        {
            var found = new List<Renderer>();
            var all = GetComponentsInChildren<Renderer>(true);
            for (int i = 0; i < all.Length; i++)
            {
                var r = all[i];
                if (r == null) continue;
                var mats = r.sharedMaterials;
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] != null && IsCarPaintMaterial(mats[m]))
                    {
                        found.Add(r);
                        break;
                    }
                }
            }
            paintRenderers = found.ToArray();
        }
    }
}
