using UnityEngine;
using UnityEngine.Rendering.HighDefinition;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Independent wing-mirror RenderTexture controller with tier-driven resolution (256/384/512)
    /// and independent refresh rate (20/30/60 Hz) per Configs/quality_tiers.json.
    /// Strips expensive HDRP passes (SSR/SSGI/SSAO/Volumetrics/VolumetricClouds/ContactShadows/Postprocess)
    /// on secondary mirror cameras via HDAdditionalCameraData custom FrameSettings.
    /// </summary>
    public sealed class AdaptiveMirrorController : MonoBehaviour
    {
        // Keep capture off until a dedicated experiment matches targets and lens bindings.
        private static readonly bool MirrorExperimentEnabled = false;

        [Header("Mirror Render Settings")]
        public int resolution = 384;
        public int refreshRateHz = 30;
        public float mirrorFarClipM = 280.0f;
        public float mirrorFovDeg = 42.0f;

        [Header("Mirror Surface Materials")]
        public Material leftMirrorMaterial;
        public Material rightMirrorMaterial;

        private Camera _leftMirrorCam;
        private Camera _rightMirrorCam;
        private RenderTexture _leftRt;
        private RenderTexture _rightRt;
        private Transform _leftMount;
        private Transform _rightMount;

        private float _accumulatedTime;
        private bool _mirrorsActive;

        private static readonly int UnlitColorMapId = Shader.PropertyToID("_UnlitColorMap");
        private static readonly int BaseColorMapId = Shader.PropertyToID("_BaseColorMap");

        public void ConfigureTier(int targetResolution, int targetRefreshHz)
        {
            if (!MirrorExperimentEnabled) return;
            int clampedRes = Mathf.Clamp(targetResolution, 128, 1024);
            int clampedHz = Mathf.Clamp(targetRefreshHz, 10, 120);

            bool resChanged = (clampedRes != resolution) || _leftRt == null || _rightRt == null;
            resolution = clampedRes;
            refreshRateHz = clampedHz;

            if (resChanged)
            {
                RebuildRenderTextures();
            }
        }

        public void BindToHeroCar(FormulaCarController heroCar)
        {
            if (!MirrorExperimentEnabled) return;
            if (heroCar == null)
            {
                _leftMount = null;
                _rightMount = null;
                return;
            }

            _leftMount = heroCar.mirrorLeftMount != null ? heroCar.mirrorLeftMount : heroCar.transform;
            _rightMount = heroCar.mirrorRightMount != null ? heroCar.mirrorRightMount : heroCar.transform;

            EnsureMirrorCameras();
            RebuildRenderTextures();
        }

        public void SetMirrorsActiveForCamera(string activeCameraId)
        {
            if (!MirrorExperimentEnabled) return;
            // Mirrors are only visible from onboard cockpit & T-Cam viewpoints
            _mirrorsActive = activeCameraId == "cockpit" || activeCameraId == "tcam";
        }

        public void TickMirrors(float deltaTime)
        {
            if (!MirrorExperimentEnabled) return;
            if (!_mirrorsActive || _leftMount == null || _rightMount == null)
            {
                return;
            }

            EnsureMirrorCameras();
            if (_leftRt == null || _rightRt == null)
            {
                RebuildRenderTextures();
            }

            float interval = 1.0f / Mathf.Max(refreshRateHz, 1);
            _accumulatedTime += deltaTime;
            if (_accumulatedTime < interval)
            {
                return;
            }

            _accumulatedTime %= interval;
            RenderSingleMirror(_leftMirrorCam, _leftMount, new Vector3(-0.66f, 0.58f, 0.52f), 168.0f);
            RenderSingleMirror(_rightMirrorCam, _rightMount, new Vector3(0.66f, 0.58f, 0.52f), -168.0f);
        }

        private void RenderSingleMirror(Camera cam, Transform mount, Vector3 fallbackLocalOffset, float fallbackYaw)
        {
            if (cam == null || mount == null)
            {
                return;
            }

            if (mount.name.Contains("Mirror"))
            {
                cam.transform.SetPositionAndRotation(mount.position, mount.rotation);
            }
            else
            {
                Vector3 pos = mount.TransformPoint(fallbackLocalOffset);
                Quaternion rot = mount.rotation * Quaternion.Euler(2.0f, fallbackYaw, 0.0f);
                cam.transform.SetPositionAndRotation(pos, rot);
            }

            cam.Render();
        }

        private void EnsureMirrorCameras()
        {
            if (_leftMirrorCam == null)
            {
                _leftMirrorCam = CreateOptimizedMirrorCamera("HDRP_MirrorCam_Left");
            }

            if (_rightMirrorCam == null)
            {
                _rightMirrorCam = CreateOptimizedMirrorCamera("HDRP_MirrorCam_Right");
            }
        }

        private Camera CreateOptimizedMirrorCamera(string camName)
        {
            var go = new GameObject(camName);
            go.transform.SetParent(transform, false);

            var cam = go.AddComponent<Camera>();
            cam.enabled = false; // Manual cadence rendering via cam.Render()
            cam.fieldOfView = mirrorFovDeg;
            cam.nearClipPlane = 0.15f;
            cam.farClipPlane = mirrorFarClipM;
            cam.allowDynamicResolution = false;

            int mirrorHiddenLayer = LayerMask.NameToLayer("MirrorHidden");
            if (mirrorHiddenLayer >= 0)
            {
                cam.cullingMask = ~(1 << mirrorHiddenLayer);
            }

            var hdCam = go.AddComponent<HDAdditionalCameraData>();
            hdCam.antialiasing = HDAdditionalCameraData.AntialiasingMode.None;
            hdCam.allowDynamicResolution = false;
            hdCam.customRenderingSettings = true;

            // Strip heavy HDRP passes from rear-view mirrors for AAA racing efficiency
            var fs = hdCam.renderingPathCustomFrameSettings;
            var mask = hdCam.renderingPathCustomFrameSettingsOverrideMask;

            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.SSR);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.SSGI);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.SSAO);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.Volumetrics);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.VolumetricClouds);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.ContactShadows);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.PlanarProbe);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.MotionVectors);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.Postprocess);
            DisableFrameSetting(ref fs, ref mask, FrameSettingsField.RayTracing);

            hdCam.renderingPathCustomFrameSettings = fs;
            hdCam.renderingPathCustomFrameSettingsOverrideMask = mask;
            return cam;
        }

        private static void DisableFrameSetting(
            ref FrameSettings fs,
            ref FrameSettingsOverrideMask mask,
            FrameSettingsField field)
        {
            mask.mask[(uint)field] = true;
            fs.SetEnabled(field, false);
        }

        private void RebuildRenderTextures()
        {
            ReleaseRenderTextures();

            _leftRt = CreateMirrorRt("RT_MirrorLeft", resolution);
            _rightRt = CreateMirrorRt("RT_MirrorRight", resolution);

            if (_leftMirrorCam != null) _leftMirrorCam.targetTexture = _leftRt;
            if (_rightMirrorCam != null) _rightMirrorCam.targetTexture = _rightRt;

            BindTextureToMaterial(leftMirrorMaterial, _leftRt);
            BindTextureToMaterial(rightMirrorMaterial, _rightRt);
        }

        private static RenderTexture CreateMirrorRt(string name, int size)
        {
            var rt = new RenderTexture(size, size, 16, RenderTextureFormat.DefaultHDR)
            {
                name = name,
                antiAliasing = 1,
                useMipMap = false,
                autoGenerateMips = false,
                filterMode = FilterMode.Bilinear
            };
            rt.Create();
            return rt;
        }

        private static void BindTextureToMaterial(Material mat, RenderTexture rt)
        {
            if (mat == null || rt == null)
            {
                return;
            }

            if (mat.HasProperty(UnlitColorMapId))
            {
                mat.SetTexture(UnlitColorMapId, rt);
            }
            else if (mat.HasProperty(BaseColorMapId))
            {
                mat.SetTexture(BaseColorMapId, rt);
            }
        }

        private void ReleaseRenderTextures()
        {
            if (_leftMirrorCam != null) _leftMirrorCam.targetTexture = null;
            if (_rightMirrorCam != null) _rightMirrorCam.targetTexture = null;

            if (_leftRt != null)
            {
                _leftRt.Release();
                Destroy(_leftRt);
                _leftRt = null;
            }

            if (_rightRt != null)
            {
                _rightRt.Release();
                Destroy(_rightRt);
                _rightRt = null;
            }
        }

        private void OnDestroy()
        {
            ReleaseRenderTextures();
        }
    }
}
