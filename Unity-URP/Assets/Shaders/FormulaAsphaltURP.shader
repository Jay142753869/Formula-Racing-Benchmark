Shader "FormulaBenchmark/AsphaltURP"
{
    Properties
    {
        [Header(Micro and Macro Textures)]
        _BaseMap ("Micro Asphalt Albedo", 2D) = "gray" {}
        _BaseColor ("Base Tint", Color) = (0.32, 0.33, 0.35, 1.0)
        _MicroTiling ("Micro Tiling", Float) = 1.0

        _MacroMap ("Macro Variation Albedo", 2D) = "white" {}
        _MacroTiling ("Macro Tiling", Float) = 0.08
        _MacroStrength ("Macro Blend Strength", Range(0.0, 1.0)) = 0.35

        _DetailAntiTileScale ("Anti-Tile Secondary Scale", Float) = 0.37
        _DetailAntiTileBlend ("Anti-Tile Blend", Range(0.0, 1.0)) = 0.45

        [Normal] _BumpMap ("Micro Normal Map", 2D) = "bump" {}
        _BumpScale ("Micro Normal Scale", Range(0.0, 2.0)) = 1.0
        [Normal] _MacroBumpMap ("Macro Normal Map", 2D) = "bump" {}
        _MacroBumpScale ("Macro Normal Scale", Range(0.0, 2.0)) = 0.35

        _MaskMap ("Mask Map (R:Met G:AO B:Detail A:Smooth)", 2D) = "white" {}
        _Smoothness ("Base Smoothness", Range(0.0, 1.0)) = 0.28
        _OcclusionStrength ("Occlusion Strength", Range(0.0, 1.0)) = 1.0

        [Header(Vertex Color Track Layers)]
        _RubberTint ("Racing Line Rubber Tint (R)", Color) = (0.09, 0.095, 0.105, 1.0)
        _RubberStrength ("Rubber Deposit Strength", Range(0.0, 1.0)) = 0.72
        _RubberSmoothnessBoost ("Rubber Smoothness Boost", Range(0.0, 0.5)) = 0.16

        _WearTint ("Wear & Braking Marks Tint (G)", Color) = (0.20, 0.20, 0.21, 1.0)
        _WearStrength ("Wear Blend Strength", Range(0.0, 1.0)) = 0.55

        _GrimeTint ("Edge Grime & Marbles Tint (A)", Color) = (0.34, 0.31, 0.26, 1.0)
        _GrimeStrength ("Edge Grime Strength", Range(0.0, 1.0)) = 0.45

        [Header(Dynamic Wetness and Puddles)]
        [Toggle(_CLEARCOAT)] _EnablePuddleClearCoat ("Enable Puddle Water Coat", Float) = 1.0
        _Wetness ("Local Wetness", Range(0.0, 1.0)) = 0.0
        _PuddleLevel ("Local Puddle Level (B Mask)", Range(0.0, 1.0)) = 0.0
        _WetAlbedoDarken ("Wet Albedo Darkening", Range(0.1, 1.0)) = 0.42
        _WetSmoothnessBoost ("Wet Smoothness Boost", Range(0.0, 0.8)) = 0.44
        _PuddleSmoothness ("Puddle Mirror Smoothness", Range(0.5, 0.99)) = 0.95
        _PuddleNormalFlatten ("Puddle Normal Flattening", Range(0.0, 1.0)) = 0.94

        [Header(Specular Anti Aliasing)]
        _SpecularAAScreenSpaceVariance ("Specular AA Variance", Range(0.0, 1.0)) = 0.18
        _SpecularAAThreshold ("Specular AA Threshold", Range(0.0, 1.0)) = 0.24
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
            float4 _MacroMap_ST;
            half4 _BaseColor;
            float _MicroTiling;
            float _MacroTiling;
            half _MacroStrength;
            float _DetailAntiTileScale;
            half _DetailAntiTileBlend;
            half _BumpScale;
            half _MacroBumpScale;
            half _Smoothness;
            half _OcclusionStrength;

            half4 _RubberTint;
            half _RubberStrength;
            half _RubberSmoothnessBoost;
            half4 _WearTint;
            half _WearStrength;
            half4 _GrimeTint;
            half _GrimeStrength;

            half _Wetness;
            half _PuddleLevel;
            half _WetAlbedoDarken;
            half _WetSmoothnessBoost;
            half _PuddleSmoothness;
            half _PuddleNormalFlatten;

            half _SpecularAAScreenSpaceVariance;
            half _SpecularAAThreshold;
        CBUFFER_END

        // Global weather & ablation uniforms (strictly outside UnityPerMaterial CBUFFER)
        half _GlobalWetness;
        half _GlobalPuddleLevel;
        half _GlobalDisableBakedGI;

        #ifdef UNITY_DOTS_INSTANCING_ENABLED
        UNITY_DOTS_INSTANCING_START(MaterialPropertyMetadata)
            UNITY_DOTS_INSTANCED_PROP(float4, _BaseColor)
            UNITY_DOTS_INSTANCED_PROP(float, _Wetness)
            UNITY_DOTS_INSTANCED_PROP(float, _PuddleLevel)
        UNITY_DOTS_INSTANCING_END(MaterialPropertyMetadata)

        static float4 unity_DOTS_Sampled_BaseColor;
        static float unity_DOTS_Sampled_Wetness;
        static float unity_DOTS_Sampled_PuddleLevel;

        void SetupDOTSAsphaltCaches()
        {
            unity_DOTS_Sampled_BaseColor = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float4, _BaseColor);
            unity_DOTS_Sampled_Wetness = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float, _Wetness);
            unity_DOTS_Sampled_PuddleLevel = UNITY_ACCESS_DOTS_INSTANCED_PROP_WITH_DEFAULT(float, _PuddleLevel);
        }

        #undef UNITY_SETUP_DOTS_MATERIAL_PROPERTY_CACHES
        #define UNITY_SETUP_DOTS_MATERIAL_PROPERTY_CACHES() SetupDOTSAsphaltCaches()
        #define _BaseColor unity_DOTS_Sampled_BaseColor
        #define _Wetness unity_DOTS_Sampled_Wetness
        #define _PuddleLevel unity_DOTS_Sampled_PuddleLevel
        #endif

        TEXTURE2D(_BaseMap);        SAMPLER(sampler_BaseMap);
        TEXTURE2D(_MacroMap);       SAMPLER(sampler_MacroMap);
        TEXTURE2D(_BumpMap);        SAMPLER(sampler_BumpMap);
        TEXTURE2D(_MacroBumpMap);   SAMPLER(sampler_MacroBumpMap);
        TEXTURE2D(_MaskMap);        SAMPLER(sampler_MaskMap);

        float2 RotateUV(float2 uv, float angleRad)
        {
            float s = sin(angleRad);
            float c = cos(angleRad);
            return float2(uv.x * c - uv.y * s, uv.x * s + uv.y * c);
        }

        half ApplySpecularAA(half smoothness, float3 normalWS, half variance, half threshold)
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
            #pragma vertex VertAsphalt
            #pragma fragment FragAsphalt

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
                half4  color            : COLOR;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS               : SV_POSITION;
                float2 uv                       : TEXCOORD0;
                float3 positionWS               : TEXCOORD1;
                float3 normalWS                 : TEXCOORD2;
                float4 tangentWS                : TEXCOORD3;
                half4  vertexColor              : TEXCOORD4;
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

            Varyings VertAsphalt(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);

                VertexPositionInputs vertexInput = GetVertexPositionInputs(input.positionOS.xyz);
                VertexNormalInputs normalInput = GetVertexNormalInputs(input.normalOS, input.tangentOS);

                output.positionCS = vertexInput.positionCS;
                output.positionWS = vertexInput.positionWS;
                output.uv = TRANSFORM_TEX(input.texcoord, _BaseMap);
                output.normalWS = normalInput.normalWS;
                real sign = input.tangentOS.w * GetOddNegativeScale();
                output.tangentWS = float4(normalInput.tangentWS.xyz, sign);
                output.vertexColor = input.color;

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

            half4 FragAsphalt(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);

                // Anti-tiling dual-scale UV sampling (eliminates repeating stripes at 320 km/h)
                float2 uvMicroA = input.uv * _MicroTiling;
                float2 uvMicroB = RotateUV(input.uv * (_MicroTiling * _DetailAntiTileScale), 0.78539816) + float2(0.31, 0.57);
                float2 uvMacro = input.positionWS.xz * _MacroTiling;

                half3 albedoA = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, uvMicroA).rgb;
                half3 albedoB = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, uvMicroB).rgb;
                half3 macroCol = SAMPLE_TEXTURE2D(_MacroMap, sampler_MacroMap, uvMacro).rgb;

                half3 baseAlbedo = lerp(albedoA, albedoB, _DetailAntiTileBlend) * _BaseColor.rgb;
                baseAlbedo = lerp(baseAlbedo, baseAlbedo * macroCol * 1.15h, _MacroStrength);

                // MaskMap follows locked contract: R=Metallic, G=AO, B=DetailMask, A=Smoothness
                half4 maskA = SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, uvMicroA);
                half4 maskB = SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, uvMicroB);
                half4 mask = lerp(maskA, maskB, _DetailAntiTileBlend);

                half3 nMicroA = UnpackNormalScale(SAMPLE_TEXTURE2D(_BumpMap, sampler_BumpMap, uvMicroA), _BumpScale);
                half3 nMicroB = UnpackNormalScale(SAMPLE_TEXTURE2D(_BumpMap, sampler_BumpMap, uvMicroB), _BumpScale * 0.75h);
                half3 nMacro  = UnpackNormalScale(SAMPLE_TEXTURE2D(_MacroBumpMap, sampler_MacroBumpMap, uvMacro), _MacroBumpScale);
                half3 normalTS = normalize(half3(
                    nMicroA.xy * (1.0h - _DetailAntiTileBlend * 0.5h) + nMicroB.xy * (_DetailAntiTileBlend * 0.5h) + nMacro.xy,
                    max(0.01h, nMicroA.z * nMacro.z)
                ));

                // Vertex color channels per coordinate_and_asset_spec.json:
                // R: racing line rubber, G: wear/braking marks, B: puddle depressions, A: edge grime/marbles
                half rubberMask = saturate(input.vertexColor.r);
                half wearMask   = saturate(input.vertexColor.g);
                half puddleMask = saturate(input.vertexColor.b);
                half grimeMask  = saturate(input.vertexColor.a);

                half3 albedo = baseAlbedo;
                albedo = lerp(albedo, _WearTint.rgb * (0.75h + 0.5h * albedoA.r), wearMask * _WearStrength);
                albedo = lerp(albedo, _RubberTint.rgb, rubberMask * _RubberStrength);
                albedo = lerp(albedo, _GrimeTint.rgb * (0.7h + 0.6h * macroCol.r), grimeMask * _GrimeStrength);

                half smoothness = saturate(mask.a * _Smoothness + rubberMask * _RubberSmoothnessBoost - grimeMask * 0.12h);
                half occlusion = lerp(1.0h, mask.g, _OcclusionStrength);

                // Dynamic wetness & puddle response
                half wetness = saturate(max(_Wetness, _GlobalWetness));
                half puddleLevel = saturate(max(_PuddleLevel, _GlobalPuddleLevel));

                // Combine vertex depression mask with macro variation for organic standing water pools
                half puddleHeight = saturate(puddleMask * 0.82h + (1.0h - macroCol.r) * 0.28h);
                half puddleFactor = smoothstep(saturate(1.0h - puddleLevel - 0.12h), saturate(1.0h - puddleLevel + 0.12h), puddleHeight) * saturate(puddleLevel * 1.5h);

                // Damp asphalt darkens significantly due to internal water scattering; puddles boost F0 specular
                half wetDarken = lerp(1.0h, _WetAlbedoDarken, wetness);
                albedo *= wetDarken;
                albedo = lerp(albedo, albedo * 0.72h, puddleFactor);

                smoothness = saturate(smoothness + wetness * _WetSmoothnessBoost);
                smoothness = lerp(smoothness, _PuddleSmoothness, puddleFactor);

                // Flatten micro-normals inside puddles for crisp mirror reflections
                half normalFlatten = saturate(wetness * 0.30h + puddleFactor * _PuddleNormalFlatten);
                normalTS = normalize(lerp(normalTS, half3(0.0h, 0.0h, 1.0h), normalFlatten));

                // Construct world-space normal & apply geometric Specular Anti-Aliasing
                float sgn = input.tangentWS.w;
                float3 bitangentWS = sgn * cross(input.normalWS.xyz, input.tangentWS.xyz);
                float3x3 tangentToWorld = float3x3(input.tangentWS.xyz, bitangentWS, input.normalWS.xyz);
                float3 normalWS = NormalizeNormalPerPixel(TransformTangentToWorld(normalTS, tangentToWorld));

                // Relax Specular AA slightly inside flat mirror puddles while suppressing dry aggregate shimmer
                half aaVariance = lerp(_SpecularAAScreenSpaceVariance, _SpecularAAScreenSpaceVariance * 0.35h, puddleFactor);
                smoothness = ApplySpecularAA(smoothness, normalWS, aaVariance, _SpecularAAThreshold);

                InputData inputData = (InputData)0;
                inputData.positionWS = input.positionWS;
                inputData.normalWS = normalWS;
                inputData.viewDirectionWS = GetWorldSpaceNormalizeViewDir(input.positionWS);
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
                surfaceData.albedo = albedo;
                surfaceData.metallic = lerp(mask.r * 0.05h, 0.02h, puddleFactor);
                surfaceData.specular = half3(0.0h, 0.0h, 0.0h);
                surfaceData.smoothness = smoothness;
                surfaceData.normalTS = normalTS;
                surfaceData.occlusion = occlusion;
                surfaceData.emission = half3(0.0h, 0.0h, 0.0h);
                surfaceData.alpha = 1.0h;
                surfaceData.clearCoatMask = puddleFactor * 0.65h;
                surfaceData.clearCoatSmoothness = _PuddleSmoothness;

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
                float4 positionOS       : POSITION;
                float2 uv0              : TEXCOORD0;
                float2 uv1              : TEXCOORD1;
                float2 uv2              : TEXCOORD2;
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
                metaInput.Albedo = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, input.uv * _MicroTiling).rgb * _BaseColor.rgb;
                metaInput.Emission = half3(0.0h, 0.0h, 0.0h);
                return MetaFragment(metaInput);
            }
            ENDHLSL
        }
    }

    FallBack "Universal Render Pipeline/Lit"
}
