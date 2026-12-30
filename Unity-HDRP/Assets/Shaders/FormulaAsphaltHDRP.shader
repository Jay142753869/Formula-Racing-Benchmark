Shader "FormulaBenchmark/HDRP/FormulaAsphalt"
{
    Properties
    {
        [Header(Base Tarmac PBR)]
        _BaseColor ("Base Albedo Tint", Color) = (0.28, 0.29, 0.31, 1.0)
        _BaseColorMap ("Base Color Map", 2D) = "gray" {}
        _MaskMap ("Mask Map (R:Metallic G:AO B:Detail A:Smoothness)", 2D) = "white" {}
        _NormalMap ("Micro Aggregate Normal Map", 2D) = "bump" {}
        _NormalScale ("Micro Normal Scale", Range(0.0, 2.0)) = 1.0

        [Header(Macro AntiTiling Detail)]
        _MacroTiling ("Macro World Tiling (1/m)", Float) = 0.045
        _MicroTiling ("Micro UV Tiling", Float) = 1.0
        _MacroNoiseMap ("Macro Variation Noise", 2D) = "gray" {}
        _MacroAlbedoStrength ("Macro Albedo Variation", Range(0.0, 0.5)) = 0.14
        _MacroRoughnessStrength ("Macro Roughness Variation", Range(0.0, 0.3)) = 0.08

        [Header(Vertex Color MultiLayer Masking)]
        // R = Racing line rubber deposit, G = Surface wear & braking marks
        // B = Puddle depression mask,     A = Edge grime & marbles
        _RubberColor ("Racing Line Rubber Color", Color) = (0.11, 0.115, 0.125, 1.0)
        _RubberSmoothness ("Racing Line Smoothness", Range(0.0, 1.0)) = 0.58
        _WearColor ("Braking Wear Color", Color) = (0.16, 0.165, 0.175, 1.0)
        _WearSmoothness ("Braking Wear Smoothness", Range(0.0, 1.0)) = 0.34
        _GrimeColor ("Edge Grime / Marbles Color", Color) = (0.34, 0.32, 0.29, 1.0)
        _GrimeSmoothness ("Edge Grime Smoothness", Range(0.0, 1.0)) = 0.18

        [Header(Dynamic Wetness and Puddles)]
        _LocalWetness ("Local Wetness Fallback", Range(0.0, 1.0)) = 0.0
        _LocalPuddleLevel ("Local Puddle Fallback", Range(0.0, 1.0)) = 0.0
        _UseGlobalWeather ("Use Global Weather Globals", Float) = 1.0
        _WetPorosityDarkening ("Wet Porosity Darkening", Range(0.15, 1.0)) = 0.42
        _WetSmoothnessBoost ("Wet Film Smoothness", Range(0.0, 1.0)) = 0.84
        _PuddleSmoothness ("Standing Puddle Smoothness", Range(0.8, 0.99)) = 0.965
        _PuddleEdgeSoftness ("Puddle Edge Transition", Range(0.02, 0.4)) = 0.12

        [Header(Specular AntiAliasing for 320 kmh Stability)]
        _SpecularAAVariance ("Geometric Specular AA Variance", Range(0.0, 1.0)) = 0.35
        _SpecularAAThreshold ("Geometric Specular AA Threshold", Range(0.0, 1.0)) = 0.25
        _BaseSmoothness ("Dry Base Smoothness", Range(0.0, 1.0)) = 0.28
        _AmbientReflectionScale ("Sky/Env Reflection Multiplier", Range(0.0, 2.0)) = 1.0
    }

    SubShader
    {
        Tags
        {
            "RenderPipeline" = "HDRenderPipeline"
            "RenderType" = "Opaque"
            "Queue" = "Geometry"
        }

        Pass
        {
            Name "ForwardOnly"
            Tags { "LightMode" = "ForwardOnly" }

            Cull Back
            ZWrite On
            ZTest LEqual

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile_instancing

            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/Common.hlsl"
            #include "Packages/com.unity.render-pipelines.high-definition/Runtime/ShaderLibrary/ShaderVariables.hlsl"
            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/Packing.hlsl"
            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/SpaceTransforms.hlsl"
            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/BSDF.hlsl"

            // Driven globally by HdrpEnvironmentController across weather presets
            float _GlobalWetness;
            float _GlobalPuddleLevel;
            float4 _FormulaSunDirectionWS;
            float4 _FormulaSunColorIntensity;
            float4 _FormulaAmbientColor;
            float4 _FormulaFogColorDensity;

            TEXTURE2D(_BaseColorMap);
            SAMPLER(sampler_BaseColorMap);
            TEXTURE2D(_MaskMap);
            SAMPLER(sampler_MaskMap);
            TEXTURE2D(_NormalMap);
            SAMPLER(sampler_NormalMap);
            TEXTURE2D(_MacroNoiseMap);
            SAMPLER(sampler_MacroNoiseMap);

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseColor;
                float4 _BaseColorMap_ST;
                float _NormalScale;
                float _MacroTiling;
                float _MicroTiling;
                float _MacroAlbedoStrength;
                float _MacroRoughnessStrength;
                float4 _RubberColor;
                float _RubberSmoothness;
                float4 _WearColor;
                float _WearSmoothness;
                float4 _GrimeColor;
                float _GrimeSmoothness;
                float _LocalWetness;
                float _LocalPuddleLevel;
                float _UseGlobalWeather;
                float _WetPorosityDarkening;
                float _WetSmoothnessBoost;
                float _PuddleSmoothness;
                float _PuddleEdgeSoftness;
                float _SpecularAAVariance;
                float _SpecularAAThreshold;
                float _BaseSmoothness;
                float _AmbientReflectionScale;
            CBUFFER_END

            struct Attributes
            {
                float3 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                float4 tangentOS  : TANGENT;
                float2 uv0        : TEXCOORD0;
                float4 color      : COLOR;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 positionRWS : TEXCOORD0;
                float3 worldPosAbs : TEXCOORD1;
                float3 normalWS   : TEXCOORD2;
                float4 tangentWS  : TEXCOORD3;
                float2 uv         : TEXCOORD4;
                float4 vertexCol  : TEXCOORD5;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            Varyings Vert(Attributes input)
            {
                Varyings output;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);

                float3 positionRWS = TransformObjectToWorld(input.positionOS);
                output.positionRWS = positionRWS;
                output.worldPosAbs = GetAbsolutePositionWS(positionRWS);
                output.positionCS = TransformWorldToHClip(positionRWS);

                output.normalWS = TransformObjectToWorldNormal(input.normalOS);
                float3 tangentWS = TransformObjectToWorldDir(input.tangentOS.xyz);
                output.tangentWS = float4(tangentWS, input.tangentOS.w);

                output.uv = TRANSFORM_TEX(input.uv0, _BaseColorMap) * _MicroTiling;
                output.vertexCol = input.color;
                return output;
            }

            // Screen-space derivative Geometric Specular Anti-Aliasing (Kaplanyan / HDRP style)
            // Prevents tarmac micro-normal sparkling & moire at 320 km/h grazing angles.
            float ApplyGeometricSpecularAA(float3 normalWS, float perceptualRoughness)
            {
                float3 dndu = ddx(normalWS);
                float3 dndv = ddy(normalWS);
                float variance = _SpecularAAVariance * (dot(dndu, dndu) + dot(dndv, dndv));
                float kernelRoughness2 = min(2.0 * variance, _SpecularAAThreshold);
                float roughness2 = perceptualRoughness * perceptualRoughness;
                float filteredRoughness2 = saturate(roughness2 + kernelRoughness2);
                return sqrt(filteredRoughness2);
            }

            float4 Frag(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);

                float wetness = (_UseGlobalWeather > 0.5) ? saturate(_GlobalWetness) : saturate(_LocalWetness);
                float puddleLevel = (_UseGlobalWeather > 0.5) ? saturate(_GlobalPuddleLevel) : saturate(_LocalPuddleLevel);

                // Dual-scale anti-tiling UVs (world-space macro + UV micro)
                float2 uvMicro = input.uv;
                float2 uvMacroA = input.worldPosAbs.xz * _MacroTiling;
                float2 uvMacroB = input.worldPosAbs.xz * (_MacroTiling * 0.37) + float2(0.31, 0.73);

                float4 baseSample = SAMPLE_TEXTURE2D(_BaseColorMap, sampler_BaseColorMap, uvMicro);
                float4 maskSample = SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, uvMicro);
                float macroA = SAMPLE_TEXTURE2D(_MacroNoiseMap, sampler_MacroNoiseMap, uvMacroA).r;
                float macroB = SAMPLE_TEXTURE2D(_MacroNoiseMap, sampler_MacroNoiseMap, uvMacroB).r;
                float macroNoise = lerp(macroA, macroB, 0.5);

                float3 microNormalTS = UnpackNormalScale(
                    SAMPLE_TEXTURE2D(_NormalMap, sampler_NormalMap, uvMicro),
                    _NormalScale
                );

                // Vertex color channels per Configs/coordinate_and_asset_spec.json
                float rubberMask = saturate(input.vertexCol.r);
                float wearMask   = saturate(input.vertexCol.g);
                float puddleBasin = saturate(input.vertexCol.b);
                float grimeMask  = saturate(input.vertexCol.a);

                // Base albedo with macro anti-tiling variation
                float3 albedo = baseSample.rgb * _BaseColor.rgb;
                albedo *= (1.0 + (macroNoise - 0.5) * 2.0 * _MacroAlbedoStrength);

                float ao = maskSample.g;
                float smoothness = saturate(maskSample.a * _BaseSmoothness + (macroNoise - 0.5) * _MacroRoughnessStrength);

                // Layer 1: Racing line rubber deposit (R)
                albedo = lerp(albedo, _RubberColor.rgb, rubberMask * 0.78);
                smoothness = lerp(smoothness, _RubberSmoothness, rubberMask * 0.75);

                // Layer 2: Surface wear & braking skidmarks (G)
                albedo = lerp(albedo, _WearColor.rgb, wearMask * 0.65);
                smoothness = lerp(smoothness, _WearSmoothness, wearMask * 0.5);

                // Layer 3: Edge grime & tire marbles (A)
                albedo = lerp(albedo, _GrimeColor.rgb, grimeMask * 0.72);
                smoothness = lerp(smoothness, _GrimeSmoothness, grimeMask * 0.65);

                // Dynamic wetness porosity darkening & water film sheen
                float wetEffective = saturate(wetness * (1.0 - grimeMask * 0.35));
                albedo *= lerp(1.0, _WetPorosityDarkening, wetEffective);
                smoothness = lerp(smoothness, max(smoothness, _WetSmoothnessBoost), wetEffective);

                // Standing puddles in vertex-B basins modulated by macro height variation
                float basinHeight = saturate(puddleBasin + (macroNoise - 0.5) * 0.25);
                float puddleThreshold = 1.0 - puddleLevel;
                float puddleMask = smoothstep(puddleThreshold - _PuddleEdgeSoftness, puddleThreshold + _PuddleEdgeSoftness, basinHeight)
                                 * step(0.001, puddleLevel);

                albedo *= lerp(1.0, 0.72, puddleMask);
                smoothness = lerp(smoothness, _PuddleSmoothness, puddleMask);

                // World-space TBN & flat standing-water normal damping inside puddles
                float3 N_geom = normalize(input.normalWS);
                float3 T = normalize(input.tangentWS.xyz);
                float3 B = normalize(cross(N_geom, T) * input.tangentWS.w);
                float3x3 TBN = float3x3(T, B, N_geom);
                float3 N_microWS = normalize(mul(microNormalTS, TBN));

                // Flatten micro-aggregate normal progressively in wet film and completely in puddles
                float normalFlatten = saturate(wetEffective * 0.35 + puddleMask * 0.96);
                float3 N = normalize(lerp(N_microWS, N_geom, normalFlatten));

                // Apply Geometric Specular AA
                float perceptualRoughness = clamp(1.0 - smoothness, 0.03, 0.98);
                perceptualRoughness = ApplyGeometricSpecularAA(N, perceptualRoughness);
                float roughness = max(perceptualRoughness * perceptualRoughness, 0.002);

                // Camera-relative view direction
                float3 V = GetWorldSpaceNormalizeViewDir(input.positionRWS);
                float NdotV = max(dot(N, V), 1e-4);

                // Dielectric F0 (asphalt 0.04 -> water puddle 0.02)
                float3 F0 = lerp(float3(0.04, 0.04, 0.04), float3(0.02, 0.02, 0.02), puddleMask);

                // Primary directional sun lighting (driven by HdrpEnvironmentController)
                float3 L = normalize(_FormulaSunDirectionWS.xyz);
                float3 sunRadiance = _FormulaSunColorIntensity.rgb * _FormulaSunColorIntensity.w;
                float NdotL = saturate(dot(N, L));

                float3 H = normalize(L + V);
                float NdotH = saturate(dot(N, H));
                float LdotH = saturate(dot(L, H));

                // Energy-conserving GGX microfacet specular + Lambert diffuse
                float D = D_GGX(NdotH, roughness);
                float Vis = V_SmithJointGGX(NdotL, NdotV, roughness);
                float3 F = F_Schlick(F0, LdotH);
                float3 specBRDF = D * Vis * F;
                float3 diffBRDF = (1.0 - F) * albedo * INV_PI;

                float3 directLighting = (diffBRDF + specBRDF) * sunRadiance * NdotL;

                // Ambient hemisphere diffuse + roughness-energy-conserving grazing sky reflection
                // (prevents dry charcoal tarmac from glowing icy-blue while preserving wet puddle reflections)
                float3 ambientCol = _FormulaAmbientColor.rgb;
                float3 indirectDiffuse = albedo * ambientCol * ao * (0.35 + 0.45 * saturate(N.y * 0.5 + 0.5));
                float3 F_env = F_Schlick(F0, NdotV);
                float smoothSpecWeight = smoothness * smoothness;
                float3 neutralSkySpec = lerp(dot(ambientCol, float3(0.299, 0.587, 0.114)).xxx, ambientCol, 0.35 + 0.45 * puddleMask);
                float3 indirectSpec = neutralSkySpec * F_env * smoothSpecWeight * _AmbientReflectionScale * (0.45 + wetEffective * 0.65 + puddleMask * 1.35);

                float3 color = directLighting + indirectDiffuse + indirectSpec;

                // Exponential distance fog consistent with weather_presets.json
                float viewDist = length(input.positionRWS);
                float fogDensity = max(_FormulaFogColorDensity.w, 0.0);
                float fogFactor = saturate(1.0 - exp(-viewDist * fogDensity));
                color = lerp(color, _FormulaFogColorDensity.rgb, fogFactor);

                return float4(max(color, 0.0), 1.0);
            }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }

            Cull Back
            ZWrite On
            ColorMask 0

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex VertDepth
            #pragma fragment FragDepth
            #pragma multi_compile_instancing

            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/Common.hlsl"
            #include "Packages/com.unity.render-pipelines.high-definition/Runtime/ShaderLibrary/ShaderVariables.hlsl"
            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/SpaceTransforms.hlsl"

            struct Attributes
            {
                float3 positionOS : POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            Varyings VertDepth(Attributes input)
            {
                Varyings output;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                output.positionCS = TransformObjectToHClip(input.positionOS);
                return output;
            }

            void FragDepth(Varyings input)
            {
            }
            ENDHLSL
        }

        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode" = "ShadowCaster" }

            Cull Back
            ZWrite On
            ColorMask 0

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex VertShadow
            #pragma fragment FragShadow
            #pragma multi_compile_instancing

            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/Common.hlsl"
            #include "Packages/com.unity.render-pipelines.high-definition/Runtime/ShaderLibrary/ShaderVariables.hlsl"
            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/SpaceTransforms.hlsl"

            struct Attributes
            {
                float3 positionOS : POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            Varyings VertShadow(Attributes input)
            {
                Varyings output;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                output.positionCS = TransformObjectToHClip(input.positionOS);
                return output;
            }

            void FragShadow(Varyings input)
            {
            }
            ENDHLSL
        }
    }

    FallBack "HDRP/Lit"
}
