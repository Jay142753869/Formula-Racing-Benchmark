using System;
using UnityEngine;
using UnityEngine.Rendering.HighDefinition;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Controls all 5 locked cameras from Configs/cameras.json (tcam, cockpit, chase, trackside, showcase)
    /// using HDRP HDAdditionalCameraData + Physical Camera exact vertical FOV parity and 0.08m/2500m clips.
    /// Zero damping is strictly enforced during automated benchmarks for frame-exact cross-engine comparison.
    /// </summary>
    [RequireComponent(typeof(Camera))]
    public sealed class CameraRigController : MonoBehaviour
    {
        [Header("References")]
        public Camera targetCamera;
        public HDAdditionalCameraData hdCameraData;
        public TrackSpline trackSpline;

        private CameraConfigCollection _config;
        private CameraPresetData _activePreset;
        private string _activeCameraId = "tcam";
        private Transform _heroCarTransform;
        private float _orbitElapsedS;

        public string ActiveCameraId => _activeCameraId;
        public CameraPresetData ActivePreset => _activePreset;

        private void Awake()
        {
            EnsureCameraComponents();
        }

        public void EnsureCameraComponents()
        {
            if (targetCamera == null)
            {
                targetCamera = GetComponent<Camera>();
            }

            if (hdCameraData == null && targetCamera != null)
            {
                hdCameraData = targetCamera.GetComponent<HDAdditionalCameraData>();
                if (hdCameraData == null)
                {
                    hdCameraData = targetCamera.gameObject.AddComponent<HDAdditionalCameraData>();
                }
            }
        }

        public void Initialize(CameraConfigCollection config, TrackSpline spline, Transform heroCar)
        {
            EnsureCameraComponents();
            _config = config ?? BenchmarkConfigLoader.LoadCameraConfigs();
            trackSpline = spline != null ? spline : FindFirstObjectByType<TrackSpline>();
            _heroCarTransform = heroCar;

            if (targetCamera != null)
            {
                targetCamera.nearClipPlane = _config.nearClipM;
                targetCamera.farClipPlane = _config.farClipM;
                targetCamera.usePhysicalProperties = true;
                targetCamera.sensorSize = new Vector2(36.0f, 24.0f);
                targetCamera.gateFit = Camera.GateFitMode.Vertical;
                targetCamera.iso = 100;
                targetCamera.shutterSpeed = 0.005f;
                targetCamera.aperture = 8.0f;
                targetCamera.allowDynamicResolution = false;
            }

            if (hdCameraData != null)
            {
                hdCameraData.allowDynamicResolution = false;
                hdCameraData.allowDeepLearningSuperSampling = false;
            }

            SetCameraPreset(_config.primaryCamera);
        }

        public void SetHeroCar(Transform heroCar)
        {
            _heroCarTransform = heroCar;
        }

        public void SetCameraPreset(string cameraId)
        {
            EnsureCameraComponents();
            _config ??= BenchmarkConfigLoader.LoadCameraConfigs();

            string key = string.IsNullOrWhiteSpace(cameraId) ? _config.primaryCamera : cameraId.Trim();
            if (!_config.cameras.TryGetValue(key, out CameraPresetData preset))
            {
                Debug.LogWarning($"[CameraRigController] Unknown camera '{key}', falling back to 'tcam'.");
                key = "tcam";
                preset = _config.cameras["tcam"];
            }

            _activeCameraId = key;
            _activePreset = preset;
            _orbitElapsedS = 0.0f;

            ApplyExactVerticalFov(preset.verticalFovDeg);
        }

        public void ResetOrbit()
        {
            _orbitElapsedS = 0.0f;
        }

        /// <summary>
        /// Locks vertical FOV as the single source of truth (Configs/cameras.json) while keeping HDRP Physical Camera active.
        /// </summary>
        public void ApplyExactVerticalFov(float verticalFovDeg)
        {
            if (targetCamera == null)
            {
                return;
            }

            float vfov = Mathf.Clamp(verticalFovDeg, 5.0f, 120.0f);
            targetCamera.nearClipPlane = _config != null ? _config.nearClipM : 0.08f;
            targetCamera.farClipPlane = _config != null ? _config.farClipM : 2500.0f;

            if (targetCamera.usePhysicalProperties)
            {
                // focalLength = (sensorHeight / 2) / tan(vfov / 2)
                float sensorHeight = Mathf.Max(targetCamera.sensorSize.y, 1.0f);
                float focalLengthMm = (sensorHeight * 0.5f) / Mathf.Tan(vfov * 0.5f * Mathf.Deg2Rad);
                targetCamera.focalLength = focalLengthMm;
            }

            targetCamera.fieldOfView = vfov;
        }

        public void ConfigureAntiAliasing(string aaTierName)
        {
            EnsureCameraComponents();
            if (hdCameraData == null)
            {
                return;
            }

            string aa = string.IsNullOrWhiteSpace(aaTierName) ? "TAA" : aaTierName.Trim();
            if (aa.Equals("None", StringComparison.OrdinalIgnoreCase))
            {
                hdCameraData.antialiasing = HDAdditionalCameraData.AntialiasingMode.None;
            }
            else if (aa.StartsWith("SMAA", StringComparison.OrdinalIgnoreCase))
            {
                hdCameraData.antialiasing = HDAdditionalCameraData.AntialiasingMode.SubpixelMorphologicalAntiAliasing;
                hdCameraData.SMAAQuality = HDAdditionalCameraData.SMAAQualityLevel.Medium;
            }
            else if (aa.Equals("FXAA", StringComparison.OrdinalIgnoreCase))
            {
                hdCameraData.antialiasing = HDAdditionalCameraData.AntialiasingMode.FastApproximateAntialiasing;
            }
            else
            {
                hdCameraData.antialiasing = HDAdditionalCameraData.AntialiasingMode.TemporalAntialiasing;
                bool isHigh = aa.IndexOf("High", StringComparison.OrdinalIgnoreCase) >= 0;
                hdCameraData.TAAQuality = isHigh
                    ? HDAdditionalCameraData.TAAQualityLevel.High
                    : HDAdditionalCameraData.TAAQualityLevel.Medium;
                hdCameraData.taaSharpenStrength = isHigh ? 0.45f : 0.35f;
            }
        }

        public void UpdateCameraPose(float heroTrackDistM, float deltaTime, bool freezeOrbit = false)
        {
            if (_activePreset == null || _heroCarTransform == null)
            {
                return;
            }

            switch (_activePreset.mount)
            {
                case "car_local":
                case "car_local_smoothed":
                {
                    // Zero damping strictly enforced per Configs/cameras.json
                    Vector3 worldPos = _heroCarTransform.TransformPoint(_activePreset.localPositionM);
                    Quaternion worldRot = _heroCarTransform.rotation * Quaternion.Euler(_activePreset.localEulerDeg);
                    transform.SetPositionAndRotation(worldPos, worldRot);
                    break;
                }
                case "world_track_anchored":
                {
                    UpdateTracksideBroadcast(heroTrackDistM);
                    break;
                }
                case "car_orbit":
                {
                    if (!freezeOrbit)
                    {
                        _orbitElapsedS += deltaTime;
                    }

                    float azimuthDeg = _activePreset.initialAzimuthDeg + _orbitElapsedS * _activePreset.orbitSpeedDegPerS;
                    float rad = azimuthDeg * Mathf.Deg2Rad;
                    Vector3 localOrbitOffset = new Vector3(
                        Mathf.Sin(rad) * _activePreset.orbitRadiusM,
                        _activePreset.orbitHeightM,
                        Mathf.Cos(rad) * _activePreset.orbitRadiusM);

                    Vector3 worldPos = _heroCarTransform.TransformPoint(localOrbitOffset);
                    Vector3 lookTarget = _heroCarTransform.TransformPoint(_activePreset.lookTargetOffsetM);
                    transform.SetPositionAndRotation(worldPos, Quaternion.LookRotation((lookTarget - worldPos).normalized, Vector3.up));
                    break;
                }
            }
        }

        private void UpdateTracksideBroadcast(float heroTrackDistM)
        {
            if (trackSpline == null || _activePreset.anchors == null || _activePreset.anchors.Count == 0)
            {
                return;
            }

            float wrappedDist = trackSpline.WrapDistance(heroTrackDistM);
            TracksideAnchorData chosen = _activePreset.anchors[0];
            for (int i = 0; i < _activePreset.anchors.Count; i++)
            {
                TracksideAnchorData anchor = _activePreset.anchors[i];
                if (wrappedDist >= anchor.triggerStartM && wrappedDist < anchor.triggerEndM)
                {
                    chosen = anchor;
                    break;
                }
            }

            Vector3 camPos = trackSpline.EvaluateWorldPoint(chosen.trackDistM, chosen.lateralOffsetM, chosen.heightM);
            Vector3 lookTarget = _heroCarTransform.position + Vector3.up * 0.65f;
            Vector3 dir = (lookTarget - camPos).normalized;
            if (dir.sqrMagnitude < 1e-5f)
            {
                dir = Vector3.forward;
            }

            transform.SetPositionAndRotation(camPos, Quaternion.LookRotation(dir, Vector3.up));
        }
    }
}
