using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace FormulaBenchmark.HDRP.Editor
{
    // The shared exporter writes triangle-only OBJ with one v/vt/vn triple and one
    // RGBA sidecar entry per source index. Construct the mesh before any importer
    // can reorder, weld or split those vertices. Reject a different export format.
    internal static class AsphaltMeshBuilder
    {
        private static float Number(object value)
        {
            if (value == null) throw new InvalidDataException("Missing asphalt channel.");
            float number = Convert.ToSingle(value, CultureInfo.InvariantCulture);
            if (float.IsNaN(number) || float.IsInfinity(number))
                throw new InvalidDataException("Non-finite asphalt channel.");
            return number;
        }

        private static int Index(string corner, int count)
        {
            var parts = corner.Split('/');
            if (parts.Length != 3 || parts[0] != parts[1] || parts[0] != parts[2] ||
                !int.TryParse(parts[0], out int index) || index < 1 || index > count)
                throw new InvalidDataException($"Expected a matching v/vt/vn index, got {corner}.");
            return index - 1;
        }

        internal static GameObject Create(Transform parent, string name, string importRoot,
            string relativePath, Material material)
        {
            const string prefix = "SharedAssets/";
            if (string.IsNullOrEmpty(relativePath) || !relativePath.StartsWith("SharedAssets/Tracks/track_asphalt_s", StringComparison.Ordinal)
                || relativePath.Contains("..") || !relativePath.EndsWith(".obj", StringComparison.Ordinal))
                throw new InvalidDataException($"Invalid asphalt mesh path: {relativePath}");

            string obj = $"{importRoot}/{relativePath.Substring(prefix.Length)}";
            string stem = Path.ChangeExtension(obj, null);
            string sidecar = stem + "_vcol.json";
            var data = MiniJson.Deserialize(File.ReadAllText(sidecar)) as Dictionary<string, object>;
            if (data == null || !data.TryGetValue("mesh", out var id) || (string)id != Path.GetFileName(stem)
                || !data.TryGetValue("rgba", out object rgba) || !(rgba is List<object> rows)
                || rows.Count == 0 || Convert.ToInt32(data["vertex_count"]) != rows.Count)
                throw new InvalidDataException($"Invalid color sidecar: {sidecar}");

            var positions = new List<Vector3>(rows.Count);
            var normals = new List<Vector3>(rows.Count);
            var uv = new List<Vector2>(rows.Count);
            var colors = new List<Color>(rows.Count);
            var triangles = new List<int>();
            foreach (string line in File.ReadLines(obj))
            {
                var p = line.Split(new[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
                if (p.Length == 0) continue;
                switch (p[0])
                {
                    case "v":
                        int i = positions.Count;
                        if (i >= rows.Count || !(rows[i] is List<object> c) || c.Count != 4 || p.Length != 7)
                            throw new InvalidDataException($"{obj}: malformed vertex {i}.");
                        var color = new Color(Number(c[0]), Number(c[1]), Number(c[2]), Number(c[3]));
                        // OBJ uses Python .4f and JSON uses NumPy float32 rounding. Allow one last-place step.
                        for (int k = 0; k < 4; ++k)
                            if (color[k] < 0f || color[k] > 1f || (k < 3 && Mathf.Abs(color[k] - Number(p[4 + k])) > 0.000101f))
                                throw new InvalidDataException($"{obj}: inconsistent color at vertex {i}.");
                        colors.Add(color);
                        positions.Add(new Vector3(-Number(p[1]), Number(p[2]), Number(p[3])));
                        break;
                    case "vn":
                        normals.Add(new Vector3(-Number(p[1]), Number(p[2]), Number(p[3])).normalized);
                        break;
                    case "vt":
                        uv.Add(new Vector2(Number(p[1]), Number(p[2])));
                        break;
                    case "f":
                        if (p.Length != 4) throw new InvalidDataException($"{obj}: expected triangles.");
                        // Mirror X and reverse winding for the Unity coordinate frame.
                        triangles.Add(Index(p[1], rows.Count));
                        triangles.Add(Index(p[3], rows.Count));
                        triangles.Add(Index(p[2], rows.Count));
                        break;
                }
            }
            if (positions.Count != rows.Count || uv.Count != rows.Count || normals.Count != rows.Count || triangles.Count == 0)
                throw new InvalidDataException($"{obj}: incomplete positions, UVs, normals or triangles.");

            string path = stem + "_vcol.asset";
            Mesh mesh = AssetDatabase.LoadAssetAtPath<Mesh>(path);
            bool create = mesh == null;
            if (create) mesh = new Mesh { name = Path.GetFileName(stem) + "_vcol" };
            else mesh.Clear(false);
            mesh.indexFormat = rows.Count > 65535 ? UnityEngine.Rendering.IndexFormat.UInt32 : UnityEngine.Rendering.IndexFormat.UInt16;
            mesh.SetVertices(positions);
            mesh.SetUVs(0, uv);
            mesh.SetNormals(normals);
            mesh.SetColors(colors);
            mesh.SetTriangles(triangles, 0);
            mesh.RecalculateTangents();
            if (create) AssetDatabase.CreateAsset(mesh, path);
            else EditorUtility.SetDirty(mesh);
            if (!AssetDatabase.Contains(mesh)) throw new IOException($"Cannot persist mesh at {path}.");

            var go = new GameObject(name);
            go.transform.SetParent(parent, false);
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            go.AddComponent<MeshRenderer>().sharedMaterial = material;
            Debug.Log($"[Asphalt] {obj}: {rows.Count} RGBA vertices, {triangles.Count / 3} triangles, {material.shader.name}");
            return go;
        }
    }
}
