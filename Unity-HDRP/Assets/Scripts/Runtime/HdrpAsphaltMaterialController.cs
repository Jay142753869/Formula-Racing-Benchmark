using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering.HighDefinition;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Synchronizes HDRP asphalt materials (HDRP/LayeredLit, HDRP/Lit, and FormulaAsphaltHDRP)
    /// plus localized HDRP/Decal skidmark and puddle DecalProjectors with global weather wetness/puddles
    /// and enforces Geometric Specular AA to prevent moire shimmering at 320 km/h.
    /// </summary>
    public sealed class HdrpAsphaltMaterialController : MonoBehaviour
    {
        [Header("Asphalt Materials")]
        public List<Material> asphaltMaterials = new List<Material>();

        [Header("Localized HDRP Decals")]
        public List<DecalProjector> puddleDecals = new List<DecalProjector>();
        public List<DecalProjector> skidmarkDecals = new List<DecalProjector>();

        private static readonly int GlobalWetnessId = Shader.PropertyToID("_GlobalWetness");
        private static readonly int GlobalPuddleLevelId = Shader.PropertyToID("_GlobalPuddleLevel");
        private static readonly int BaseColorId = Shader.PropertyToID("_BaseColor");
        private static readonly int BaseColor0Id = Shader.PropertyToID("_BaseColor0");
        private static readonly int BaseColor1Id = Shader.PropertyToID("_BaseColor1");
        private static readonly int BaseColor3Id = Shader.PropertyToID("_BaseColor3");
        private static readonly int SmoothnessId = Shader.PropertyToID("_Smoothness");
        private static readonly int Smoothness0Id = Shader.PropertyToID("_Smoothness0");
        private static readonly int Smoothness1Id = Shader.PropertyToID("_Smoothness1");
        private static readonly int Smoothness3Id = Shader.PropertyToID("_Smoothness3");
        private static readonly int SmoothnessRemapMaxId = Shader.PropertyToID("_SmoothnessRemapMax");
        private static readonly int SmoothnessRemapMax0Id = Shader.PropertyToID("_SmoothnessRemapMax0");
        private static readonly int SmoothnessRemapMax3Id = Shader.PropertyToID("_SmoothnessRemapMax3");
        private static readonly int CoatMaskId = Shader.PropertyToID("_CoatMask");
        private static readonly int EnableSpecularAAId = Shader.PropertyToID("_EnableGeometricSpecularAA");
        private static readonly int SpecularAAVarianceId = Shader.PropertyToID("_SpecularAAScreenSpaceVariance");
        private static readonly int SpecularAAThresholdId = Shader.PropertyToID("_SpecularAAThreshold");

        private readonly Color _dryAsphaltTint = new Color(0.32f, 0.33f, 0.35f, 1.0f);
        private readonly Color _wetAsphaltTint = new Color(0.13f, 0.14f, 0.16f, 1.0f);
        private readonly Color _dryRubberTint = new Color(0.14f, 0.145f, 0.155f, 1.0f);
        private readonly Color _wetRubberTint = new Color(0.06f, 0.065f, 0.075f, 1.0f);

        private float _currentWetness;
        private float _currentPuddleLevel;

        public float CurrentWetness => _currentWetness;
        public float CurrentPuddleLevel => _currentPuddleLevel;

        public void DiscoverSceneAsphaltAndDecals()
        {
            if (asphaltMaterials.Count == 0)
            {
                var unique = new HashSet<Material>();
                var renderers = FindObjectsByType<Renderer>(FindObjectsInactive.Include, FindObjectsSortMode.None);
                for (int i = 0; i < renderers.Length; i++)
                {
                    Material[] mats = renderers[i].sharedMaterials;
                    for (int m = 0; m < mats.Length; m++)
                    {
                        if (mats[m] != null &&
                            (mats[m].name.Contains("MAT_Asphalt") ||
                             mats[m].shader.name.Contains("FormulaAsphalt")))
                        {
                            unique.Add(mats[m]);
                        }
                    }
                }

                asphaltMaterials.AddRange(unique);
            }

            if (puddleDecals.Count == 0 && skidmarkDecals.Count == 0)
            {
                var projectors = FindObjectsByType<DecalProjector>(FindObjectsInactive.Include, FindObjectsSortMode.None);
                for (int i = 0; i < projectors.Length; i++)
                {
                    string n = projectors[i].name;
                    if (n.IndexOf("Puddle", System.StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        puddleDecals.Add(projectors[i]);
                    }
                    else if (n.IndexOf("Skid", System.StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        skidmarkDecals.Add(projectors[i]);
                    }
                }
            }
        }

        public void ApplyWetnessAndPuddles(float wetness, float puddleLevel)
        {
            _currentWetness = Mathf.Clamp01(wetness);
            _currentPuddleLevel = Mathf.Clamp01(puddleLevel);

            Shader.SetGlobalFloat(GlobalWetnessId, _currentWetness);
            Shader.SetGlobalFloat(GlobalPuddleLevelId, _currentPuddleLevel);

            DiscoverSceneAsphaltAndDecals();

            Color asphaltColor = Color.Lerp(_dryAsphaltTint, _wetAsphaltTint, _currentWetness);
            Color rubberColor = Color.Lerp(_dryRubberTint, _wetRubberTint, _currentWetness);
            float baseSmooth = Mathf.Lerp(0.28f, 0.84f, _currentWetness);
            float rubberSmooth = Mathf.Lerp(0.52f, 0.90f, _currentWetness);
            float puddleSmooth = Mathf.Lerp(0.32f, 0.97f, Mathf.Max(_currentWetness * 0.7f, _currentPuddleLevel));

            for (int i = 0; i < asphaltMaterials.Count; i++)
            {
                Material mat = asphaltMaterials[i];
                if (mat == null)
                {
                    continue;
                }

                string shaderName = mat.shader != null ? mat.shader.name : string.Empty;

                // Ensure HDRP Geometric Specular AA stays enabled to suppress 320 km/h tarmac shimmer
                if (mat.HasProperty(EnableSpecularAAId))
                {
                    mat.SetFloat(EnableSpecularAAId, 1.0f);
                }
                if (mat.HasProperty(SpecularAAVarianceId))
                {
                    mat.SetFloat(SpecularAAVarianceId, 0.35f);
                }
                if (mat.HasProperty(SpecularAAThresholdId))
                {
                    mat.SetFloat(SpecularAAThresholdId, 0.25f);
                }

                if (shaderName.Contains("LayeredLit"))
                {
                    // Layer 0 = Base Asphalt, Layer 1 = Racing Line Rubber (Vertex R), Layer 3 = Puddle Basins (Vertex B)
                    if (mat.HasProperty(BaseColor0Id)) mat.SetColor(BaseColor0Id, asphaltColor);
                    if (mat.HasProperty(BaseColor1Id)) mat.SetColor(BaseColor1Id, rubberColor);
                    if (mat.HasProperty(BaseColor3Id)) mat.SetColor(BaseColor3Id, Color.Lerp(asphaltColor, _wetAsphaltTint * 0.75f, _currentPuddleLevel));

                    if (mat.HasProperty(Smoothness0Id)) mat.SetFloat(Smoothness0Id, baseSmooth);
                    if (mat.HasProperty(Smoothness1Id)) mat.SetFloat(Smoothness1Id, rubberSmooth);
                    if (mat.HasProperty(Smoothness3Id)) mat.SetFloat(Smoothness3Id, puddleSmooth);
                    if (mat.HasProperty(SmoothnessRemapMax0Id)) mat.SetFloat(SmoothnessRemapMax0Id, baseSmooth);
                    if (mat.HasProperty(SmoothnessRemapMax3Id)) mat.SetFloat(SmoothnessRemapMax3Id, puddleSmooth);

                    HDMaterial.ValidateMaterial(mat);
                }
                else if (shaderName.Contains("HDRP/Lit"))
                {
                    if (mat.HasProperty(BaseColorId)) mat.SetColor(BaseColorId, asphaltColor);
                    if (mat.HasProperty(SmoothnessId)) mat.SetFloat(SmoothnessId, baseSmooth);
                    if (mat.HasProperty(SmoothnessRemapMaxId)) mat.SetFloat(SmoothnessRemapMaxId, baseSmooth);
                    if (mat.HasProperty(CoatMaskId))
                    {
                        float waterFilmCoat = Mathf.Clamp01(_currentWetness * 0.65f + _currentPuddleLevel * 0.35f);
                        mat.SetFloat(CoatMaskId, waterFilmCoat);
                        if (waterFilmCoat > 0.05f) mat.EnableKeyword("_MATERIAL_FEATURE_CLEAR_COAT");
                        else mat.DisableKeyword("_MATERIAL_FEATURE_CLEAR_COAT");
                    }

                    HDMaterial.ValidateMaterial(mat);
                }
            }

            // Modulate HDRP puddle decals cleanly with weather puddle_level
            bool puddlesVisible = _currentPuddleLevel > 0.02f;
            for (int i = 0; i < puddleDecals.Count; i++)
            {
                DecalProjector dp = puddleDecals[i];
                if (dp == null) continue;
                dp.enabled = puddlesVisible;
                dp.fadeFactor = _currentPuddleLevel;
            }

            // Skidmarks stay visible across all weathers, slightly attenuated under deep standing water
            float skidFade = Mathf.Lerp(0.88f, 0.55f, _currentPuddleLevel);
            for (int i = 0; i < skidmarkDecals.Count; i++)
            {
                DecalProjector dp = skidmarkDecals[i];
                if (dp == null) continue;
                dp.fadeFactor = skidFade;
            }
        }
    }
}
