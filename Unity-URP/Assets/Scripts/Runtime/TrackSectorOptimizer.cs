using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Racing-specific spatial optimization system:
    /// 1) Tracks lead car mileage across the 6 circuit sectors (S0..S5):
    ///    - Active + ahead sectors (current, current+1, current+2): full detail, shadows ON, pre-warmed probes.
    ///    - Behind sectors (current+3..current+5): downgrades distant trees & props (shadow casters off + low LOD).
    /// 2) CarLodDistanceManager: tiers rival car shadow & wheel fidelity by camera distance.
    /// </summary>
    public class TrackSectorOptimizer : MonoBehaviour
    {
        [Serializable]
        public class SectorRuntimeGroup
        {
            public int sectorId;
            public Transform sectorRoot;
            public Renderer[] distantPropRenderers;
            public LODGroup[] propLodGroups;
            public ReflectionProbe[] reflectionProbes;
            public Light[] sectorFloodlights;

            [NonSerialized] public ShadowCastingMode[] originalShadowModes;
            [NonSerialized] public bool isFullDetail = true;
        }

        [Header("Sector Optimization Settings")]
        public bool optimizationEnabled = true;
        public int sectorCount = 6;
        public int aheadFullDetailSectors = 2;
        public float behindFloodlightCullDistanceM = 210f;

        [Header("Car Distance Tier Thresholds (meters)")]
        public float carFullShadowDistanceM = 48f;
        public float carWheelShadowDistanceM = 95f;

        [Header("Scene Sector Bindings")]
        public List<SectorRuntimeGroup> sectors = new List<SectorRuntimeGroup>();

        private int m_LastActiveSector = -1;
        private bool m_ProbesExternallyDisabled;
        private bool m_KeepProbesWarm;
        private bool m_Initialized;

        public int ActiveSectorId => m_LastActiveSector;
        public int DowngradedPropRendererCount { get; private set; }

        private void Awake()
        {
            EnsureInitialized();
        }

        public void EnsureInitialized()
        {
            if (m_Initialized) return;

            if (sectors.Count == 0)
            {
                AutoDiscoverSectors();
            }

            for (int s = 0; s < sectors.Count; s++)
            {
                SectorRuntimeGroup group = sectors[s];
                if (group == null) continue;
                if (group.distantPropRenderers != null)
                {
                    group.originalShadowModes = new ShadowCastingMode[group.distantPropRenderers.Length];
                    for (int i = 0; i < group.distantPropRenderers.Length; i++)
                    {
                        group.originalShadowModes[i] = group.distantPropRenderers[i] != null
                            ? group.distantPropRenderers[i].shadowCastingMode
                            : ShadowCastingMode.On;
                    }
                }
            }

            m_Initialized = true;
        }

        public void AutoDiscoverSectors()
        {
            sectors.Clear();
            for (int s = 0; s < sectorCount; s++)
            {
                GameObject rootObj = GameObject.Find($"Sector_{s}");
                if (rootObj == null) continue;

                var propRenderers = new List<Renderer>();
                var renderers = rootObj.GetComponentsInChildren<Renderer>(true);
                for (int i = 0; i < renderers.Length; i++)
                {
                    string n = renderers[i].gameObject.name;
                    // Never downgrade road asphalt, kerbs, or barriers — only distant trees/props/grandstands
                    if (n.Contains("Tree") || n.Contains("Grandstand") || n.Contains("Billboard") || n.Contains("Prop"))
                    {
                        propRenderers.Add(renderers[i]);
                    }
                }

                sectors.Add(new SectorRuntimeGroup
                {
                    sectorId = s,
                    sectorRoot = rootObj.transform,
                    distantPropRenderers = propRenderers.ToArray(),
                    propLodGroups = rootObj.GetComponentsInChildren<LODGroup>(true),
                    reflectionProbes = rootObj.GetComponentsInChildren<ReflectionProbe>(true),
                    sectorFloodlights = rootObj.GetComponentsInChildren<Light>(true)
                });
            }
        }

        public void SetKeepProbesWarm(bool warm)
        {
            m_KeepProbesWarm = warm;
            for (int s = 0; s < sectors.Count; s++)
            {
                SectorRuntimeGroup g = sectors[s];
                if (g?.reflectionProbes == null) continue;
                for (int i = 0; i < g.reflectionProbes.Length; i++)
                {
                    if (g.reflectionProbes[i] != null)
                    {
                        g.reflectionProbes[i].enabled = !m_ProbesExternallyDisabled && (m_KeepProbesWarm || g.isFullDetail);
                    }
                }
            }
        }

        public void SetProbesExternallyDisabled(bool disabled)
        {
            m_ProbesExternallyDisabled = disabled;
            for (int s = 0; s < sectors.Count; s++)
            {
                SectorRuntimeGroup g = sectors[s];
                if (g?.reflectionProbes == null) continue;
                for (int i = 0; i < g.reflectionProbes.Length; i++)
                {
                    if (g.reflectionProbes[i] != null)
                    {
                        g.reflectionProbes[i].enabled = !disabled && (m_KeepProbesWarm || g.isFullDetail);
                    }
                }
            }
        }

        public void UpdateOptimization(FormulaCarController heroCar, RaceGridManager gridManager, Camera activeCamera, bool nightLightsOn)
        {
            EnsureInitialized();
            if (!optimizationEnabled || heroCar == null) return;

            int activeSector = Mathf.Clamp(heroCar.CurrentSectorId, 0, Mathf.Max(1, sectorCount) - 1);
            if (activeSector != m_LastActiveSector)
            {
                m_LastActiveSector = activeSector;
                ApplySectorWindow(activeSector, nightLightsOn, activeCamera);
            }

            UpdateCarLodDistances(gridManager, activeCamera);
        }

        public void ForceRefresh(FormulaCarController heroCar, RaceGridManager gridManager, Camera activeCamera, bool nightLightsOn)
        {
            m_LastActiveSector = -1;
            UpdateOptimization(heroCar, gridManager, activeCamera, nightLightsOn);
        }

        private void ApplySectorWindow(int currentSector, bool nightLightsOn, Camera activeCamera)
        {
            int count = Mathf.Max(1, sectorCount);
            int downgradedCount = 0;
            Vector3 camPos = activeCamera != null ? activeCamera.transform.position : Vector3.zero;

            for (int i = 0; i < sectors.Count; i++)
            {
                SectorRuntimeGroup g = sectors[i];
                if (g == null) continue;

                int aheadDelta = (g.sectorId - currentSector + count) % count;
                bool fullDetail = aheadDelta <= aheadFullDetailSectors;
                g.isFullDetail = fullDetail;

                // 1. Distant tree/prop shadow-caster culling in behind sectors
                if (g.distantPropRenderers != null && g.originalShadowModes != null)
                {
                    for (int r = 0; r < g.distantPropRenderers.Length; r++)
                    {
                        Renderer rend = g.distantPropRenderers[r];
                        if (rend == null) continue;
                        rend.shadowCastingMode = fullDetail ? g.originalShadowModes[r] : ShadowCastingMode.Off;
                        if (!fullDetail) downgradedCount++;
                    }
                }

                // 2. LOD forcing on behind-sector props to free vertex/triangle budget for cars ahead
                if (g.propLodGroups != null)
                {
                    for (int l = 0; l < g.propLodGroups.Length; l++)
                    {
                        LODGroup lg = g.propLodGroups[l];
                        if (lg == null) continue;
                        int lowestLod = Mathf.Max(0, lg.lodCount - 1);
                        lg.ForceLOD(fullDetail ? -1 : lowestLod);
                    }
                }

                // 3. Ahead corner Reflection Probe pre-warming & priority boosting
                if (g.reflectionProbes != null)
                {
                    for (int p = 0; p < g.reflectionProbes.Length; p++)
                    {
                        ReflectionProbe probe = g.reflectionProbes[p];
                        if (probe == null) continue;
                        probe.enabled = !m_ProbesExternallyDisabled && (m_KeepProbesWarm || fullDetail);
                        probe.importance = aheadDelta == 0 ? 3 : (aheadDelta == 1 ? 2 : 1);
                    }
                }

                // 4. Night floodlight distance culling in far-behind sectors
                if (g.sectorFloodlights != null)
                {
                    for (int f = 0; f < g.sectorFloodlights.Length; f++)
                    {
                        Light fl = g.sectorFloodlights[f];
                        if (fl == null || fl.type != LightType.Spot) continue;
                        if (!nightLightsOn)
                        {
                            fl.enabled = false;
                            continue;
                        }
                        bool keepOn = fullDetail || (activeCamera != null && Vector3.Distance(camPos, fl.transform.position) < behindFloodlightCullDistanceM);
                        fl.enabled = keepOn;
                    }
                }
            }

            DowngradedPropRendererCount = downgradedCount;
        }

        private void UpdateCarLodDistances(RaceGridManager gridManager, Camera activeCamera)
        {
            if (gridManager == null || activeCamera == null) return;
            IReadOnlyList<FormulaCarController> cars = gridManager.ActiveCars;
            Vector3 camPos = activeCamera.transform.position;

            for (int i = 0; i < cars.Count; i++)
            {
                FormulaCarController car = cars[i];
                if (car == null) continue;

                float dist = Vector3.Distance(camPos, car.transform.position);
                bool fullShadows = dist <= carFullShadowDistanceM || car == gridManager.HeroCar;
                bool wheelShadows = dist <= carWheelShadowDistanceM || car == gridManager.HeroCar;
                car.SetDistanceLodTier(fullShadows, wheelShadows);
            }
        }
    }
}
