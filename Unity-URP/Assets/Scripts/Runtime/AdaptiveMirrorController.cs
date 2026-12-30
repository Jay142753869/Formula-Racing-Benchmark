using UnityEngine;
using UnityEngine.Rendering.Universal;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Manages an independent rear-view mirror RenderTexture with quality-tier configurable
    /// resolution (256 / 384 / 512) and throttled refresh rate (20 / 30 / 60 Hz).
    /// Disables heavy post-processing and shadow passes on the mirror camera and pauses
    /// rendering when mirrors are not visible (trackside / showcase views).
    /// </summary>
    public class AdaptiveMirrorController : MonoBehaviour
    {
        // Keep capture off until a dedicated experiment matches targets and lens bindings.
        private static readonly bool MirrorExperimentEnabled = false;

        [Header("Mirror Camera & Mounting")]
        public Camera mirrorCamera;
        public Vector3 mountLocalPosition = new Vector3(0f, 0.84f, -0.18f);
        public Vector3 mountLocalEuler = new Vector3(2.0f, 180.0f, 0.0f);
        public float mirrorFovDeg = 34.0f;
        public float mirrorFarClipM = 220.0f;

        [Header("Mirror Target Material (Optional)")]
        public Material mirrorDisplayMaterial;

        private RenderTexture m_MirrorRT;
        private int m_Resolution = 384;
        private int m_RefreshHz = 30;
        private float m_AccumulatorS;
        private int m_RenderedFrames;

        public int CurrentResolution => MirrorExperimentEnabled ? m_Resolution : 0;
        public int CurrentRefreshHz => MirrorExperimentEnabled ? m_RefreshHz : 0;
        public RenderTexture MirrorRenderTexture => m_MirrorRT;
        public int TotalMirrorRenders => m_RenderedFrames;

        private void Awake()
        {
            if (!MirrorExperimentEnabled) return;
            EnsureMirrorCamera();
            Configure(m_Resolution, m_RefreshHz);
        }

        private void OnDestroy()
        {
            ReleaseRenderTexture();
        }

        public void Configure(int resolution, int refreshHz)
        {
            if (!MirrorExperimentEnabled) return;
            int clampedRes = Mathf.Clamp(resolution, 128, 1024);
            m_RefreshHz = Mathf.Clamp(refreshHz, 10, 120);

            EnsureMirrorCamera();

            if (m_MirrorRT == null || m_Resolution != clampedRes)
            {
                m_Resolution = clampedRes;
                ReleaseRenderTexture();

                m_MirrorRT = new RenderTexture(m_Resolution, Mathf.Max(64, m_Resolution / 2), 16, RenderTextureFormat.DefaultHDR)
                {
                    name = $"RT_FormulaRearMirror_{m_Resolution}",
                    filterMode = FilterMode.Bilinear,
                    useMipMap = false,
                    autoGenerateMips = false,
                    antiAliasing = 1
                };
                m_MirrorRT.Create();

                if (mirrorCamera != null)
                {
                    mirrorCamera.targetTexture = m_MirrorRT;
                }

                if (mirrorDisplayMaterial != null)
                {
                    mirrorDisplayMaterial.SetTexture("_BaseMap", m_MirrorRT);
                }
            }
        }

        public void TickMirror(FormulaCarController heroCar, string activeCameraId, float dt)
        {
            if (!MirrorExperimentEnabled) return;
            if (mirrorCamera == null || m_MirrorRT == null || heroCar == null)
            {
                return;
            }

            // Only render rear-view mirrors when onboard (cockpit or tcam)
            bool mirrorsVisible = string.Equals(activeCameraId, "cockpit", System.StringComparison.OrdinalIgnoreCase)
                                  || string.Equals(activeCameraId, "tcam", System.StringComparison.OrdinalIgnoreCase);
            if (!mirrorsVisible)
            {
                return;
            }

            m_AccumulatorS += dt;
            float intervalS = 1.0f / Mathf.Max(1, m_RefreshHz);
            if (m_AccumulatorS < intervalS)
            {
                return;
            }

            m_AccumulatorS %= intervalS;

            Transform carTr = heroCar.transform;
            mirrorCamera.transform.SetPositionAndRotation(
                carTr.TransformPoint(mountLocalPosition),
                carTr.rotation * Quaternion.Euler(mountLocalEuler));

            mirrorCamera.Render();
            m_RenderedFrames++;
        }

        private void EnsureMirrorCamera()
        {
            if (mirrorCamera == null)
            {
                var go = new GameObject("RearViewMirrorCamera");
                go.transform.SetParent(transform, false);
                mirrorCamera = go.AddComponent<Camera>();
            }

            // Manual throttled rendering only — disable automatic per-frame Unity rendering
            mirrorCamera.enabled = false;
            mirrorCamera.fieldOfView = mirrorFovDeg;
            mirrorCamera.nearClipPlane = 0.25f;
            mirrorCamera.farClipPlane = mirrorFarClipM;
            mirrorCamera.allowHDR = true;
            mirrorCamera.allowMSAA = false;
            mirrorCamera.depth = -10;

            int mirrorHiddenLayer = LayerMask.NameToLayer("MirrorHidden");
            if (mirrorHiddenLayer >= 0)
            {
                mirrorCamera.cullingMask &= ~(1 << mirrorHiddenLayer);
            }

            UniversalAdditionalCameraData urpCam = mirrorCamera.GetUniversalAdditionalCameraData();
            if (urpCam != null)
            {
                urpCam.renderPostProcessing = false;
                urpCam.renderShadows = false;
                urpCam.antialiasing = AntialiasingMode.None;
                urpCam.requiresDepthOption = CameraOverrideOption.Off;
                urpCam.requiresColorOption = CameraOverrideOption.Off;
            }
        }

        private void ReleaseRenderTexture()
        {
            if (mirrorCamera != null)
            {
                mirrorCamera.targetTexture = null;
            }
            if (m_MirrorRT != null)
            {
                m_MirrorRT.Release();
                Destroy(m_MirrorRT);
                m_MirrorRT = null;
            }
        }
    }
}
