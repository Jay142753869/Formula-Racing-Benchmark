Shader "FormulaBenchmark/CarPaintURP"
{
    Properties
    {
        [Header(Team Livery Colors)]
        _BaseColor ("Primary Livery Color", Color) = (0.78, 0.08, 0.11, 1.0)
        _SecondaryColor ("Secondary Livery Color", Color) = (0.10, 0.11, 0.13, 1.0)
        _AccentColor ("Accent Stripe Color", Color) = (0.96, 0.80, 0.22, 1.0)
        _BaseMap ("Base Livery Albedo", 2D) = "white" {}
        _LiveryMaskMap ("Livery Split Mask (R:Secondary G:Accent)", 2D) = "black" {}
        _ProceduralStripeStrength ("Procedural Two-Tone Split", Range(0.0, 1.0)) = 0.65

        [Header(Surface PBR and Gloss Ratio)]
        _MaskMap ("Mask Map (R:Met G:AO B:Detail A:Smooth)", 2D) = "white" {}
        _Metallic ("Base Metallic", Range(0.0, 1.0)) = 0.58
        _Smoothness ("Base Smoothness", Range(0.0, 1.0)) = 0.78
        _GlossRatio ("Gloss-to-Matte Ratio", Range(0.0, 1.0)) = 0.85
        _OcclusionStrength ("Occlusion Strength", Range(0.0, 1.0)) = 1.0

        [Header(Automotive Clear Coat)]
        [Toggle(_CLEARCOAT)] _EnableClearCoat ("Enable Clear Coat", Float) = 1.0
        _ClearCoatMask ("Clear Coat Mask", Range(0.0, 1.0)) = 0.92
        _ClearCoatSmoothness ("Clear Coat Smoothness", Range(0.0, 1.0)) = 0.96

        [Header(Metallic Flakes and Fresnel)]
        [Normal] _FlakeNormalMap ("Metallic Flake Micro-Normal", 2D) = "bump" {}
        _FlakeTiling ("Flake Tiling", Float) = 28.0
        _FlakeStrength ("Flake Normal Strength", Range(0.0, 1.0)) = 0.22
        _FlakeColorShift ("Grazing Flake Sheen", Range(0.0, 0.5)) = 0.12

        [Header(Weather and Specular AA)]
        _Wetness ("Local Wetness", Range(0.0, 1.0)) = 0.0
        _SpecularAAScreenSpaceVariance ("Specular AA Variance", Range(0.0, 1.0)) = 0.12
        _SpecularAAThreshold ("Specular AA Threshold", Range(0.0, 1.0)) = 0.18
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "Opaque"
            "RenderPipeline" = "UniversalPipeline"
            "UniversalMaterialType" = "Lit"
            "Queue" = "Geometry"
        }
        LOD 300

        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

        CBUFFER_START(UnityPerMaterial)
            float4 _BaseMap_ST;
            half4 _BaseColor;
            half4 _SecondaryColor;
            half4 _AccentColor;
            half _ProceduralStripeStrength;
            half _Metallic;
            half _Smoothness;
            half _GlossRatio;
            half _OcclusionStrength;
            half _ClearCoatMask;
            half _ClearCoatSmoothness;
            float _FlakeTiling;
            half _FlakeStrength;
            half _FlakeColorShift;
            half _Wetness;
            half _SpecularAAScreenSpaceVariance;
            half _SpecularAAThreshold;
        CBUFFER_END

        // Global weather & ablation uniforms (outside UnityPerMaterial)
        half _GlobalWetness;
        half _GlobalDisableClearCoat;
        half _GlobalDisableBakedGI;

        #ifdef UNITY_DOTS_INSTANCING_ENABLED
        UNITY_DOTS_INSTANCING_START(MaterialPropertyMetadata)
            UNITY_DOTS_INSTANCED_PROP(float4, _BaseColor)
            UNITY_DOTS_INSTANCED_PROP(float4, _SecondaryColor)
            UNITY_DOTS_INSTANCED_PROP(float4, _AccentColor)
            UNITY_DOTS_INSTANCED_PROP(float,  _GlossRatio)
            UNITY_DOTS_INSTANCED_PROP(float,  _ClearCoatMask)
            UNITY_DOTS_INSTANCED_PROP(float,  _ClearCoatSmoothness)
        UNITY_DOTS_INSTANCING_END(MaterialPropertyMetadata)

        static float4 unity_DOTS_Sampled_BaseColor;
        static float4 unity_DOTS_Sampled_SecondaryColor;
        static float4 unity_DOTS_Sampled_AccentColor;
        static float  unity_DOTS_Sampled_GlossRatio;
        static float  unity_DOTS_Sampled_ClearCoatMask;
        static float  unity_DOTS_Sampled_ClearCoatSmoothness;

        void SetupDOTSCarPaintCaches()
        {
            unity_DOTS_Sampled_BaseColor = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float4, _BaseColor);
            unity_DOTS_Sampled_SecondaryColor = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float4, _SecondaryColor);
            unity_DOTS_Sampled_AccentColor = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float4, _AccentColor);
            unity_DOTS_Sampled_GlossRatio = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float, _GlossRatio);
            unity_DOTS_Sampled_ClearCoatMask = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float, _ClearCoatMask);
            unity_DOTS_Sampled_ClearCoatSmoothness = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float, _ClearCoatSmoothness);
        }

        #undef UNITY_SETUP_DOTS_MATERIAL_PROPERTY_CACHES
        #define UNITY_SETUP_DOTS_MATERIAL_PROPERTY_CACHES() SetupDOTSCarPaintCaches()
        #define _BaseColor unity_DOTS_Sampled_BaseColor
        #define _SecondaryColor unity_DOTS_Sampled_SecondaryColor
        #define _AccentColor unity_DOTS_Sampled_AccentColor
        #define _GlossRatio unity_DOTS_Sampled_GlossRatio
        #define _ClearCoatMask unity_DOTS_Sampled_ClearCoatMask
        #define _ClearCoatSmoothness unity_DOTS_Sampled_ClearCoatSmoothness
        #endif

        TEXTURE2D(_BaseMap);        SAMPLER(sampler_BaseMap);
        TEXTURE2D(_LiveryMaskMap);  SAMPLER(sampler_LiveryMaskMap);
        TEXTURE2D(_MaskMap);        SAMPLER(sampler_MaskMap);
        TEXTURE2D(_FlakeNormalMap); SAMPLER(sampler_FlakeNormalMap);

        half ApplyCarSpecularAA(half smoothness, float3 normalWS, half variance, half threshold)
        {
            float3 dndu = ddx(normalWS);
            float3 dndv = ddy(normalWS);
            float kernelRoughness2 = min(2.0 * variance * (dot(dndu, dndu) + dot(dndv, dndv)), threshold);
            half perceptualRoughness = 1.0h - smoothness;
            half roughness2 = perceptualRoughness * perceptualRoughness;
            half filteredRoughness2 = saturate(roughness2 + (half)kernelRoughness2);
            return saturate(1.0h - sqrt(filteredRoughness2));
        }
        ENDHLSL

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }

            Blend One Zero
            ZWrite On
            Cull Back

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex VertCarPaint
            #pragma fragment FragCarPaint

            #pragma shader_feature_local _CLEARCOAT
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile _ _ADDITIONAL_LIGHTS_VERTEX _ADDITIONAL_LIGHTS
            #pragma multi_compile_fragment _ _ADDITIONAL_LIGHT_SHADOWS
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_BLENDING
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_BOX_PROJECTION
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile_fragment _ _LIGHT_LAYERS
            #pragma multi_compile _ _FORWARD_PLUS
            #pragma multi_compile _ _CLUSTER_LIGHT_LOOP
            #pragma multi_compile _ LIGHTMAP_SHADOW_MIXING
            #pragma multi_compile _ SHADOWS_SHADOWMASK
            #pragma multi_compile _ DIRLIGHTMAP_COMBINED
            #pragma multi_compile _ LIGHTMAP_ON
            #pragma multi_compile _ DYNAMICLIGHTMAP_ON
            #pragma multi_compile _ PROBE_VOLUMES_L1 PROBE_VOLUMES_L2
            #pragma multi_compile_fog
            #pragma multi_compile_instancing
            #pragma instancing_options renderinglayer
            #pragma multi_compile _ DOTS_INSTANCING_ON

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            struct Attributes
            {
                float4 positionOS       : POSITION;
                float3 normalOS         : NORMAL;
                float4 tangentOS        : TANGENT;
                float2 texcoord         : TEXCOORD0;
                float2 staticLightmapUV : TEXCOORD1;
                #if defined(DYNAMICLIGHTMAP_ON)
                float2 dynamicLightmapUV : TEXCOORD2;
                #endif
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS               : SV_POSITION;
                float2 uv                       : TEXCOORD0;
                float3 positionWS               : TEXCOORD1;
                float3 positionOS               : TEXCOORD2;
                float3 normalWS                 : TEXCOORD3;
                float4 tangentWS                : TEXCOORD4;
                half4  fogFactorAndVertexLight  : TEXCOORD5;
                DECLARE_LIGHTMAP_OR_SH(staticLightmapUV, vertexSH, 6);
                #if defined(DYNAMICLIGHTMAP_ON)
                float2 dynamicLightmapUV : TEXCOORD8;
                #endif
                #if defined(USE_APV_PROBE_OCCLUSION)
                float4 probeOcclusion : TEXCOORD9;
                #endif
                #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                float4 shadowCoord              : TEXCOORD7;
                #endif
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings VertCarPaint(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);

                VertexPositionInputs vertexInput = GetVertexPositionInputs(input.positionOS.xyz);
                VertexNormalInputs normalInput = GetVertexNormalInputs(input.normalOS, input.tangentOS);

                output.positionCS = vertexInput.positionCS;
                output.positionWS = vertexInput.positionWS;
                output.positionOS = input.positionOS.xyz;
                output.uv = TRANSFORM_TEX(input.texcoord, _BaseMap);
                output.normalWS = normalInput.normalWS;
                real sign = input.tangentOS.w * GetOddNegativeScale();
                output.tangentWS = float4(normalInput.tangentWS.xyz, sign);

                half fogFactor = ComputeFogFactor(vertexInput.positionCS.z);
                half3 vertexLight = VertexLighting(vertexInput.positionWS, normalInput.normalWS);
                output.fogFactorAndVertexLight = half4(fogFactor, vertexLight);

                OUTPUT_LIGHTMAP_UV(input.staticLightmapUV, unity_LightmapST, output.staticLightmapUV);
                #if defined(DYNAMICLIGHTMAP_ON)
                output.dynamicLightmapUV = input.dynamicLightmapUV * unity_DynamicLightmapST.xy + unity_DynamicLightmapST.zw;
                #endif
                OUTPUT_SH4(output.positionWS, output.normalWS, GetWorldSpaceNormalizeViewDir(output.positionWS),
                    output.vertexSH, output.probeOcclusion);

                #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                output.shadowCoord = GetShadowCoord(vertexInput);
                #endif
                return output;
            }

            half4 FragCarPaint(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);

                half3 baseTex = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, input.uv).rgb;
                half4 liveryMask = SAMPLE_TEXTURE2D(_LiveryMaskMap, sampler_LiveryMaskMap, input.uv);
                half4 mask = SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, input.uv);

                // Clean motorsport aerodynamic two-tone + racing accent stripe along monocoque/sidepod
                float stripeCoord = input.positionOS.y - 0.32 - 0.08 * input.positionOS.z;
                half proceduralSecondary = smoothstep(0.02, -0.02, stripeCoord) * _ProceduralStripeStrength;
                half proceduralAccent = (1.0h - smoothstep(0.0, 0.028, abs(stripeCoord))) * _ProceduralStripeStrength;

                half secondaryMask = saturate(max(liveryMask.r, proceduralSecondary));
                half accentMask = saturate(max(liveryMask.g, proceduralAccent));

                half3 paintColor = lerp(_BaseColor.rgb, _SecondaryColor.rgb, secondaryMask);
                paintColor = lerp(paintColor, _AccentColor.rgb, accentMask);
                paintColor *= baseTex;

                // Metallic flake micro-normal perturbation
                float2 flakeUV = input.uv * _FlakeTiling;
                half3 flakeNormalTS = UnpackNormalScale(SAMPLE_TEXTURE2D(_FlakeNormalMap, sampler_FlakeNormalMap, flakeUV), _FlakeStrength * saturate(_GlossRatio + 0.2h));

                float sgn = input.tangentWS.w;
                float3 bitangentWS = sgn * cross(input.normalWS.xyz, input.tangentWS.xyz);
                float3x3 tangentToWorld = float3x3(input.tangentWS.xyz, bitangentWS, input.normalWS.xyz);
                float3 normalWS = NormalizeNormalPerPixel(TransformTangentToWorld(flakeNormalTS, tangentToWorld));
                float3 viewDirWS = GetWorldSpaceNormalizeViewDir(input.positionWS);

                // Automotive two-tone metallic Fresnel flop (subtle highlight shift at grazing angles)
                half ndotv = saturate(dot(normalWS, viewDirWS));
                half fresnel = pow(1.0h - ndotv, 3.5h);
                paintColor = lerp(paintColor, paintColor * (1.0h + _FlakeColorShift) + _AccentColor.rgb * 0.04h, fresnel * _GlossRatio);

                // Wetness water-film boost (when raining / overcast_wet)
                half wetness = saturate(max(_Wetness, _GlobalWetness));

                // GlossRatio smoothly blends between matte racing finishes (e.g. 0.25) and glossy clear-coated paint (0.92)
                half effectiveMetallic = saturate(_Metallic * mask.r * lerp(0.45h, 1.0h, _GlossRatio));
                half effectiveSmoothness = saturate(lerp(0.32h, _Smoothness * mask.a, _GlossRatio) + wetness * 0.16h);
                effectiveSmoothness = ApplyCarSpecularAA(effectiveSmoothness, normalWS, _SpecularAAScreenSpaceVariance, _SpecularAAThreshold);

                half clearCoatActive = 1.0h - saturate(_GlobalDisableClearCoat);
                half clearCoatMask = saturate((_ClearCoatMask * lerp(0.18h, 1.0h, _GlossRatio) + wetness * 0.25h)) * clearCoatActive;
                half clearCoatSmoothness = saturate(lerp(_ClearCoatSmoothness, 0.98h, wetness));

                InputData inputData = (InputData)0;
                inputData.positionWS = input.positionWS;
                inputData.normalWS = normalWS;
                inputData.viewDirectionWS = viewDirWS;
                #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                    inputData.shadowCoord = input.shadowCoord;
                #elif defined(MAIN_LIGHT_CALCULATE_SHADOWS)
                    inputData.shadowCoord = TransformWorldToShadowCoord(input.positionWS);
                #else
                    inputData.shadowCoord = float4(0, 0, 0, 0);
                #endif
                inputData.fogCoord = InitializeInputDataFog(float4(input.positionWS, 1.0), input.fogFactorAndVertexLight.x);
                inputData.vertexLighting = input.fogFactorAndVertexLight.yzw;
                inputData.normalizedScreenSpaceUV = GetNormalizedScreenSpaceUV(input.positionCS);
                #if defined(DYNAMICLIGHTMAP_ON)
                inputData.bakedGI = SAMPLE_GI(input.staticLightmapUV, input.dynamicLightmapUV, input.vertexSH, inputData.normalWS);
                inputData.shadowMask = SAMPLE_SHADOWMASK(input.staticLightmapUV);
                #elif !defined(LIGHTMAP_ON) && (defined(PROBE_VOLUMES_L1) || defined(PROBE_VOLUMES_L2))
                inputData.bakedGI = SAMPLE_GI(input.vertexSH, GetAbsolutePositionWS(inputData.positionWS),
                    inputData.normalWS, inputData.viewDirectionWS, input.positionCS.xy,
                    input.probeOcclusion, inputData.shadowMask);
                #else
                inputData.bakedGI = SAMPLE_GI(input.staticLightmapUV, input.vertexSH, inputData.normalWS);
                inputData.shadowMask = SAMPLE_SHADOWMASK(input.staticLightmapUV);
                #endif
                inputData.bakedGI *= 1.0h - saturate(_GlobalDisableBakedGI);

                SurfaceData surfaceData = (SurfaceData)0;
                surfaceData.albedo = paintColor;
                surfaceData.metallic = effectiveMetallic;
                surfaceData.specular = half3(0.0h, 0.0h, 0.0h);
                surfaceData.smoothness = effectiveSmoothness;
                surfaceData.normalTS = flakeNormalTS;
                surfaceData.occlusion = lerp(1.0h, mask.g, _OcclusionStrength);
                surfaceData.emission = half3(0.0h, 0.0h, 0.0h);
                surfaceData.alpha = 1.0h;
                surfaceData.clearCoatMask = clearCoatMask;
                surfaceData.clearCoatSmoothness = clearCoatSmoothness;

                half4 color = UniversalFragmentPBR(inputData, surfaceData);
                color.rgb = MixFog(color.rgb, inputData.fogCoord);
                return color;
            }
            ENDHLSL
        }

        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode" = "ShadowCaster" }

            ZWrite On
            ZTest LEqual
            ColorMask 0
            Cull Back

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex ShadowPassVertex
            #pragma fragment ShadowPassFragment
            #pragma multi_compile_instancing
            #pragma multi_compile _ DOTS_INSTANCING_ON
            #pragma multi_compile_vertex _ _CASTING_PUNCTUAL_LIGHT_SHADOW

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Shadows.hlsl"

            float3 _LightDirection;
            float3 _LightPosition;

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings ShadowPassVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);

                float3 positionWS = TransformObjectToWorld(input.positionOS.xyz);
                float3 normalWS = TransformObjectToWorldNormal(input.normalOS);
                #if _CASTING_PUNCTUAL_LIGHT_SHADOW
                    float3 lightDirectionWS = normalize(_LightPosition - positionWS);
                #else
                    float3 lightDirectionWS = _LightDirection;
                #endif
                float4 positionCS = TransformWorldToHClip(ApplyShadowBias(positionWS, normalWS, lightDirectionWS));
                #if UNITY_REVERSED_Z
                    positionCS.z = min(positionCS.z, UNITY_NEAR_CLIP_VALUE);
                #else
                    positionCS.z = max(positionCS.z, UNITY_NEAR_CLIP_VALUE);
                #endif
                output.positionCS = positionCS;
                return output;
            }

            half4 ShadowPassFragment(Varyings input) : SV_Target
            {
                return 0;
            }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }

            ZWrite On
            ColorMask R
            Cull Back

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex DepthOnlyVertex
            #pragma fragment DepthOnlyFragment
            #pragma multi_compile_instancing
            #pragma multi_compile _ DOTS_INSTANCING_ON

            struct Attributes
            {
                float4 positionOS : POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings DepthOnlyVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);
                output.positionCS = TransformObjectToHClip(input.positionOS.xyz);
                return output;
            }

            half DepthOnlyFragment(Varyings input) : SV_Target
            {
                return input.positionCS.z;
            }
            ENDHLSL
        }

        Pass
        {
            Name "DepthNormals"
            Tags { "LightMode" = "DepthNormals" }

            ZWrite On
            Cull Back

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex DepthNormalsVertex
            #pragma fragment DepthNormalsFragment
            #pragma multi_compile_instancing
            #pragma multi_compile _ DOTS_INSTANCING_ON
            #pragma multi_compile_fragment _ _GBUFFER_NORMALS_OCT

            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/Packing.hlsl"

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 normalWS   : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings DepthNormalsVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);
                output.positionCS = TransformObjectToHClip(input.positionOS.xyz);
                output.normalWS = TransformObjectToWorldNormal(input.normalOS);
                return output;
            }

            half4 DepthNormalsFragment(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);
                float3 normalWS = NormalizeNormalPerPixel(input.normalWS);
                #if defined(_GBUFFER_NORMALS_OCT)
                    float2 octNormalWS = PackNormalOctQuadEncode(normalWS);
                    float2 remappedOctNormalWS = saturate(octNormalWS * 0.5 + 0.5);
                    half3 packedNormalWS = PackFloat2To888(remappedOctNormalWS);
                    return half4(packedNormalWS, 0.0h);
                #else
                    return half4(normalWS, 0.0h);
                #endif
            }
            ENDHLSL
        }

        Pass
        {
            Name "Meta"
            Tags { "LightMode" = "Meta" }

            Cull Off

            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex MetaVertex
            #pragma fragment MetaFragmentPass
            #pragma shader_feature EDITOR_VISUALIZATION

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/MetaInput.hlsl"

            struct Attributes
            {
                float4 positionOS : POSITION;
                float2 uv0        : TEXCOORD0;
                float2 uv1        : TEXCOORD1;
                float2 uv2        : TEXCOORD2;
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv         : TEXCOORD0;
            };

            Varyings MetaVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                output.positionCS = MetaVertexPosition(input.positionOS, input.uv1, input.uv2, unity_LightmapST, unity_DynamicLightmapST);
                output.uv = TRANSFORM_TEX(input.uv0, _BaseMap);
                return output;
            }

            half4 MetaFragmentPass(Varyings input) : SV_Target
            {
                MetaInput metaInput = (MetaInput)0;
                metaInput.Albedo = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, input.uv).rgb * _BaseColor.rgb;
                metaInput.Emission = half3(0.0h, 0.0h, 0.0h);
                return MetaFragment(metaInput);
            }
            ENDHLSL
        }
    }

    FallBack "Universal Render Pipeline/Lit"
}
