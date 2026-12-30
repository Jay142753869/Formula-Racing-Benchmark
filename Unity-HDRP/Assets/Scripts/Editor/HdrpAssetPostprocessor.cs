using System;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace FormulaBenchmark.HDRP.Editor
{
    /// <summary>
    /// Enforces deterministic Unity 6 HDRP mesh and texture import settings across SharedAssets:
    /// - Albedo/BaseColor/Emissive -> sRGB, Trilinear, Aniso 8, Mipmap Streaming ON
    /// - NormalMap -> TextureImporterType.NormalMap, Linear (+Y OpenGL native to Unity), Aniso 8
    /// - MaskMap / Roughness / AO / Metallic -> Linear (sRGB=false), Aniso 8
    /// - Sky panoramas (.hdr) -> TextureCube (AutoCubemap), Linear, Max 2048 for HDRISky
    /// - Meshes (.obj / .fbx) -> 1:1 meters, MikkTSpace tangents, automatic HDRP Material remapping
    /// </summary>
    public sealed class HdrpAssetPostprocessor : AssetPostprocessor
    {
        private const string SharedAssetsPrefix = "Assets/ImportedSharedAssets/";
        private const string MaterialsRoot = "Assets/Materials/";

        private void OnPreprocessTexture()
        {
            if (!assetPath.StartsWith(SharedAssetsPrefix, StringComparison.OrdinalIgnoreCase))
            {
                return;
            }

            var importer = assetImporter as TextureImporter;
            if (importer == null)
            {
                return;
            }

            string lowerName = Path.GetFileNameWithoutExtension(assetPath).ToLowerInvariant();
            string ext = Path.GetExtension(assetPath).ToLowerInvariant();

            // Panoramic HDR skies -> Cubemap for HDRP HDRISky
            if (ext == ".hdr" || ext == ".exr" || lowerName.StartsWith("sky_"))
            {
                importer.textureType = TextureImporterType.Default;
                importer.textureShape = TextureImporterShape.TextureCube;
                importer.generateCubemap = TextureImporterGenerateCubemap.AutoCubemap;
                importer.sRGBTexture = false;
                importer.npotScale = TextureImporterNPOTScale.None;
                importer.mipmapEnabled = true;
                importer.streamingMipmaps = false;
                importer.maxTextureSize = 2048;
                importer.textureCompression = TextureImporterCompression.CompressedHQ;
                return;
            }

            importer.filterMode = FilterMode.Trilinear;
            importer.anisoLevel = 8;
            importer.mipmapEnabled = true;
            importer.streamingMipmaps = true;
            importer.streamingMipmapsPriority = 0;
            importer.wrapMode = TextureWrapMode.Repeat;
            importer.maxTextureSize = 2048;

            if (lowerName.Contains("_normal") || lowerName.EndsWith("_nrm") || lowerName.EndsWith("_n"))
            {
                importer.textureType = TextureImporterType.NormalMap;
                importer.sRGBTexture = false;
                importer.convertToNormalmap = false;
                importer.textureCompression = TextureImporterCompression.CompressedHQ;
            }
            else if (lowerName.Contains("maskmap") ||
                     lowerName.Contains("_mask") ||
                     lowerName.Contains("_roughness") ||
                     lowerName.Contains("_ao") ||
                     lowerName.Contains("_metallic") ||
                     lowerName.Contains("_height") ||
                     lowerName.Contains("_orm"))
            {
                // HDRP MaskMap (R=Metallic, G=AO, B=Detail, A=Smoothness) MUST be Linear!
                importer.textureType = TextureImporterType.Default;
                importer.sRGBTexture = false;
                importer.alphaSource = TextureImporterAlphaSource.FromInput;
                importer.alphaIsTransparency = false;
                importer.textureCompression = TextureImporterCompression.CompressedHQ;
            }
            else
            {
                // Albedo / BaseColor / Emissive / Brake Boards / Sponsor Boards
                importer.textureType = TextureImporterType.Default;
                importer.sRGBTexture = true;
                importer.alphaIsTransparency = lowerName.Contains("foliage") || lowerName.Contains("fence") || lowerName.Contains("decal");
                importer.textureCompression = TextureImporterCompression.Compressed;
            }
        }

        private void OnPreprocessModel()
        {
            if (!assetPath.StartsWith(SharedAssetsPrefix, StringComparison.OrdinalIgnoreCase))
            {
                return;
            }

            var importer = assetImporter as ModelImporter;
            if (importer == null)
            {
                return;
            }

            importer.globalScale = 1.0f;
            importer.useFileScale = true;
            importer.importBlendShapes = false;
            importer.importVisibility = true;
            importer.importCameras = false;
            importer.importLights = false;
            importer.meshCompression = ModelImporterMeshCompression.Off;
            importer.isReadable = false;
            importer.optimizeMeshPolygons = true;
            importer.optimizeMeshVertices = true;
            importer.weldVertices = true;
            importer.importNormals = ModelImporterNormals.Import;
            importer.importTangents = ModelImporterTangents.CalculateMikk;
            importer.normalCalculationMode = ModelImporterNormalCalculationMode.AreaAndAngleWeighted;
            importer.generateSecondaryUV = false;
            importer.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
            importer.materialLocation = ModelImporterMaterialLocation.External;
            importer.materialName = ModelImporterMaterialName.BasedOnMaterialName;
        }

        private Material OnAssignMaterialModel(Material material, Renderer renderer)
        {
            if (!assetPath.StartsWith(SharedAssetsPrefix, StringComparison.OrdinalIgnoreCase) || material == null)
            {
                return null;
            }

            string matPath = $"{MaterialsRoot}{material.name}.mat";
            Material existing = AssetDatabase.LoadAssetAtPath<Material>(matPath);
            if (existing != null)
            {
                return existing;
            }

            return null;
        }
    }
}
