using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Racing-specific 6-sector mileage optimization manager:
    /// - Keeps current sector + 2 lookahead sectors at full fidelity (shadows, decals, probes)
    /// - Downgrades opposite/behind sectors to preserve 8GB VRAM & GPU budget
    /// - Budgets dynamic shadow casting across 22-car packs by distance to hero camera
    /// - Dynamically gates main-straight PlanarReflectionProbe to main straight / pit zones (S0 / S5)
    /// </summary>
    public sealed class TrackSectorOptimizer : MonoBehaviour
    {
        [Serializable]
        public sealed class SectorRuntimeGroup
        {
            public int sectorId;
            public GameObject rootObject;
            public List<Renderer> propRenderers = new List<Renderer>();
            public List<DecalProjector> decals = new List<DecalProjector>();
            public List<ReflectionProbe> probes = new List<ReflectionProbe>();
            public List<Light> floodlights = new List<Light>();
        }

        [Header("References")]
        public TrackSpline trackSpline;
        public RaceGridManager raceGridManager;
        public PlanarReflectionProbe mainStraightPlanarProbe;
        public List<SectorRuntimeGroup> sectors = new List<SectorRuntimeGroup>();

        [Header("Optimization Policy")]
        public int lookaheadSectors = 2;
        public int maxShadowCastingCars = 8;
        public float carShadowDistanceM = 85.0f;

        private int _lastHeroSector = -1;
        private bool _probesGloballyAllowed = true;
        private bool _planarGloballyAllowed = true;
        private bool _nightLightsActive;
        private float _optimizationTimer;

        public void ConfigureGlobalGates(bool probesAllowed, bool planarAllowed, bool nightLightsOn)
        {
            _probesGloballyAllowed = probesAllowed;
            _planarGloballyAllowed = planarAllowed;
            _nightLightsActive = nightLightsOn;
            _lastHeroSector = -1;
        }

        public void AutoDiscoverSectors()
        {
            if (sectors.Count > 0)
            {
                return;
            }

            for (int s = 0; s < 6; s++)
            {
                GameObject secGo = GameObject.Find($"Sector_{s}");
                if (secGo == null)
                {
                    continue;
                }

                var grp = new SectorRuntimeGroup
                {
                    sectorId = s,
                    rootObject = secGo
                };

                var renderers = secGo.GetComponentsInChildren<Renderer>(true);
                for (int r = 0; r < renderers.Length; r++)
                {
                    // Track asphalt/kerbs always stay full-shadow; props/trees can be downgraded behind
                    if (!renderers[r].CompareTag("TrackSurface"))
                    {
                        grp.propRenderers.Add(renderers[r]);
                    }
                }

                grp.decals.AddRange(secGo.GetComponentsInChildren<DecalProjector>(true));
                grp.probes.AddRange(secGo.GetComponentsInChildren<ReflectionProbe>(true));
                grp.floodlights.AddRange(secGo.GetComponentsInChildren<Light>(true));
                sectors.Add(grp);
            }
        }

        public void UpdateOptimization(float heroTrackDistM, Vector3 cameraPos, bool forceUpdate = false)
        {
            if (trackSpline == null)
            {
                return;
            }

            _optimizationTimer += Time.unscaledDeltaTime;
            int currentSector = trackSpline.GetSectorAtDistance(heroTrackDistM);

            if (forceUpdate || currentSector != _lastHeroSector)
            {
                _lastHeroSector = currentSector;
                ApplySectorBudget(currentSector);
                UpdatePlanarProbeGate(currentSector);
            }

            // Refresh car shadow budgets at ~10 Hz to avoid per-frame overhead
            if (forceUpdate || _optimizationTimer >= 0.10f)
            {
                _optimizationTimer = 0.0f;
                UpdateCarShadowBudgets(cameraPos);
            }
        }

        private void ApplySectorBudget(int currentSector)
        {
            int totalSectors = Mathf.Max(trackSpline != null ? trackSpline.SectorCount : 6, 1);

            for (int i = 0; i < sectors.Count; i++)
            {
                SectorRuntimeGroup grp = sectors[i];
                int forwardDelta = (grp.sectorId - currentSector + totalSectors) % totalSectors;
                bool isActiveOrAhead = forwardDelta <= lookaheadSectors;
                bool isImmediateBehind = forwardDelta == totalSectors - 1;
                bool highPriority = isActiveOrAhead || isImmediateBehind;

                // Downgrade distant behind-sector prop shadows to conserve CSM & draw calls
                ShadowCastingMode propShadowMode = highPriority ? ShadowCastingMode.On : ShadowCastingMode.Off;
                for (int r = 0; r < grp.propRenderers.Count; r++)
                {
                    if (grp.propRenderers[r] != null)
                    {
                        grp.propRenderers[r].shadowCastingMode = propShadowMode;
                    }
                }

                // Disable decals on opposite side of circuit
                for (int d = 0; d < grp.decals.Count; d++)
                {
                    if (grp.decals[d] != null)
                    {
                        grp.decals[d].gameObject.SetActive(highPriority);
                    }
                }

                // Prioritize active & lookahead sector reflection probes
                for (int p = 0; p < grp.probes.Count; p++)
                {
                    ReflectionProbe rp = grp.probes[p];
                    if (rp == null) continue;
                    bool probeActive = _probesGloballyAllowed && highPriority;
                    rp.enabled = probeActive;
                    rp.importance = (grp.sectorId == currentSector) ? 20 : 10;
                }

                // Limit floodlight shadow casting to current & immediate ahead sector in night races
                for (int l = 0; l < grp.floodlights.Count; l++)
                {
                    Light fl = grp.floodlights[l];
                    if (fl == null || fl.type != LightType.Spot) continue;
                    fl.enabled = _nightLightsActive && (isActiveOrAhead || isImmediateBehind);
                    fl.shadows = (_nightLightsActive && forwardDelta <= 1) ? LightShadows.Soft : LightShadows.None;
                }
            }
        }

        private void UpdatePlanarProbeGate(int currentSector)
        {
            if (mainStraightPlanarProbe == null)
            {
                return;
            }

            // Main straight / pit complex resides in S0 and S5
            bool nearMainStraight = (currentSector == 0 || currentSector == 5 || currentSector == 1);
            bool shouldEnable = _probesGloballyAllowed && _planarGloballyAllowed && nearMainStraight;
            mainStraightPlanarProbe.enabled = shouldEnable;
        }

        private void UpdateCarShadowBudgets(Vector3 cameraPos)
        {
            if (raceGridManager == null || raceGridManager.Cars == null)
            {
                return;
            }

            var cars = raceGridManager.Cars;
            int shadowCount = 0;
            float maxDistSq = carShadowDistanceM * carShadowDistanceM;

            for (int i = 0; i < cars.Count; i++)
            {
                FormulaCarController car = cars[i];
                if (car == null) continue;

                float distSq = (car.transform.position - cameraPos).sqrMagnitude;
                bool castShadow = (i == 0) || (distSq <= maxDistSq && shadowCount < maxShadowCastingCars);
                car.SetShadowCastingEnabled(castShadow);
                if (castShadow)
                {
                    shadowCount++;
                }
            }
        }
    }
}
