using System;
using UnityEditor;
using UnityEngine;

namespace FormulaBenchmark.URP.Editor
{
    /// <summary>
    /// Deterministically configures imported SharedAssets models (.obj/.glb) and PBR/HDR textures
    /// under Assets/SharedAssets_Imported/ so every build has identical normals, MikkTSpace tangents,
    /// lightmap UVs, sRGB/Linear channels, Anisotropic 8x filtering, and BC7/BC5/BC6H compression.
    /// </summary>
    public class UrpAssetPostprocessor : AssetPostprocessor
    {
        private const string SharedImportPrefix = "Assets/SharedAssets_Imported/";

        private void OnPreprocessModel()
        {
            if (string.IsNullOrEmpty(assetPath) || !assetPath.StartsWith(SharedImportPrefix, StringComparison.OrdinalIgnoreCase))
            {
                return;
            }

            if (!(assetImporter is ModelImporter importer))
            {
                return;
            }

            importer.globalScale = 1.0f;
            importer.useFileScale = false;
            importer.importBlendShapes = false;
            importer.importVisibility = false;
            importer.importCameras = false;
            importer.importLights = false;
            importer.importAnimation = false;
            importer.animationType = ModelImporterAnimationType.None;
            importer.isReadable = true;
            importer.meshCompression = ModelImporterMeshCompression.Off;
            importer.optimizeMeshPolygons = true;
            importer.optimizeMeshVertices = true;
            importer.importNormals = ModelImporterNormals.Import;
            importer.importTangents = ModelImporterTangents.CalculateMikk;
            importer.materialImportMode = ModelImporterMaterialImportMode.ImportStandard;

            // Generate lightmap UVs for static track and environment meshes (cars remain dynamic)
            bool isCarAsset = assetPath.IndexOf("/Cars/", StringComparison.OrdinalIgnoreCase) >= 0;
            importer.generateSecondaryUV = !isCarAsset;
        }

        private void OnPreprocessTexture()
        {
            if (string.IsNullOrEmpty(assetPath) || !assetPath.StartsWith(SharedImportPrefix, StringComparison.OrdinalIgnoreCase))
            {
                return;
            }

            if (!(assetImporter is TextureImporter importer))
            {
                return;
            }

            string lower = assetPath.ToLowerInvariant();
            bool isHdr = lower.EndsWith(".hdr", StringComparison.Ordinal) || lower.EndsWith(".exr", StringComparison.Ordinal) || lower.Contains("sky_");

            if (isHdr)
            {
                importer.textureType = TextureImporterType.Default;
                importer.textureShape = TextureImporterShape.Texture2D;
                importer.sRGBTexture = false;
                importer.npotScale = TextureImporterNPOTScale.None;
                importer.mipmapEnabled = true;
                importer.streamingMipmaps = false;
                importer.wrapModeU = TextureWrapMode.Repeat;
                importer.wrapModeV = TextureWrapMode.Clamp;
                importer.anisoLevel = 4;
                importer.maxTextureSize = 4096;
                importer.textureCompression = TextureImporterCompression.CompressedHQ;
                return;
            }

            bool isNormal = lower.Contains("_normal") || lower.Contains("_nrm") || lower.Contains("normalmap");
            bool isLinearMask = lower.Contains("_mask") || lower.Contains("_orm") || lower.Contains("_rough")
                             || lower.Contains("_metal") || lower.Contains("_ao") || lower.Contains("_height")
                             || lower.Contains("_liverymask");

            importer.mipmapEnabled = true;
            importer.streamingMipmaps = true;
            importer.anisoLevel = 8;
            importer.maxTextureSize = 2048;
            importer.textureCompression = TextureImporterCompression.CompressedHQ;
            importer.crunchedCompression = false; // Prefer BC7/BC5 quality over crunch artifacts on asphalt/car paint

            if (isNormal)
            {
                importer.textureType = TextureImporterType.NormalMap;
                importer.sRGBTexture = false;
            }
            else if (isLinearMask)
            {
                importer.textureType = TextureImporterType.Default;
                importer.sRGBTexture = false;
            }
            else
            {
                importer.textureType = TextureImporterType.Default;
                importer.sRGBTexture = true;
            }
        }
    }
}
