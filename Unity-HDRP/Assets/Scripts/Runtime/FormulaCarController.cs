using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering.HighDefinition;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Controls a single Formula racing car: deterministic chassis pose, 4 independent wheels
    /// (spin + Ackermann steering), steering wheel angle, visual suspension heave/pitch/roll,
    /// 3-LOD renderers, MaterialPropertyBlock team livery, and HDRP Clear Coat ablation control.
    /// Exact physical dimensions conform to Configs/coordinate_and_asset_spec.json.
    /// </summary>
    public sealed class FormulaCarController : MonoBehaviour
    {
        public const float WheelRadiusM = 0.36f;
        public const float FrontAxleZ = 1.70f;
        public const float RearAxleZ = -1.70f;
        public const float TrackWidthM = 1.56f;
        public const float GroundClearanceM = 0.035f;

        [Header("Car Identity")]
        public int carIndex;
        public int teamId = 1;
        public int carNumber = 1;
        public string teamName = "Apex Sovereign GP";

        [Header("Visual Hierarchy")]
        public Transform chassisVisualRoot;
        public Transform wheelSteerFL;
        public Transform wheelSteerFR;
        public Transform wheelSpinFL;
        public Transform wheelSpinFR;
        public Transform wheelSpinRL;
        public Transform wheelSpinRR;
        public Transform steeringWheelPivot;
        public Transform mirrorLeftMount;
        public Transform mirrorRightMount;
        public Renderer rainLightRenderer;
        public LODGroup carLodGroup;

        private readonly List<Renderer> _paintRenderers = new List<Renderer>();
        private readonly List<Renderer> _allRenderers = new List<Renderer>();
        private MaterialPropertyBlock _paintPropBlock;
        private MaterialPropertyBlock _rainLightPropBlock;

        private static readonly int BaseColorId = Shader.PropertyToID("_BaseColor");
        private static readonly int CoatMaskId = Shader.PropertyToID("_CoatMask");
        private static readonly int EmissiveColorId = Shader.PropertyToID("_EmissiveColor");

        private Color _primaryColor = new Color(0.78f, 0.08f, 0.11f, 1.0f);
        private Color _secondaryColor = new Color(0.10f, 0.11f, 0.13f, 1.0f);
        private float _glossRatio = 0.85f;
        private bool _clearCoatEnabled = true;

        private float _wheelSpinDeg;
        private float _currentSpeedMps;
        private float _prevSpeedMps;
        private float _currentSteerDeg;
        private float _trackDistM;
        private float _lateralOffsetM;
        private bool _rainLightActive;
        private float _rainLightTimer;

        public float CurrentSpeedKmh => _currentSpeedMps * 3.6f;
        public float CurrentSpeedMps => _currentSpeedMps;
        public float TrackDistanceM => _trackDistM;
        public float LateralOffsetM => _lateralOffsetM;

        private void Awake()
        {
            CacheRenderers();
        }

        public void CacheRenderers()
        {
            _paintPropBlock ??= new MaterialPropertyBlock();
            _rainLightPropBlock ??= new MaterialPropertyBlock();
            _paintRenderers.Clear();
            _allRenderers.Clear();

            var renderers = GetComponentsInChildren<Renderer>(true);
            for (int i = 0; i < renderers.Length; i++)
            {
                Renderer r = renderers[i];
                _allRenderers.Add(r);

                Material[] mats = r.sharedMaterials;
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] != null &&
                        (mats[m].name.Contains("CarPaint") || mats[m].name.Contains("MAT_CarPaint")))
                    {
                        _paintRenderers.Add(r);
                        break;
                    }
                }
            }
        }

        public void ApplyLivery(TeamLiveryData team, int assignedNumber)
        {
            if (team == null)
            {
                return;
            }

            teamId = team.id;
            teamName = team.name;
            carNumber = assignedNumber;
            _primaryColor = team.primaryRgb;
            _secondaryColor = team.secondaryRgb;
            _glossRatio = Mathf.Clamp01(team.glossRatio);

            if (_paintRenderers.Count == 0)
            {
                CacheRenderers();
            }

            ApplyPaintProperties();
        }

        public void SetClearCoatEnabled(bool enabled)
        {
            _clearCoatEnabled = enabled;
            ApplyPaintProperties();
        }

        private void ApplyPaintProperties()
        {
            if (_paintPropBlock == null)
            {
                _paintPropBlock = new MaterialPropertyBlock();
            }

            for (int i = 0; i < _paintRenderers.Count; i++)
            {
                Renderer r = _paintRenderers[i];
                if (r == null)
                {
                    continue;
                }

                Material[] sharedMats = r.sharedMaterials;
                for (int sub = 0; sub < sharedMats.Length; sub++)
                {
                    Material mat = sharedMats[sub];
                    if (mat == null)
                    {
                        continue;
                    }

                    bool isGloss = mat.name.Contains("CarPaint_Gloss");
                    bool isMatte = mat.name.Contains("CarPaint_Matte");
                    if (!isGloss && !isMatte)
                    {
                        continue;
                    }

                    r.GetPropertyBlock(_paintPropBlock, sub);
                    _paintPropBlock.SetColor(BaseColorId, isGloss ? _primaryColor : _secondaryColor);
                    float coat = (_clearCoatEnabled && isGloss) ? Mathf.Lerp(0.35f, 1.0f, _glossRatio) : 0.0f;
                    _paintPropBlock.SetFloat(CoatMaskId, coat);
                    r.SetPropertyBlock(_paintPropBlock, sub);
                }
            }
        }

        public void SetRainLightMode(bool active)
        {
            _rainLightActive = active;
            UpdateRainLightEmissive(active ? 1.0f : 0.0f);
        }

        public void SetShadowCastingEnabled(bool castShadows)
        {
            var mode = castShadows
                ? UnityEngine.Rendering.ShadowCastingMode.On
                : UnityEngine.Rendering.ShadowCastingMode.Off;

            for (int i = 0; i < _allRenderers.Count; i++)
            {
                if (_allRenderers[i] != null)
                {
                    _allRenderers[i].shadowCastingMode = mode;
                }
            }
        }

        public void UpdateKinematics(
            TrackFrame frame,
            float lateralOffsetM,
            float speedKmh,
            float deltaTime,
            bool isStatic)
        {
            _trackDistM = frame.DistanceM;
            _lateralOffsetM = lateralOffsetM;

            float targetSpeedMps = isStatic ? 0.0f : Mathf.Max(0.0f, speedKmh / 3.6f);
            float accelMps2 = (deltaTime > 1e-4f) ? (targetSpeedMps - _prevSpeedMps) / deltaTime : 0.0f;
            _prevSpeedMps = _currentSpeedMps;
            _currentSpeedMps = targetSpeedMps;
            _currentSteerDeg = isStatic ? 0.0f : Mathf.Clamp(frame.SteerAngleDeg, -22.0f, 22.0f);

            // Root transform sits flush on road plane along spline frame
            Vector3 worldPos = frame.Position + frame.Right * lateralOffsetM;
            transform.SetPositionAndRotation(worldPos, frame.Rotation);

            // Wheel rotation: omega = v / R
            if (!isStatic && deltaTime > 0.0f)
            {
                float radPerSec = _currentSpeedMps / WheelRadiusM;
                _wheelSpinDeg = (_wheelSpinDeg + radPerSec * Mathf.Rad2Deg * deltaTime) % 360.0f;
            }

            // Slight Ackermann inner/outer steering split
            float innerSteer = _currentSteerDeg * 1.06f;
            float outerSteer = _currentSteerDeg * 0.94f;
            float flYaw = (_currentSteerDeg >= 0f) ? outerSteer : innerSteer;
            float frYaw = (_currentSteerDeg >= 0f) ? innerSteer : outerSteer;

            if (wheelSteerFL != null) wheelSteerFL.localRotation = Quaternion.Euler(0.0f, flYaw, 0.0f);
            if (wheelSteerFR != null) wheelSteerFR.localRotation = Quaternion.Euler(0.0f, frYaw, 0.0f);

            Quaternion spinRot = Quaternion.Euler(_wheelSpinDeg, 0.0f, 0.0f);
            if (wheelSpinFL != null) wheelSpinFL.localRotation = spinRot;
            if (wheelSpinFR != null) wheelSpinFR.localRotation = spinRot;
            if (wheelSpinRL != null) wheelSpinRL.localRotation = spinRot;
            if (wheelSpinRR != null) wheelSpinRR.localRotation = spinRot;

            // Formula steering wheel lock ratio (~180 deg wheel = 22 deg tire lock)
            if (steeringWheelPivot != null)
            {
                steeringWheelPivot.localRotation = Quaternion.Euler(0.0f, 0.0f, -_currentSteerDeg * 6.5f);
            }

            // Visual suspension aero-squat, pitch under braking, lateral roll & high-speed tarmac heave
            if (chassisVisualRoot != null)
            {
                if (isStatic)
                {
                    chassisVisualRoot.localPosition = Vector3.zero;
                    chassisVisualRoot.localRotation = Quaternion.identity;
                }
                else
                {
                    float speedNorm = Mathf.Clamp01(_currentSpeedMps / 88.89f); // 320 km/h
                    float aeroSquatM = -0.014f * speedNorm * speedNorm;
                    float roadRippleM = Mathf.Sin(_trackDistM * 0.95f + carIndex * 1.7f) * 0.0045f * speedNorm;
                    float pitchDeg = Mathf.Clamp(-accelMps2 * 0.045f, -0.85f, 1.15f);
                    float lateralG = _currentSpeedMps * _currentSpeedMps * frame.Curvature / 9.81f;
                    float rollDeg = Mathf.Clamp(lateralG * 0.35f, -1.25f, 1.25f);

                    chassisVisualRoot.localPosition = new Vector3(0.0f, aeroSquatM + roadRippleM, 0.0f);
                    chassisVisualRoot.localRotation = Quaternion.Euler(pitchDeg, 0.0f, rollDeg);
                }
            }

            // FIA rear rain light 4 Hz blink in wet/night weather
            if (_rainLightActive)
            {
                _rainLightTimer += deltaTime;
                float blink = (Mathf.Sin(_rainLightTimer * Mathf.PI * 8.0f) > 0.0f) ? 1.0f : 0.15f;
                UpdateRainLightEmissive(blink);
            }
        }

        private void UpdateRainLightEmissive(float intensity01)
        {
            if (rainLightRenderer == null)
            {
                return;
            }

            _rainLightPropBlock ??= new MaterialPropertyBlock();
            rainLightRenderer.GetPropertyBlock(_rainLightPropBlock);
            // HDRP Emissive color in linear nits/EV scale
            Color hdrRed = new Color(1.0f, 0.03f, 0.01f, 1.0f) * (intensity01 * 2400.0f);
            _rainLightPropBlock.SetColor(EmissiveColorId, hdrRed);
            rainLightRenderer.SetPropertyBlock(_rainLightPropBlock);
        }

        /// <summary>
        /// Toggles Clear Coat shader feature globally across shared car paint materials
        /// so no_clearcoat ablation removes the actual HDRP Clear Coat BRDF variant cost.
        /// </summary>
        public static void SetGlobalClearCoatOnMaterials(IEnumerable<Material> paintMaterials, bool enabled)
        {
            if (paintMaterials == null)
            {
                return;
            }

            foreach (Material mat in paintMaterials)
            {
                if (mat == null)
                {
                    continue;
                }

                if (enabled)
                {
                    mat.EnableKeyword("_MATERIAL_FEATURE_CLEAR_COAT");
                    if (mat.HasProperty(CoatMaskId))
                    {
                        mat.SetFloat(CoatMaskId, mat.name.Contains("Matte") ? 0.0f : 1.0f);
                    }
                }
                else
                {
                    mat.DisableKeyword("_MATERIAL_FEATURE_CLEAR_COAT");
                    if (mat.HasProperty(CoatMaskId))
                    {
                        mat.SetFloat(CoatMaskId, 0.0f);
                    }
                }

                HDMaterial.ValidateMaterial(mat);
            }
        }
    }
}
