using System;
using UnityEngine;
using UnityEngine.Rendering.Universal;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Implements all 5 unified benchmark cameras from Configs/cameras.json:
    /// tcam, cockpit, chase, trackside, showcase.
    /// Guarantees exact vertical FOV, 0.08m / 2500m clip planes, deterministic transforms,
    /// and zero damping during automated benchmarks.
    /// </summary>
    public class CameraRigController : MonoBehaviour
    {
        private static readonly string[] CameraOrder = { "tcam", "cockpit", "chase", "trackside", "showcase" };

        [Header("References")]
        public Camera targetCamera;
        public TrackSpline trackSpline;

        private CameraConfigData m_Config;
        private string m_ActiveCameraId = "tcam";
        private CameraPresetData m_ActivePreset;
        private bool m_InteractiveHotkeysEnabled;
        private bool m_ConfigLoaded;

        public string ActiveCameraId => m_ActiveCameraId;
        public Camera TargetCamera => targetCamera;

        private void Awake()
        {
            EnsureInitialized();
        }

        private void EnsureConfigLoaded()
        {
            if (targetCamera == null)
            {
                targetCamera = Camera.main != null ? Camera.main : GetComponent<Camera>();
            }
            if (trackSpline == null)
            {
                trackSpline = FindFirstObjectByType<TrackSpline>();
            }
            if (m_Config == null)
            {
                m_Config = CameraConfigData.LoadDefaultOrFile();
            }
            m_ConfigLoaded = true;
        }

        public void EnsureInitialized()
        {
            if (!m_ConfigLoaded || m_Config == null || targetCamera == null)
            {
                EnsureConfigLoaded();
            }
            if (m_ActivePreset == null && m_Config != null)
            {
                SetCameraMode(m_Config.primary_benchmark_camera);
            }
        }

        public void SetInteractiveHotkeys(bool enabled)
        {
            m_InteractiveHotkeysEnabled = enabled;
        }

        public void SetCameraMode(string cameraId)
        {
            EnsureConfigLoaded();
            if (string.IsNullOrEmpty(cameraId))
            {
                cameraId = m_Config.primary_benchmark_camera;
            }

            if (!m_Config.cameras.TryGetValue(cameraId, out CameraPresetData preset))
            {
                Debug.LogWarning($"[CameraRigController] Unknown camera '{cameraId}', falling back to 'tcam'.");
                cameraId = "tcam";
                preset = m_Config.cameras["tcam"];
            }

            m_ActiveCameraId = cameraId.ToLowerInvariant();
            m_ActivePreset = preset;

            if (targetCamera != null)
            {
                targetCamera.nearClipPlane = m_Config.near_clip_m;
                targetCamera.farClipPlane = m_Config.far_clip_m;
                targetCamera.fieldOfView = preset.vertical_fov_deg;
                targetCamera.allowHDR = true;
                targetCamera.allowMSAA = false;

                UniversalAdditionalCameraData urpCam = targetCamera.GetUniversalAdditionalCameraData();
                if (urpCam != null)
                {
                    urpCam.renderPostProcessing = true;
                    urpCam.stopNaN = true;
                    urpCam.requiresDepthOption = CameraOverrideOption.On;
                    urpCam.requiresColorOption = CameraOverrideOption.On;
                }
            }
        }

        public void HandleInteractiveInput()
        {
            if (!m_InteractiveHotkeysEnabled) return;

            if (Input.GetKeyDown(KeyCode.Alpha1)) SetCameraMode("tcam");
            else if (Input.GetKeyDown(KeyCode.Alpha2)) SetCameraMode("cockpit");
            else if (Input.GetKeyDown(KeyCode.Alpha3)) SetCameraMode("chase");
            else if (Input.GetKeyDown(KeyCode.Alpha4)) SetCameraMode("trackside");
            else if (Input.GetKeyDown(KeyCode.Alpha5)) SetCameraMode("showcase");
            else if (Input.GetKeyDown(KeyCode.C))
            {
                int idx = Array.IndexOf(CameraOrder, m_ActiveCameraId);
                SetCameraMode(CameraOrder[(idx + 1) % CameraOrder.Length]);
            }
        }

        public void UpdateCameraTransform(FormulaCarController heroCar, float simTimeS)
        {
            EnsureInitialized();
            if (targetCamera == null || heroCar == null || m_ActivePreset == null)
            {
                return;
            }

            Transform camTr = targetCamera.transform;
            Transform carTr = heroCar.transform;

            switch (m_ActiveCameraId)
            {
                case "tcam":
                case "cockpit":
                case "chase":
                {
                    // Zero damping during benchmarks to match canonical camera pose 1:1 across engines
                    Vector3 worldPos = carTr.TransformPoint(m_ActivePreset.local_position_m);
                    Quaternion worldRot = carTr.rotation * Quaternion.Euler(m_ActivePreset.local_euler_deg);
                    camTr.SetPositionAndRotation(worldPos, worldRot);
                    break;
                }

                case "trackside":
                {
                    TracksideAnchorData anchor = SelectTracksideAnchor(heroCar.TrackDistanceM);
                    Vector3 anchorPos;
                    if (anchor != null && trackSpline != null)
                    {
                        TrackSplineSample s = trackSpline.SampleAtDistance(anchor.track_dist_m);
                        anchorPos = s.position + s.right * anchor.lateral_offset_m + Vector3.up * anchor.height_m;
                    }
                    else
                    {
                        anchorPos = carTr.TransformPoint(new Vector3(14f, 4.2f, 22f));
                    }

                    Vector3 lookTarget = carTr.position + Vector3.up * 0.65f;
                    Vector3 lookDir = (lookTarget - anchorPos).normalized;
                    camTr.SetPositionAndRotation(anchorPos, Quaternion.LookRotation(lookDir, Vector3.up));
                    break;
                }

                case "showcase":
                {
                    float azimuthDeg = m_ActivePreset.initial_azimuth_deg + m_ActivePreset.orbit_speed_deg_per_s * simTimeS;
                    float rad = azimuthDeg * Mathf.Deg2Rad;
                    Vector3 localPos = new Vector3(
                        Mathf.Sin(rad) * m_ActivePreset.orbit_radius_m,
                        m_ActivePreset.orbit_height_m,
                        Mathf.Cos(rad) * m_ActivePreset.orbit_radius_m);

                    Vector3 worldPos = carTr.TransformPoint(localPos);
                    Vector3 lookTarget = carTr.TransformPoint(m_ActivePreset.look_target_offset_m);
                    camTr.SetPositionAndRotation(worldPos, Quaternion.LookRotation((lookTarget - worldPos).normalized, Vector3.up));
                    break;
                }
            }
        }

        private TracksideAnchorData SelectTracksideAnchor(float trackDistM)
        {
            if (m_ActivePreset == null || m_ActivePreset.anchors == null || m_ActivePreset.anchors.Count == 0)
            {
                return null;
            }

            for (int i = 0; i < m_ActivePreset.anchors.Count; i++)
            {
                TracksideAnchorData a = m_ActivePreset.anchors[i];
                if (trackDistM >= a.trigger_start_m && trackDistM < a.trigger_end_m)
                {
                    return a;
                }
            }
            return m_ActivePreset.anchors[m_ActivePreset.anchors.Count - 1];
        }
    }
}
