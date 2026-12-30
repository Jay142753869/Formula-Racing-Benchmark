using System;
using System.Collections.Generic;
using UnityEditor.Build;
using UnityEditor.Rendering;
using UnityEngine;
using UnityEngine.Rendering;

namespace FormulaBenchmark.URP.Editor
{
    /// <summary>
    /// Prunes strictly unused shader_feature_local and multi_compile permutations on
    /// Universal Render Pipeline/Lit, keeping ONLY the exact 5 mutually-exclusive material
    /// feature combos actually used across all 23 URP/Lit scene materials:
    ///   (none), _NORMALMAP, _EMISSION, _ALPHATEST_ON, _SURFACE_TYPE_TRANSPARENT
    /// along with active runtime URP 17 features (Forward+, CSM + Medium soft shadows,
    /// night spot lights, SSAO, reflection probes, FOG_EXP2, BRG/Instancing, USE_LEGACY_LIGHTMAPS,
    /// and EVALUATE_SH_*).
    /// Reduces ForwardLit fragment variants from ~5.3M -> ~80-160 so 16 GiB RAM builds finish fast.
    /// </summary>
    public sealed class UrpShaderVariantStripper : IPreprocessShaders
    {
        public int callbackOrder => 1000;

        private static readonly string[] UnusedLitKeywords =
        {
            // Strictly unused material shader_feature_local keywords
            "_PARALLAXMAP",
            "_DETAIL_MULX2",
            "_DETAIL_SCALED",
            "_SPECULAR_SETUP",
            "_SPECULARHIGHLIGHTS_OFF",
            "_ENVIRONMENTREFLECTIONS_OFF",
            "_RECEIVE_SHADOWS_OFF",
            "_ALPHAPREMULTIPLY_ON",
            "_ALPHAMODULATE_ON",
            "_SMOOTHNESS_TEXTURE_ALBEDO_CHANNEL_A",
            "_METALLICSPECGLOSSMAP",
            "_OCCLUSIONMAP",
            // Strictly unused URP pipeline multi_compile keywords in this scene
            // (NEVER strip USE_LEGACY_LIGHTMAPS or EVALUATE_SH_*!)
            "_LIGHT_COOKIES",
            "_LIGHT_LAYERS",
            "_DBUFFER_MRT1",
            "_DBUFFER_MRT2",
            "_DBUFFER_MRT3",
            "_MAIN_LIGHT_SHADOWS_SCREEN",
            "_ADDITIONAL_LIGHTS_VERTEX",
            "_SHADOWS_SOFT_LOW",
            "_SHADOWS_SOFT_HIGH",
            "LIGHTMAP_ON",
            "DIRLIGHTMAP_COMBINED",
            "LIGHTMAP_SHADOW_MIXING",
            "SHADOWS_SHADOWMASK",
            "DYNAMICLIGHTMAP_ON",
            "PROBE_VOLUMES_L1",
            "PROBE_VOLUMES_L2",
            "LOD_FADE_CROSSFADE",
            "DEBUG_DISPLAY",
            "FOG_LINEAR",
            "FOG_EXP"
        };

        // At most ONE of these 4 material features is enabled on any URP/Lit material in this project
        private static readonly string[] ExclusiveMaterialFeatures =
        {
            "_NORMALMAP",
            "_EMISSION",
            "_ALPHATEST_ON",
            "_SURFACE_TYPE_TRANSPARENT"
        };

        public void OnProcessShader(Shader shader, ShaderSnippetData snippet, IList<ShaderCompilerData> data)
        {
            if (shader == null || data == null || data.Count == 0)
            {
                return;
            }

            string shaderName = shader.name;
            if (!string.Equals(shaderName, "Universal Render Pipeline/Lit", StringComparison.Ordinal))
            {
                return;
            }

            int beforeCount = data.Count;
            var localStrip = new List<LocalKeyword>(UnusedLitKeywords.Length);
            for (int k = 0; k < UnusedLitKeywords.Length; k++)
            {
                LocalKeyword lkw = shader.keywordSpace.FindKeyword(UnusedLitKeywords[k]);
                if (lkw.isValid)
                {
                    localStrip.Add(lkw);
                }
            }

            var exclusiveList = new List<LocalKeyword>(ExclusiveMaterialFeatures.Length);
            for (int k = 0; k < ExclusiveMaterialFeatures.Length; k++)
            {
                LocalKeyword lkw = shader.keywordSpace.FindKeyword(ExclusiveMaterialFeatures[k]);
                if (lkw.isValid)
                {
                    exclusiveList.Add(lkw);
                }
            }

            var kept = new List<ShaderCompilerData>(Math.Min(beforeCount, 1024));
            int localCount = localStrip.Count;
            int exclCount = exclusiveList.Count;

            for (int i = 0; i < beforeCount; i++)
            {
                ShaderKeywordSet kwSet = data[i].shaderKeywordSet;
                bool strip = false;
                for (int k = 0; k < localCount; k++)
                {
                    if (kwSet.IsEnabled(localStrip[k]))
                    {
                        strip = true;
                        break;
                    }
                }

                if (!strip && exclCount > 1)
                {
                    int activeExcl = 0;
                    for (int k = 0; k < exclCount; k++)
                    {
                        if (kwSet.IsEnabled(exclusiveList[k]))
                        {
                            activeExcl++;
                            if (activeExcl > 1)
                            {
                                strip = true;
                                break;
                            }
                        }
                    }
                }

                if (!strip)
                {
                    kept.Add(data[i]);
                }
            }

            // Hard safety guard: never wipe a pass down to 0 variants
            if (kept.Count == 0 && beforeCount > 0)
            {
                Debug.LogWarning($"[UrpShaderVariantStripper] Guard prevented stripping {shaderName} pass '{snippet.passName}' ({snippet.shaderType}) from {beforeCount} -> 0; keeping original variants.");
                return;
            }

            if (kept.Count < beforeCount)
            {
                for (int i = 0; i < kept.Count; i++)
                {
                    data[i] = kept[i];
                }

                if (data is List<ShaderCompilerData> list)
                {
                    list.RemoveRange(kept.Count, list.Count - kept.Count);
                }
                else
                {
                    for (int i = data.Count - 1; i >= kept.Count; i--)
                    {
                        data.RemoveAt(i);
                    }
                }
            }

            Debug.Log($"[UrpShaderVariantStripper] {shaderName} pass '{snippet.passName}' ({snippet.shaderType}): {beforeCount} -> {data.Count} variants");
        }
    }
}
