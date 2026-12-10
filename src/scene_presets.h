#pragma once

// Shared scene presets (design 7.1 "preset"): the single source for the
// camera and render quality defaults of the deployed models. Console's
// `preset` command and the render server's POST /api/sessions both read
// this table, so a calibrated view cannot drift between CLI and server.
//
// Each preset may also carry a calibrated lighting/grade "rig" (the
// RENDER_* values that a delivery render was tuned with). applyPresetRig()
// installs those values as process defaults when the preset is selected:
//   priority: explicit env var  >  preset rig  >  built-in default
// so ad-hoc experiments via the environment still win, and a preset alone
// reproduces the calibrated look (previously those values lived only in
// scripts/ and README prose — running the engine without them silently
// produced an uncalibrated image).
#include "camera.h"
#include "render_config.h"

#include <cstdlib>
#include <cstring>
#include <set>
#include <string>
#include <vector>

struct ScenePreset {
    Camera camera;
    int spp = 0, width = 0, height = 0;
    float exposure = 1.0f, warmTint = 1.0f, saturationBoost = 1.0f;
    int maxDepth = 0;                // 0 = engine default (16)
    const char* modelFbx = nullptr;  // recommended FBX (create-model hint)
    const char* skyFile = nullptr;   // recommended HDRI (create-model hint)
    const char* note = nullptr;      // one-line description of the look
    const char* const* rigEnv = nullptr;  // "NAME=VALUE" list, nullptr-terminated
    // Position-aware rig profile (bistro combined scene): when set and the
    // active camera is OUTSIDE the indoor box, the server renders with this
    // profile instead of rigEnv. The profiles ride the task data channel
    // (parsed here, never via setenv — HTTP threads must not mutate the
    // process env, see render_server::run's startup-rig constraint).
    // Load-time knobs (sky tint/scale, FIXTURE_GAIN) stay in rigEnv only:
    // the scene is resident and cannot re-bake per view.
    const char* const* rigEnvOutdoor = nullptr;
    // Indoor auto-exposure tier (optional, browser remote viewing): when the
    // active camera is inside [indoorMin, indoorMax] the display exposure
    // blends up to indoorExposure (smoothstep over indoorMargin metres around
    // the box), so a dim interior and a bright exterior can share one orbit.
    // indoorExposure 0 = tier disabled. The CLIENT computes the blend per
    // render submission and sends `exposure` (display-only, never resets the
    // accumulation); the server only publishes the parameters.
    float indoorExposure = 0.0f;
    float indoorMin[3] = {0.0f, 0.0f, 0.0f};
    float indoorMax[3] = {0.0f, 0.0f, 0.0f};
    float indoorMargin = 1.5f;
    // Walk-in entry aperture (optional): the one opening in the front wall
    // the wheel fly-dolly is allowed to pass through — the bistro door glass.
    // A zero-min/zero-max box means "no guided entry". Published to the
    // client, which keeps the approach rail inside it and uses it as the
    // only wall hole for collision.
    float entryMin[3] = {0.0f, 0.0f, 0.0f};
    float entryMax[3] = {0.0f, 0.0f, 0.0f};
};

// Parsed rig profile: the subset of RENDER_* keys that must switch per
// camera position (physical + display-grade knobs that are NOT load-time).
// Keys absent from the list keep their neutral defaults.
struct RigProfile {
    bool valid = false;
    RenderConfig config;
};

inline RigProfile parseRigProfile(const char* const* rigEnv) {
    RigProfile p;
    if (!rigEnv) return p;
    p.valid = true;
    for (const char* const* kv = rigEnv; *kv; ++kv)
        applyRigEntry(p.config, *kv);
    return p;
}

// Read one "NAME=VALUE" entry out of a rig list (nullptr when absent).
// Shared by hosts that need a preset default the RenderConfig does not carry
// (delivery plate spp/depth/NEE/adaptive publishing).
inline const char* presetRigValue(const char* const* rigEnv, const char* name) {
    if (!rigEnv || !name) return nullptr;
    const size_t len = std::strlen(name);
    for (const char* const* kv = rigEnv; *kv; ++kv)
        if (std::strncmp(*kv, name, len) == 0 && (*kv)[len] == '=')
            return *kv + len + 1;
    return nullptr;
}

// ---- Calibrated rigs (values match the recorded delivery render logs) ----

// Interior delivery (2026-09-14 render_20260914_100729.png): the delta sun
// through the windows is the room's main direct light (without it the
// direct-diffuse AOV drops ~20x) and FIXTURE_GAIN=2.0 rebalances the
// per-triangle textured emission (audit 13.4).
// Interior delivery rig, calibrated 2026-12-05 against the two official
// Falcor plates (reference/official_bistro_interior{1,2}.png). The official
// pyscene (models/Bistro_v5_2/BistroInterior_Wine.pyscene) is emissive-only
// (emissiveFactor x1000, no sun/sky), so the old window-sun rig is gone.
//   - SUN_INT=0: any sun through the windows paints stripes the plates lack.
//   - FIXTURE_GAIN=1: the x2 gain existed to undo the pow5 emission-map
//     decode; with the true sRGB 2.2 decode it overexposed the fixtures.
//   - EMI_LOBE=1, UNIFORM=0, AXIS=0: Falcor Lambert emitter — emission
//     weighted by each emitter triangle's own normal (no upward leak through
//     the shade tops; the -Y axis trick over-lit the canopy).
//   - TONEMAP=aces + OIDN: the 480p calibration (README 13.24) matches the
//     plate's global median/mean exactly at exposure 0.85.
//   - WINE_FIDELITY=1: pyscene-authored glass/liquid optics (ior 1.55/1.33,
//     per-meter wine/beer extinction) — the bottles are otherwise clear.
inline const char* const kInteriorRig[] = {
    "RENDER_SUN_INT=0",
    "RENDER_FIXTURE_GAIN=1.0",
    "RENDER_EMI_LOBE=1",
    "RENDER_EMI_UNIFORM=0",
    "RENDER_EMI_AXIS=0",
    "RENDER_FIXTURE_EMI_GAMMA=2.2",
    "RENDER_WINE_FIDELITY=1",
    // Von Kries gray-world WB. 0.25 measured on the final fidelity frame
    // (composite repost, 320 spp): R/B 1.410 -> 1.365 (official 1.356),
    // sat 0.303 -> 0.285 (official denoised 0.285, raw 0.291). 0.1 left the
    // frame at R/B 1.39 (the pyscene glass changed the frame since the
    // 0.1 simulation).
    "RENDER_WB_STRENGTH=0.25",
    // Display-domain luma S-curve, quantile-matched to a lightly denoised
    // official plate (denoising the plate barely moves its percentiles, so
    // the contrast is real, not grain): our p10/p90 0.156/0.557 ->
    // 0.124/0.574 vs official 0.124/0.574, median held at 0.330.
    // 16-pt monotone cubic fitted on the delivered 4096-spp composite
    // (interior_composite_fit.py --fit, 2026-12-06; re-fitted after the
    // glass sheen-mode-2 re-render): pre-curve p50/p75/p90 0.346/0.491/0.575
    // -> 0.332/0.494/0.576 (official sigma-1.2 denoised 0.332/0.494/0.576),
    // R/B 1.355 vs official 1.356.
    "RENDER_CURVE=0.057,0.034 0.079,0.049 0.102,0.066 0.135,0.094 "
    "0.164,0.126 0.194,0.160 0.226,0.196 0.285,0.267 0.346,0.332 "
    "0.406,0.407 0.491,0.494 0.536,0.536 0.575,0.576 0.622,0.622 "
    "0.740,0.742 0.919,0.933",
    "RENDER_TONEMAP=aces",
    "RENDER_OIDN=1",
    // Thin-glass calibration (2026-12-06, README 13.24 addendum): the plates
    // render the authored-alpha glass as near-invisible transmission plus
    // crisp lamp sparkles and white rims (Falcor-faithful opacity blend,
    // sheen mode 2), not as Fresnel mirrors of the dark room.
    "RENDER_GLASS_THIN=1",
    "RENDER_GLASS_ENV=0.5",
    "RENDER_GLASS_SHEEN_MODE=2",
    // Per-crossing transmission 0.953 reproduces the official alpha
    // (1 - 0.0613 = 0.9387) against our 0.985 pass-through.
    "RENDER_GLASS_TRANSMISSION=0.953",
    // Jar contents: matte (the authored 0.737 gloss map reads glossy in
    // ours) and 0.85 albedo — the plates' jar interiors are deep roasted
    // brown where ours rendered pale tan under the same lamps.
    "RENDER_JAR_ROUGH=1.0",
    "RENDER_JAR_ALBEDO=0.85",
    // Uniform specular environment for metals (reference-style IBL): the
    // enclosed room's traced reflections leave the Brushed_Metal counter and
    // bar taps ~3x darker than the plates. Metals only, weight damped for
    // smooth mirrors (0.65 + 0.35*rough) inside the kernel.
    "RENDER_SPEC_IBL=0.35",
    // Push normal-map sampling 2.5 mips down: at 1:1 the plates show wall
    // stucco/wood micro-relief that our base LOD filtered away.
    "RENDER_NORMAL_LOD_BIAS=2.5",
    nullptr,
};

// Plate-2 look: same interior rig, but its own display curve quantile-matched
// against official_bistro_interior2.png on the final composite (2026-12-06,
// re-fitted after the glass sheen-mode-2 re-render: pre-curve p50/p75/p90
// 0.377/0.651/0.855 -> 0.382/0.674/0.920, official 0.382/0.673/0.920,
// R/B 1.224 vs official 1.207). Plate 1 keeps the kInteriorRig curve, which
// would leave plate 2's midtones ~7% dark.
inline const char* const kInterior2Rig[] = {
    "RENDER_SUN_INT=0",
    "RENDER_FIXTURE_GAIN=1.0",
    "RENDER_EMI_LOBE=1",
    "RENDER_EMI_UNIFORM=0",
    "RENDER_EMI_AXIS=0",
    "RENDER_FIXTURE_EMI_GAMMA=2.2",
    "RENDER_WINE_FIDELITY=1",
    // Plate 2 is slightly warmer than the plate-1 rig can express with the
    // shared 0.25 strength; 1.0 lands global R/B 1.244->1.231 (official
    // 1.207) and sat 0.240->0.233 (0.228) with identical tone percentiles.
    "RENDER_WB_STRENGTH=1.0",
    "RENDER_CURVE=0.021,0.005 0.035,0.014 0.055,0.027 0.100,0.075 "
    "0.147,0.128 0.189,0.173 0.229,0.213 0.288,0.288 0.377,0.382 "
    "0.476,0.490 0.651,0.673 0.779,0.831 0.855,0.920 0.919,0.967 "
    "1.000,1.000",
    "RENDER_TONEMAP=aces",
    "RENDER_OIDN=1",
    "RENDER_GLASS_THIN=1",
    "RENDER_GLASS_ENV=0.5",
    "RENDER_GLASS_SHEEN_MODE=2",
    "RENDER_GLASS_TRANSMISSION=0.953",
    "RENDER_JAR_ROUGH=1.0",
    "RENDER_JAR_ALBEDO=0.85",
    "RENDER_SPEC_IBL=0.35",
    "RENDER_NORMAL_LOD_BIAS=2.5",
    nullptr,
};

// Combined interior+exterior bistro rig (web viewer + gallery).
//
// 2026-12-03: the SHARED (process-env) knobs below now carry the daylight
// delivery calibration (kDaylightRig), because the browser exterior must
// match output_gpu/delivery_wf_k2/render_20261201_223823.png. Encode-time
// knobs (CURVE / AO* / BLOOM) and load-time knobs (SKY_TINT, MENU glass,
// streetlight metal, foliage) are process-global and cannot switch per
// view, so this list is the one place they are set. The exterior's
// per-view profile (kCombinedStreetRig) overrides everything RenderConfig
// can carry (sun/indirect/emission/WB/sat/split/mip/aniso/lod/bloom).
//
// The interior keeps its calibrated delta sun through the windows + fixture
// gain; per-view it is driven by this list (indoor profile) and the client's
// indoor exposure tier. Deliberately NOT inherited from kDaylightRig:
// RENDER_INTERIOR_BLOCKER (the combined scene has a real interior behind the
// windows) and RENDER_LAMP_TINT/GAIN (load-time bake; the fixtures are the
// interior's main light — the street's EMISSION_SCALE=0.008 dims them).
inline const char* const kCombinedRig[] = {
    "RENDER_SUN_AZ=90",
    "RENDER_SUN_EL=12",
    "RENDER_SUN_INT=85",
    "RENDER_SUN_TINT=1.03 0.85 0.70",
    "RENDER_FIXTURE_GAIN=2.0",
    "RENDER_SKY_SCALE=3.0",
    // Neutral daylight sky tint (was the blue street push 0.88/0.95/1.12):
    // the delivery path measured B/G 0.98 with neutral vs 1.07 (blue
    // shadows) with the old push. Load-time bake, shared by both views;
    // the interior's cool window counterlight barely notices.
    "RENDER_SKY_TINT=0.82 0.94 1.18",
    "RENDER_SKY_HORIZON=0.5",
    "RENDER_SKY_HTRANS=0.6",
    "RENDER_SKY_FOCUS_DIM=0.999",
    "RENDER_SKY_FOCUS_CONE=12",
    "RENDER_TONEMAP=aces",
    "RENDER_WB_STRENGTH=0.5",
    "RENDER_SATURATION=1.8",
    "RENDER_SPLIT_KEY=sun",
    "RENDER_SPLIT_WARM=0.08",
    "RENDER_SPLIT_COOL=0",
    // Delivery luma curve (quantile transport, README 13.16): lifts the
    // midtones the old combined S-curve crushed (0.4->0.27). Shared env.
    // 2026-12-07: browser exterior now carries the delivery curve1
    // (kDaylightRig); the indoor tier keeps its own exposure compensation.
    "RENDER_CURVE=0.023,0.010 0.031,0.015 0.044,0.023 0.073,0.044 0.107,0.074 0.139,0.112 0.171,0.155 0.227,0.247 0.290,0.349 0.404,0.466 0.649,0.606 0.751,0.776 0.811,0.865 0.843,0.899 0.930,0.942 0.991,0.948",
    "RENDER_AO=1",
    // Delivery shadow fill: AO strength 0.50 and radius scaled to the
    // 480p-calibrated world footprint (README 13.15). Both encode-time env.
    "RENDER_AO_STRENGTH=0.50",
    "RENDER_AO_RES_SCALE=1",
    // Delivery look: bloom off (the Clum>=1 threshold fires on the sunlit
    // street and the multi-scale glow washed the frame).
    "RENDER_BLOOM=0",
    // P0 texture clarity: analytic-LOD trilinear mips + 4-tap anisotropic
    // filtering along the coarse axis (street floor HF 0.26 -> 0.33 of the
    // official plate; facade/awning unchanged). Off = byte-identical legacy.
    "RENDER_MIPMAP=1",
    "RENDER_ANISO=4",
    // Conservative LOD bias: the 540p viewer tier amplifies prefiltering
    // (floor/Vespa soften); 0.75 keeps ~the level-0 detail at that tier
    // while still removing the grazing-angle aliasing at 1080p+.
    "RENDER_LOD_SCALE=0.75",
    "RENDER_DENOISE=1",
    "RENDER_OIDN=1",
    // Delivery detail transfer is OFF (the 2.0 gain over-sharpened the
    // shadowed cobbles/facade vs the official plate, README 13.16). Keeps
    // the browser preview consistent with the delivery frame.
    "RENDER_DENOISE_DETAIL=0",
    "RENDER_DENOISE_DETAIL_SCALES=3",
    "RENDER_DENOISE_DETAIL_DECAY=0.7",
    "RENDER_DENOISE_NOISE_TARGET=0.12",
    // Delivery material fixes (load-time factor bakes + encode-time metal
    // knob). These materials only exist on the exterior street; the combined
    // interior is unaffected in practice.
    "RENDER_MENU_GLASS_SPEC=0.3",
    "RENDER_MENU_GLASS_OPACITY=0.99",
    "RENDER_MENU_SIGN_INDIRECT_SCALE=0.55",
    "RENDER_STREETLIGHT_METAL_GAIN=0.50",
    "RENDER_STREETLIGHT_METAL_TINT=1.02 0.96 0.86",
    "RENDER_METAL_INDIRECT_SCALE=0.72",
    // Foliage P0/P1: per-pixel leaf albedo transform + coverage-aware
    // transmission (the leaf cards' material factor is white, so a
    // factor-side scale is a no-op). Same values as the delivery rig.
    "RENDER_FOLIAGE_ALBEDO=0.32",
    "RENDER_FOLIAGE_SAT=1.30",
    "RENDER_FOLIAGE_TINT=0.90 0.97 1.08",
    "RENDER_LEAF_TRANSMISSION=0.20",
    "RENDER_FOLIAGE_NORMAL_BEND=0.25",
    "RENDER_FOLIAGE_ROUGH_MIN=0.55",
    "RENDER_FOLIAGE_SPEC=0.50",
    "RENDER_ADAPTIVE_SPP=1",
    "RENDER_ADAPTIVE_MIN=48",
    "RENDER_ADAPTIVE_THRESH=0.02",
    "RENDER_ADAPTIVE_CHECK=8",
    // 2026-12-07 exterior round: the street's per-material indirect/albedo
    // fixes (load-time; these materials exist only on the exterior). Same
    // values as kDaylightRig; the combined interior is untouched.
    "RENDER_MAT_INDIRECT=MASTER_Wood_Painted3:0.55;Balcony_Trims:0.6;Balcony_Ornaments:0.5;Vespa:0.85;Paris_Table:0.7;Pavement_Cobblestone_Wet:1.15;MASTER_Glass_Exterior:0.30",
        // 2026-12-07 second 1920 pass (masked forensics on the final composite):
    // sunlit plaza brick 1.355x (albedo 0.65), the window-glass street/sky
    // reflection 3.3x the plate's near-black panes (spec lobe 0.35), terrace
    // tables 1.197x (0.55), basket flowers 1.287x + oversaturated (0.6).
    // facadeWood itself landed 0.990, vespaBody 1.020, basketBowl 1.014.
    "RENDER_MAT_ALBEDO=Paris_Table:0.50;Awnings_Fabric:1.0,0.92,1.6;Pavement_Brick:0.45;Foliage_Paris_Flowers:0.5",
    "RENDER_MAT_SPEC=Vespa:0.6;MASTER_Glass_Exterior:0.35",
    nullptr,
};

// Outdoor (street) profile for the combined bistro preset — parsed into a
// RigProfile and delivered per render via the task data channel (never via
// setenv). This is the per-view subset of the daylight delivery rig
// (kDaylightRig): sun/indirect/emission/WB/saturation/split/bloom plus the
// texture-filter knobs. Shared encode/load-time knobs (CURVE, AO*, SKY_*,
// foliage, MENU/metal) live in kCombinedRig because they are process-global.
// Calibrated 2026-12-03 against output_gpu/delivery_wf_k2.
inline const char* const kCombinedStreetRig[] = {
    "RENDER_SUN_AZ=-50",
    "RENDER_SUN_EL=55",
    // 2026-12-03 recalibration AFTER the server sky-CDF fix: the combined
    // BVH (interior shell included) has more occluders than the standalone
    // delivery scene, so the same daylight values read ~10% darker. A/B:
    // (sun14/ind0.52/exp0.65) median 0.325; (16/0.75/0.70) 0.424; the
    // installed (15/0.63/0.675) lands on the delivery 0.362. The delivery
    // mode itself keeps kDaylightRig's 14/0.52/0.65 and is byte-identical
    // to the CLI.
    "RENDER_SUN_INT=15",
    // 2026-12-07 exterior round: the street carries its own (cooler) sun
    // tint; the shared kCombinedRig keeps the indoor-calibrated warm one.
    "RENDER_SUN_TINT=1.00 0.92 0.84",
    "RENDER_EMISSION_SCALE=0.008",
    "RENDER_INDIRECT_SCALE=0.51",
    "RENDER_WB_STRENGTH=0.7",
    "RENDER_SATURATION=1.8",
    "RENDER_SPLIT_KEY=sun",
    "RENDER_SPLIT_WARM=0.04",
    "RENDER_SPLIT_COOL=0",
    // Street lamps off in daylight; the delivery frame disables bloom.
    "RENDER_BLOOM=0",
    // P0 texture clarity — MUST be repeated here: the outdoor profile is a
    // self-contained parse (the task carries only its keys), and the street
    // is exactly the view whose grazing floor needs the aniso mips.
    "RENDER_MIPMAP=1",
    "RENDER_ANISO=4",
    // Viewer-tier LOD bias (delivery uses the default 1.0 at 1920). Keep
    // 0.75 for the 540-960p browser so the floor/Vespa do not soften.
    "RENDER_LOD_SCALE=0.75",
    nullptr,
};

// Daylight exterior calibration baseline (pre-UV fix; README 13.6/13.10/
// 13.13; one-click repro scripts/render_bistro_official_match.sh).
// Real-daylight yaw-rotated qwantani HDRI + warm delta sun + ACES +
// sun-keyed split-tone + adaptive sampling. The v11 band LUT was removed
// 2026-11-25 (fitted on mirrored FBX UVs); re-fit after re-rendering.
inline const char* const kDaylightRig[] = {
    "RENDER_SKY_SCALE=3.0",
    // 2026-12-06 exterior round: bluer sky (the official's sky-lit shadow
    // reads R/B 0.78 on the sidewalk where ours sat 1.13; scale 2.3 -> 3.0
    // and tint -> cool blue lifted the shadowed street to 0.96x while the
    // per-material levers below pulled the bounce-fed facade down).
    "RENDER_SKY_TINT=0.82 0.94 1.18",
    "RENDER_SKY_HORIZON=0.5",
    "RENDER_SKY_HTRANS=0.6",
    "RENDER_SKY_FOCUS_DIM=0.999",
    "RENDER_SKY_FOCUS_CONE=12",
    "RENDER_EMISSION_SCALE=0.008",
    "RENDER_SUN_AZ=-50",
    "RENDER_SUN_EL=55",
    "RENDER_SUN_INT=14",
    // 2026-12-06: cooler sun. The old (1.03,0.85,0.70) gold pushed every
    // sunlit surface warm (global R/B 1.175 vs the plate's 1.019; the
    // sunlit terrace wood read R/B 1.69 vs 1.19). (1.00,0.92,0.84) + WB 0.6
    // lands global R/B 1.046 at 480p.
    "RENDER_SUN_TINT=1.00 0.92 0.84",
    "RENDER_TONEMAP=aces",
    "RENDER_DENOISE=1",
    "RENDER_SATURATION=1.8",
    "RENDER_WB_STRENGTH=0.45",
    "RENDER_SPLIT_KEY=sun",
    "RENDER_SPLIT_WARM=0.04",
    "RENDER_SPLIT_COOL=0",          // no extra blue in the shade
    // Shadow fill (2026-11-28). Shadowed pixels are 87-94% indirect (Id), yet
    // this rig scaled ALL depth>=1 contributions (sky ambient included) by
    // 0.48 and ran AO at the 0.6 default, so the shaded side read ~9% dark vs
    // the plate (480/320 abs: shadow p10 0.058 vs 0.067, p75 0.343 vs 0.399,
    // mean 0.246 vs 0.272) while the sunlit side was 7% BRIGHTER (0.892 vs
    // 0.835) — i.e. too much contrast, not a global exposure miss.
    // A/B (480/320, adaptive off so energyGain=1): 0.52/0.50 lands shadow
    // mean 0.259, p10 0.065, p75 0.359, global median 0.336 (was 0.319);
    // 0.55/0.45 overshoots the lower mid (global P25 0.201 vs plate 0.163).
    // Sunlight is untouched, so this only raises bounced/ambient light and
    // adds no blue (SPLIT_COOL stays 0).
    // 2026-12-06 exterior round: 0.52 -> 0.42 with the per-material
    // RENDER_MAT_INDIRECT list below. The global number cannot be the only
    // lever because the official splits shadow lighting by orientation:
    // sky-facing pavement reads 0.83x of its plate while vertical bounce-fed
    // walls read 1.87x. Bounce down globally, materials that are pure sky
    // light back up per-material.
    "RENDER_INDIRECT_SCALE=0.42",
    "RENDER_AO_STRENGTH=0.50",
    // Daylight look: bloom off (the Clum>=1 threshold fires on the sunlit
    // street and the multi-scale glow washed the lamps/signs), and the
    // interior blocker fills the empty shell behind the windows.
    "RENDER_BLOOM=0",
    "RENDER_INTERIOR_BLOCKER=1",
    // Street lamps off in daylight (the plate's lanterns are amber glass lit
    // by ambient): dim the emission. The lantern hue now comes from the
    // amber emission map decoded at gamma 2.2 (gpu_scene.cpp, 2026-11-29);
    // the G/B lift finishes the match to the plate's lantern color
    // (mean R/G 1.47, R/B 2.73 vs official 1.44 / 2.78). The old (1,2.3,8)
    // compensated a pow5 crush that no longer exists.
    "RENDER_LAMP_TINT=1.0 1.75 4.5",
    "RENDER_LAMP_GAIN=0.15",
    // Foliage (P0/P1, 2026-11-26): the leaf cards' material factor is white,
    // so these now run PER PIXEL on the sampled albedo in the kernel (the
    // factor-side version was a no-op on the neon-green texture). Measured
    // against the plate's hanging baskets: ours sat 22% of pixels with
    // G>0.6 vs the plate's 8% and were slightly LESS saturated (0.27 vs
    // 0.35) — the plastic look is blown leaf highlights, not excess chroma.
    // So: darken (0.45), restore chroma lost to 480p mip filtering (1.30;
    // 1.5 measured marginally better at 480p but risks oversaturation at
    // the 1080p delivery), mild cool tint. The 0.20 thin-sheet transmission
    // switches canopy shadows to coverage-aware
    // (T *= (1-alpha)+alpha*transmission per card), so filtered canopies
    // self-shadow smoothly instead of leaking all the sun through
    // mip-averaged "holes".
    "RENDER_FOLIAGE_ALBEDO=0.32",
    "RENDER_FOLIAGE_SAT=1.30",
    "RENDER_FOLIAGE_TINT=0.90 0.97 1.08",
    "RENDER_LEAF_TRANSMISSION=0.20",
    // P3 foliage shading: cards are flat planes, so a low texture roughness
    // gives one uniform sharp highlight per card and same-oriented normals
    // make the canopy shade as a set of planes. Tilt the normal toward +Y,
    // floor the roughness and halve the specular.
    "RENDER_FOLIAGE_NORMAL_BEND=0.25",
    "RENDER_FOLIAGE_ROUGH_MIN=0.55",
    "RENDER_FOLIAGE_SPEC=0.50",
    // P2 material fix (2026-11-27): the right lamp post and the hanging-basket
    // bowl are the SAME Streetlight_Metal material (G-buffer metallic 0.99,
    // rough 0.74), not Plantpots/UV. P0: their brightness is 87% indirect and
    // Fresnel-grazing dominated, so a baseColor tint only moved 8%. 960/64 A/B
    // vs the official plate: indirect scale 1.0 -> lamp 0.396 / basket 0.316,
    // 0.6 -> 0.265/0.179, official 0.307/0.221; 0.72 hits both. The baseColor
    // tint brings R/B 1.19 -> 1.35 (official post 1.30). Applied to rough
    // metals only (metallic>0.9, roughness>0.6), CPU and GPU post paths.
    // 2026-11-28: gain 0.68 -> 0.57. The shadow-fill change (INDIRECT 0.48 ->
    // 0.52) lifted this 98%-indirect metal ~10%, landing it at +9% vs the plate
    // (960/320 abs: 0.261 vs 0.239, 480/320 0.268 vs 0.248); 0.57 puts it back
    // on target while the 0.72 rough-metal indirect scale is unchanged.
    // 2026-12-06: 0.57 -> 0.50 with the cooler sun/sky (bowl masked ratio
    // 1.17 -> 1.085 at 480/320).
    "RENDER_STREETLIGHT_METAL_GAIN=0.50",
    "RENDER_STREETLIGHT_METAL_TINT=1.02 0.96 0.86",
    "RENDER_METAL_INDIRECT_SCALE=0.72",
    // 2026-12-06 exterior round, per-material indirect/albedo (the generic
    // RENDER_MAT_* levers in model.cpp). Zone forensics vs the plate:
    //   MASTER_Wood_Painted3 (the green facade, 44% of the facade zone,
    //     100% Id): 1.868x too bright -> 0.60 lands masked 0.90;
    //   Balcony_Trims/Ornaments (topStrip 1.22-1.35x): 0.60/0.50;
    //   Vespa body (masked 1.229x, washed blue): indirect 0.85 + spec 0.6
    //     -> masked 1.059, R/B 0.467 vs 0.492, sat 0.454 vs 0.465;
    //   Pavement_Cobblestone_Wet (sky-lit shadow, masked 0.833x): 1.15
    //     -> 0.963;
    //   Paris_Table_Terrace (sunlit wood, masked 1.373x): albedo 0.75 +
    //     indirect 0.8 (weak response, accepted residual);
    //   Awnings_Fabric (R/B 3.4 vs 2.41): cool-red tint (1.0,0.95,1.25),
    //     partial fix (light hue, not albedo, dominates).
    "RENDER_MAT_INDIRECT=MASTER_Wood_Painted3:0.55;Balcony_Trims:0.6;Balcony_Ornaments:0.5;Vespa:0.85;Paris_Table:0.7;Pavement_Cobblestone_Wet:1.15;MASTER_Glass_Exterior:0.30",
        // 2026-12-07 second 1920 pass (masked forensics on the final composite):
    // sunlit plaza brick 1.355x (albedo 0.65), the window-glass street/sky
    // reflection 3.3x the plate's near-black panes (spec lobe 0.35), terrace
    // tables 1.197x (0.55), basket flowers 1.287x + oversaturated (0.6).
    // facadeWood itself landed 0.990, vespaBody 1.020, basketBowl 1.014.
    "RENDER_MAT_ALBEDO=Paris_Table:0.50;Awnings_Fabric:1.0,0.92,1.6;Pavement_Brick:0.45;Foliage_Paris_Flowers:0.5",
    "RENDER_MAT_SPEC=Vespa:0.6;MASTER_Glass_Exterior:0.35",
    // P0 texture filtering: the daylight path historically omitted these, so
    // every street-level texture was sampled bilinear-only (aliasing at
    // grazing angles, detail shimmer). Same chain the combined rigs use.
    "RENDER_MIPMAP=1",
    "RENDER_ANISO=4",
    "RENDER_AO=1",
    // P1 (2026-11-27): AO radius is calibrated on the 480x265 canvas; this
    // scales it by height/265 so 960 proxies and the 1920 delivery see the
    // same world footprint (README 13.15; 1920 was ~0.033 luma brighter).
    // Deliberately daylight-only so the interior/combined calibs are untouched.
    "RENDER_AO_RES_SCALE=1",
    "RENDER_OIDN=1",
    // MENU glass cover (MenuSign_02_Glass, id 47): in the standalone exterior
    // there is no interior behind this small wall sign, so a dielectric glass
    // (ior 1.5, opacity<0.99) transmits the HDRI sky and the pane glows bright
    // blue/white — 3.19x the official plate (0.351 vs 0.110). Same root cause
    // as the Q1 window fix (gpu_scene.cpp); windows are saved by the interior
    // blocker, this sign is not. >=0.99 flips isDielectric false -> opaque dark
    // panel (0.220), the closest match available without modeling a back face.
    // Any value in (0,0.99) looks identical (Fresnel only sees ior), so 0.1 was
    // the worst choice. specScale 0.3 keeps the dark panel from catching sky.
    "RENDER_MENU_GLASS_SPEC=0.3",
    "RENDER_MENU_GLASS_OPACITY=0.99",
    // MENU chalkboard (MenuSign_01, id 48). It is 97% indirect-lit (AOV 480/64:
    // Dd+Ds 0.3%, sunmask 0) yet renders 1.63x the plate (0.429 vs 0.263); the
    // facade GI is over-bright. Scaling this material's first-hit indirect AOVs
    // (CPU render.cpp / GPU trace kernel) lands the board at 0.260 vs 0.263
    // without dimming the white lettering via albedo. Only this material moves.
    "RENDER_MENU_SIGN_INDIRECT_SCALE=0.55",
    // P2b (2026-11-27): the 2.0 detail re-injection over-sharpened the
    // shadowed cobbles (1:1 white speckle) and the facade/awning vs the
    // official plate. 960/64 + 1920/64 A/B: detail 0 lowers the cobble HF
    // 18% (delivery-scale), facade 7%, awning 8%; global median
    // 0.3646->0.3603 (official 0.3483). LOD 1.25 also softens but darkens the
    // global median 0.025 (rejected). Detail 0 is the tone-neutral lever.
    "RENDER_DENOISE_DETAIL=0",
    "RENDER_DENOISE_DETAIL_SCALES=3",
    "RENDER_DENOISE_DETAIL_DECAY=0.7",
    "RENDER_DENOISE_NOISE_TARGET=0.12",
    // 2026-11-26 recalibration on the NEW rig (neutral sky tint, blocker,
    // lamps dimmed/amber, muted foliage): 480p/320spp base frames at four
    // exposures, then TWO curve families fitted with the ENGINE's
    // interpolation (Fritsch-Carlson cubic + Rec.601 luma):
    //   - 7-knot Nelder-Mead against global stats + zone medians: matches the
    //     medians but buys it with a flat 0.25-0.5 plateau (20% of pixels
    //     collapse to one tone) — rejected;
    //   - 1D quantile transport (render luma CDF -> plate luma CDF): smooth,
    //     no degenerate segments. INSTALLED.
    // Base-frame check (480p, split off): median 0.348/0.360,
    // p10 0.077/0.083, p25 0.177/0.162, p75 0.603/0.603; zones cobble
    // 0.753/0.777, awning 0.191/0.192, topStrip 0.355/0.320, vespa 0.248/0.364
    // (vespa/facade residual is GI, not tone). Exposure unchanged at 0.65.
    // 2026-12-07 exterior round: 16-point quantile transport fitted on the
    // final 2048-spp delivery composite (exterior_curve_fit.py, relaxed
    // expansion clamp 2.6 — the November plateau failure was a slope->0
    // collapse; expansions are safe). Lands p10/p25/p50/p75/p90 on the
    // denoised plate's 0.083/0.162/0.361/0.600/0.846 exactly.
    "RENDER_CURVE=0.023,0.010 0.031,0.015 0.044,0.023 0.073,0.044 0.107,0.074 0.139,0.112 0.171,0.155 0.227,0.247 0.290,0.349 0.404,0.466 0.649,0.606 0.751,0.776 0.811,0.865 0.843,0.899 0.930,0.942 0.991,0.948",
    // NEE area-light samples per rough hit (2026-12-01 A/B: 960x530, wavefront,
    // adaptive off, 320 spp, same seed; steady-state wall 147.3s at K=4).
    //   K=3 128.9s (-12.5%), K=2 109.5s (-25.7%) — NEE is 53% of kernel time
    //   and scales linearly with K.
    // Quality (scripts/quality_gate.py, ref=K4 + seed control): RSE ratio
    // 0.99-1.01 in every sunmask zone (shadow 0.2015->0.2018 at K=2), global
    // median -0.19%, fireflies 0.203->0.204%, pixel diffs BELOW the seed
    // control. The only flagged item is the 862-px MENU-glass ROI (-1.28% vs
    // control -0.47%), which cannot be NEE: that ROI is 97.8% indirect and its
    // Dd share is 0.2%, and the shift is non-monotonic in K (-1.63% at K=3)
    // => resampling noise; the ROI's 8-bit median alone moves 7% across
    // identical-config seeds.
    // This rig's lamps are dimmed (LAMP_GAIN 0.15, emission scale 0.008), so
    // NEE carries little energy here; indoor presets keep the K=4 default.
    "RENDER_NEE_K=2",
    "RENDER_ADAPTIVE_SPP=1",
    "RENDER_ADAPTIVE_MIN=48",
    "RENDER_ADAPTIVE_THRESH=0.02",
    "RENDER_ADAPTIVE_CHECK=8",
    // 2026-12-06: MC-grain-matched delivery. The official plate carries
    // hf_flat 0.0677 (its own Monte-Carlo noise on flat stone); our 2008-spp
    // OIDN frame sits at 0.0507. Offline sweep on the delivery frame:
    // grain 6/255 (luma^0.4 shaped, deterministic per-pixel hash so repost
    // is byte-stable) lands hf 0.0691; with the final raw-target curve the
    // frame sits at 0.0733 at g=5 / 0.0798 at g=6 vs the plate's 0.0677,
    // so the delivery uses 5. Plate 2 keeps its own value in kDaylight2Rig.
    "RENDER_GRAIN=5",
    nullptr,
};
inline const char* const kDaylight2Rig[] = {
    "RENDER_SKY_SCALE=3.0",
    // 2026-12-06 exterior round: bluer sky (the official's sky-lit shadow
    // reads R/B 0.78 on the sidewalk where ours sat 1.13; scale 2.3 -> 3.0
    // and tint -> cool blue lifted the shadowed street to 0.96x while the
    // per-material levers below pulled the bounce-fed facade down).
    "RENDER_SKY_TINT=0.82 0.94 1.18",
    "RENDER_SKY_HORIZON=0.5",
    "RENDER_SKY_HTRANS=0.6",
    "RENDER_SKY_FOCUS_DIM=0.999",
    "RENDER_SKY_FOCUS_CONE=12",
    "RENDER_EMISSION_SCALE=0.008",
    "RENDER_SUN_AZ=-50",
    "RENDER_SUN_EL=55",
    "RENDER_SUN_INT=14",
    // 2026-12-06: cooler sun. The old (1.03,0.85,0.70) gold pushed every
    // sunlit surface warm (global R/B 1.175 vs the plate's 1.019; the
    // sunlit terrace wood read R/B 1.69 vs 1.19). (1.00,0.92,0.84) + WB 0.6
    // lands global R/B 1.046 at 480p.
    "RENDER_SUN_TINT=1.00 0.92 0.84",
    "RENDER_TONEMAP=aces",
    "RENDER_DENOISE=1",
    "RENDER_SATURATION=1.8",
    // Plate 2 keeps more warmth: the plate reads R/B 1.108 (vs plate 1
    // 1.019); gray-world 1.0 lands the frame at 1.09-1.10.
    "RENDER_WB_STRENGTH=1.0",
    "RENDER_SPLIT_KEY=sun",
    "RENDER_SPLIT_WARM=0.04",
    "RENDER_SPLIT_COOL=0",          // no extra blue in the shade
    // Shadow fill (2026-11-28). Shadowed pixels are 87-94% indirect (Id), yet
    // this rig scaled ALL depth>=1 contributions (sky ambient included) by
    // 0.48 and ran AO at the 0.6 default, so the shaded side read ~9% dark vs
    // the plate (480/320 abs: shadow p10 0.058 vs 0.067, p75 0.343 vs 0.399,
    // mean 0.246 vs 0.272) while the sunlit side was 7% BRIGHTER (0.892 vs
    // 0.835) — i.e. too much contrast, not a global exposure miss.
    // A/B (480/320, adaptive off so energyGain=1): 0.52/0.50 lands shadow
    // mean 0.259, p10 0.065, p75 0.359, global median 0.336 (was 0.319);
    // 0.55/0.45 overshoots the lower mid (global P25 0.201 vs plate 0.163).
    // Sunlight is untouched, so this only raises bounced/ambient light and
    // adds no blue (SPLIT_COOL stays 0).
    // 2026-12-06 exterior round: 0.52 -> 0.42 with the per-material
    // RENDER_MAT_INDIRECT list below. The global number cannot be the only
    // lever because the official splits shadow lighting by orientation:
    // sky-facing pavement reads 0.83x of its plate while vertical bounce-fed
    // walls read 1.87x. Bounce down globally, materials that are pure sky
    // light back up per-material.
        // 2026-12-09 plate-2 third pass: the awning-shaded terrace needs more
    // bounce than plate 1 (960p probe matrix): INDIRECT 0.42 -> 0.58 lifts
    // streetMid 0.68 -> 0.87 / bottle 0.71 -> 1.04 / flowerBox 0.54 -> 0.76;
    // the facade and the awning fabric are pulled back per-material so the
    // global lift does not overshoot them (Wood_Painted3 0.55 -> 0.42 keeps
    // facadeRight 1.03; Awnings_Fabric 0.55 keeps awningTop 0.95). Plate 1
    // keeps 0.42 / 0.55 / no awning scale.
    "RENDER_INDIRECT_SCALE=0.58",
        // 2026-12-07 plate-2 pass: the deep terrace under the awning reads
    // 0.58-0.70x of the official at AO 0.50. Probe matrix at 480/960p:
    // AO 0.35 -> 0.20 lifts bottle 0.66->0.81 / flowerBox 0.52->0.64 and
    // keeps facadeRight flat with the glass-indirect lever (0.30) in the
    // shared MAT_INDIRECT list. Plate 1 keeps 0.50.
    "RENDER_AO_STRENGTH=0.20",
    // Daylight look: bloom off (the Clum>=1 threshold fires on the sunlit
    // street and the multi-scale glow washed the lamps/signs), and the
    // interior blocker fills the empty shell behind the windows.
    "RENDER_BLOOM=0",
    "RENDER_INTERIOR_BLOCKER=1",
    // Street lamps off in daylight (the plate's lanterns are amber glass lit
    // by ambient): dim the emission. The lantern hue now comes from the
    // amber emission map decoded at gamma 2.2 (gpu_scene.cpp, 2026-11-29);
    // the G/B lift finishes the match to the plate's lantern color
    // (mean R/G 1.47, R/B 2.73 vs official 1.44 / 2.78). The old (1,2.3,8)
    // compensated a pow5 crush that no longer exists.
    "RENDER_LAMP_TINT=1.0 1.75 4.5",
    "RENDER_LAMP_GAIN=0.15",
    // Foliage (P0/P1, 2026-11-26): the leaf cards' material factor is white,
    // so these now run PER PIXEL on the sampled albedo in the kernel (the
    // factor-side version was a no-op on the neon-green texture). Measured
    // against the plate's hanging baskets: ours sat 22% of pixels with
    // G>0.6 vs the plate's 8% and were slightly LESS saturated (0.27 vs
    // 0.35) — the plastic look is blown leaf highlights, not excess chroma.
    // So: darken (0.45), restore chroma lost to 480p mip filtering (1.30;
    // 1.5 measured marginally better at 480p but risks oversaturation at
    // the 1080p delivery), mild cool tint. The 0.20 thin-sheet transmission
    // switches canopy shadows to coverage-aware
    // (T *= (1-alpha)+alpha*transmission per card), so filtered canopies
    // self-shadow smoothly instead of leaking all the sun through
    // mip-averaged "holes".
    "RENDER_FOLIAGE_ALBEDO=0.32",
    "RENDER_FOLIAGE_SAT=1.30",
    "RENDER_FOLIAGE_TINT=0.90 0.97 1.08",
    "RENDER_LEAF_TRANSMISSION=0.20",
    // P3 foliage shading: cards are flat planes, so a low texture roughness
    // gives one uniform sharp highlight per card and same-oriented normals
    // make the canopy shade as a set of planes. Tilt the normal toward +Y,
    // floor the roughness and halve the specular.
    "RENDER_FOLIAGE_NORMAL_BEND=0.25",
    "RENDER_FOLIAGE_ROUGH_MIN=0.55",
    "RENDER_FOLIAGE_SPEC=0.50",
    // P2 material fix (2026-11-27): the right lamp post and the hanging-basket
    // bowl are the SAME Streetlight_Metal material (G-buffer metallic 0.99,
    // rough 0.74), not Plantpots/UV. P0: their brightness is 87% indirect and
    // Fresnel-grazing dominated, so a baseColor tint only moved 8%. 960/64 A/B
    // vs the official plate: indirect scale 1.0 -> lamp 0.396 / basket 0.316,
    // 0.6 -> 0.265/0.179, official 0.307/0.221; 0.72 hits both. The baseColor
    // tint brings R/B 1.19 -> 1.35 (official post 1.30). Applied to rough
    // metals only (metallic>0.9, roughness>0.6), CPU and GPU post paths.
    // 2026-11-28: gain 0.68 -> 0.57. The shadow-fill change (INDIRECT 0.48 ->
    // 0.52) lifted this 98%-indirect metal ~10%, landing it at +9% vs the plate
    // (960/320 abs: 0.261 vs 0.239, 480/320 0.268 vs 0.248); 0.57 puts it back
    // on target while the 0.72 rough-metal indirect scale is unchanged.
    // 2026-12-06: 0.57 -> 0.50 with the cooler sun/sky (bowl masked ratio
    // 1.17 -> 1.085 at 480/320).
    "RENDER_STREETLIGHT_METAL_GAIN=0.50",
    "RENDER_STREETLIGHT_METAL_TINT=1.02 0.96 0.86",
    "RENDER_METAL_INDIRECT_SCALE=0.72",
    // 2026-12-06 exterior round, per-material indirect/albedo (the generic
    // RENDER_MAT_* levers in model.cpp). Zone forensics vs the plate:
    //   MASTER_Wood_Painted3 (the green facade, 44% of the facade zone,
    //     100% Id): 1.868x too bright -> 0.60 lands masked 0.90;
    //   Balcony_Trims/Ornaments (topStrip 1.22-1.35x): 0.60/0.50;
    //   Vespa body (masked 1.229x, washed blue): indirect 0.85 + spec 0.6
    //     -> masked 1.059, R/B 0.467 vs 0.492, sat 0.454 vs 0.465;
    //   Pavement_Cobblestone_Wet (sky-lit shadow, masked 0.833x): 1.15
    //     -> 0.963;
    //   Paris_Table_Terrace (sunlit wood, masked 1.373x): albedo 0.75 +
    //     indirect 0.8 (weak response, accepted residual);
    //   Awnings_Fabric (R/B 3.4 vs 2.41): cool-red tint (1.0,0.95,1.25),
    //     partial fix (light hue, not albedo, dominates).
    "RENDER_MAT_INDIRECT=MASTER_Wood_Painted3:0.42;Balcony_Trims:0.6;Balcony_Ornaments:0.5;Vespa:0.85;Paris_Table:1.0;Pavement_Cobblestone_Wet:1.15;MASTER_Glass_Exterior:0.30;Awnings_Fabric:0.55",
        // 2026-12-07 second 1920 pass (masked forensics on the final composite):
    // sunlit plaza brick 1.355x (albedo 0.65), the window-glass street/sky
    // reflection 3.3x the plate's near-black panes (spec lobe 0.35), terrace
    // tables 1.197x (0.55), basket flowers 1.287x + oversaturated (0.6).
    // facadeWood itself landed 0.990, vespaBody 1.020, basketBowl 1.014.
    "RENDER_MAT_ALBEDO=Paris_Table:0.50;Awnings_Fabric:1.0,0.92,1.6;Pavement_Brick:0.45;Foliage_Paris_Flowers:0.5",
    "RENDER_MAT_SPEC=Vespa:0.6;MASTER_Glass_Exterior:0.35",
    // P0 texture filtering: the daylight path historically omitted these, so
    // every street-level texture was sampled bilinear-only (aliasing at
    // grazing angles, detail shimmer). Same chain the combined rigs use.
    "RENDER_MIPMAP=1",
    "RENDER_ANISO=4",
    "RENDER_AO=1",
    // P1 (2026-11-27): AO radius is calibrated on the 480x265 canvas; this
    // scales it by height/265 so 960 proxies and the 1920 delivery see the
    // same world footprint (README 13.15; 1920 was ~0.033 luma brighter).
    // Deliberately daylight-only so the interior/combined calibs are untouched.
    "RENDER_AO_RES_SCALE=1",
    "RENDER_OIDN=1",
    // MENU glass cover (MenuSign_02_Glass, id 47): in the standalone exterior
    // there is no interior behind this small wall sign, so a dielectric glass
    // (ior 1.5, opacity<0.99) transmits the HDRI sky and the pane glows bright
    // blue/white — 3.19x the official plate (0.351 vs 0.110). Same root cause
    // as the Q1 window fix (gpu_scene.cpp); windows are saved by the interior
    // blocker, this sign is not. >=0.99 flips isDielectric false -> opaque dark
    // panel (0.220), the closest match available without modeling a back face.
    // Any value in (0,0.99) looks identical (Fresnel only sees ior), so 0.1 was
    // the worst choice. specScale 0.3 keeps the dark panel from catching sky.
    "RENDER_MENU_GLASS_SPEC=0.3",
    "RENDER_MENU_GLASS_OPACITY=0.99",
    // MENU chalkboard (MenuSign_01, id 48). It is 97% indirect-lit (AOV 480/64:
    // Dd+Ds 0.3%, sunmask 0) yet renders 1.63x the plate (0.429 vs 0.263); the
    // facade GI is over-bright. Scaling this material's first-hit indirect AOVs
    // (CPU render.cpp / GPU trace kernel) lands the board at 0.260 vs 0.263
    // without dimming the white lettering via albedo. Only this material moves.
    "RENDER_MENU_SIGN_INDIRECT_SCALE=0.55",
    // P2b (2026-11-27): the 2.0 detail re-injection over-sharpened the
    // shadowed cobbles (1:1 white speckle) and the facade/awning vs the
    // official plate. 960/64 + 1920/64 A/B: detail 0 lowers the cobble HF
    // 18% (delivery-scale), facade 7%, awning 8%; global median
    // 0.3646->0.3603 (official 0.3483). LOD 1.25 also softens but darkens the
    // global median 0.025 (rejected). Detail 0 is the tone-neutral lever.
    "RENDER_DENOISE_DETAIL=0",
    "RENDER_DENOISE_DETAIL_SCALES=3",
    "RENDER_DENOISE_DETAIL_DECAY=0.7",
    "RENDER_DENOISE_NOISE_TARGET=0.12",
    // 2026-11-26 recalibration on the NEW rig (neutral sky tint, blocker,
    // lamps dimmed/amber, muted foliage): 480p/320spp base frames at four
    // exposures, then TWO curve families fitted with the ENGINE's
    // interpolation (Fritsch-Carlson cubic + Rec.601 luma):
    //   - 7-knot Nelder-Mead against global stats + zone medians: matches the
    //     medians but buys it with a flat 0.25-0.5 plateau (20% of pixels
    //     collapse to one tone) — rejected;
    //   - 1D quantile transport (render luma CDF -> plate luma CDF): smooth,
    //     no degenerate segments. INSTALLED.
    // Base-frame check (480p, split off): median 0.348/0.360,
    // p10 0.077/0.083, p25 0.177/0.162, p75 0.603/0.603; zones cobble
    // 0.753/0.777, awning 0.191/0.192, topStrip 0.355/0.320, vespa 0.248/0.364
    // (vespa/facade residual is GI, not tone). Exposure unchanged at 0.65.
    // 2026-12-07 exterior round: 16-point quantile transport fitted on the
    // final 2048-spp delivery composite (exterior_curve_fit.py, relaxed
    // expansion clamp 2.6 — the November plateau failure was a slope->0
    // collapse; expansions are safe). Lands p10/p25/p50/p75/p90 on the
    // denoised plate's 0.083/0.162/0.361/0.600/0.846 exactly.
    // Plate 2 display curve: quantile transport (raw-official target,
    // expansion clamp 3.2) fitted on the 2048-spp delivery composite.
    "RENDER_CURVE=0.013,0.000 0.016,0.004 0.019,0.006 0.025,0.010 0.031,0.015 0.037,0.026 0.043,0.040 0.055,0.072 0.071,0.121 0.095,0.200 0.143,0.324 0.255,0.505 0.487,0.873 0.715,0.988 0.890,1.000 0.942,1.000",
    // NEE area-light samples per rough hit (2026-12-01 A/B: 960x530, wavefront,
    // adaptive off, 320 spp, same seed; steady-state wall 147.3s at K=4).
    //   K=3 128.9s (-12.5%), K=2 109.5s (-25.7%) — NEE is 53% of kernel time
    //   and scales linearly with K.
    // Quality (scripts/quality_gate.py, ref=K4 + seed control): RSE ratio
    // 0.99-1.01 in every sunmask zone (shadow 0.2015->0.2018 at K=2), global
    // median -0.19%, fireflies 0.203->0.204%, pixel diffs BELOW the seed
    // control. The only flagged item is the 862-px MENU-glass ROI (-1.28% vs
    // control -0.47%), which cannot be NEE: that ROI is 97.8% indirect and its
    // Dd share is 0.2%, and the shift is non-monotonic in K (-1.63% at K=3)
    // => resampling noise; the ROI's 8-bit median alone moves 7% across
    // identical-config seeds.
    // This rig's lamps are dimmed (LAMP_GAIN 0.15, emission scale 0.008), so
    // NEE carries little energy here; indoor presets keep the K=4 default.
    "RENDER_NEE_K=2",
    "RENDER_ADAPTIVE_SPP=1",
    "RENDER_ADAPTIVE_MIN=48",
    "RENDER_ADAPTIVE_THRESH=0.02",
    "RENDER_ADAPTIVE_CHECK=8",
    // 2026-12-06: MC-grain-matched delivery. The official plate carries
    // hf_flat 0.0677 (its own Monte-Carlo noise on flat stone); our 2008-spp
    // OIDN frame sits at 0.0507. Offline sweep on the delivery frame:
    // grain 6/255 (luma^0.4 shaped, deterministic per-pixel hash so repost
    // is byte-stable) lands hf 0.0691. Plate 2's plate is grainier still
    // (0.1208) — its own rig entry gets a larger value.
    "RENDER_GRAIN=6",
    nullptr,
};

// Dusk exterior delivery (2026-09-14 render_20260914_100716.png): warm low
// sun + dusk HDRI, string lights on, ACES.
inline const char* const kDuskRig[] = {
    "RENDER_SUN_AZ=-45",
    "RENDER_SUN_EL=45",
    "RENDER_SUN_INT=12",
    "RENDER_SUN_TINT=1 0.85 0.72",
    "RENDER_SKY_SCALE=2",
    "RENDER_WB_STRENGTH=0.6",
    "RENDER_TONEMAP=aces",
    "RENDER_SKY_FOCUS_DIM=0.05",
    "RENDER_SKY_FOCUS_CONE=15",
    nullptr,
};

// Install a preset's rig as process-default environment values. A variable
// the user set explicitly before launch is never overwritten; values
// installed by an earlier preset application are refreshed, so switching
// presets inside one session works. Returns the list installed (optional).
//
// Keys are NOT unset between applications: the render server's default
// (combined walk-in) startup loop has historically installed the interior
// and daylight rigs before kCombinedRig, and the delivered combined look was
// calibrated with those values present. The delivery-plate processes install
// exactly one rig (RENDER_SHOWCASE_MODEL), so they are not affected.
inline void applyPresetRig(const ScenePreset& preset,
                           std::vector<std::string>* installed = nullptr) {
    // Env keys previously installed by a preset rig (owned = refreshable).
    static std::set<std::string> rigOwned;
    if (!preset.rigEnv) return;
    for (const char* const* kv = preset.rigEnv; *kv; ++kv) {
        const char* eq = std::strchr(*kv, '=');
        if (!eq || eq == *kv) continue;
        const std::string key(*kv, size_t(eq - *kv));
        if (!rigOwned.count(key) && std::getenv(key.c_str()) != nullptr)
            continue;  // explicit user env wins over the preset
        setenv(key.c_str(), eq + 1, 1);
        rigOwned.insert(key);
        if (installed) installed->push_back(*kv);
    }
}

// Returns false for unknown names (caller decides how to report it).
inline bool findScenePreset(const std::string& name, ScenePreset& out) {
    out = ScenePreset{};
    if (name == "interior") {
        // Bistro interior — camera is the 2026-12-05 offline PnP resection
        // of reference/official_bistro_interior1.png on BistroInterior_Wine.fbx
        // (scripts/pnp_camera.py: 420/448 inliers, 1.15px median, p90 1.79px).
        // The Wine model is an exact 1.461x uniform scale of BistroInterior and
        // carries the reference plate's bottles/tableware, so the pose is
        // solved on Wine directly. Exposure is being recalibrated against the
        // official plate (see README 13.24).
        out.camera.position  = float3(-1.196851f, 3.076539f, -1.721735f);
        out.camera.direction = float3(0.996093f, -0.087114f, -0.014512f);
        out.camera.up        = float3(0.104761f, 0.99449f, -0.00377383f);
        out.camera.fov       = 37.8244f;
        out.spp = 4096; out.width = 1920; out.height = 1061;
        out.exposure = 0.85f;
        out.modelFbx = "BistroInterior_Wine.fbx";
        out.skyFile  = "null";
        out.note     = "interior delivery frame (official plate 1, Falcor emissive rig)";
        out.rigEnv   = kInteriorRig;
        return true;
    }
    if (name == "interior_quick") {
        // Verification preset: native plate resolution @ 320 spp, same look
        // as `interior` (same PnP camera + rig, lower spp).
        out.camera.position  = float3(-1.196851f, 3.076539f, -1.721735f);
        out.camera.direction = float3(0.996093f, -0.087114f, -0.014512f);
        out.camera.up        = float3(0.104761f, 0.99449f, -0.00377383f);
        out.camera.fov       = 37.8244f;
        out.spp = 320; out.width = 1920; out.height = 1061;
        out.exposure = 0.85f;
        out.modelFbx = "BistroInterior_Wine.fbx";
        out.skyFile  = "null";
        out.note     = "interior delivery look @ 320 spp";
        out.rigEnv   = kInteriorRig;
        return true;
    }
    if (name == "interior2") {
        // Official plate 2 (bar close-up). Camera solved by PnP against
        // reference/official_bistro_interior2.png as the known render
        // (scripts/pnp_camera.py: 203/217 inliers, 0.90px median), so no
        // bootstrap render was needed. Same Wine model, same rig.
        out.camera.position  = float3(7.432833f, 3.412304f, -4.649867f);
        out.camera.direction = float3(0.983208f, -0.179105f, -0.034984f);
        out.camera.up        = float3(0.104761f, 0.99449f, -0.00377383f);
        out.camera.fov       = 37.7849f;
        out.spp = 4096; out.width = 1920; out.height = 1061;
        out.exposure = 0.85f;
        out.modelFbx = "BistroInterior_Wine.fbx";
        out.skyFile  = "null";
        out.note     = "interior delivery frame 2 (official plate 2, bar close-up)";
        out.rigEnv   = kInterior2Rig;
        return true;
    }
    if (name == "interior2_quick") {
        // Plate-2 validation at native resolution, lower spp.
        out.camera.position  = float3(7.432833f, 3.412304f, -4.649867f);
        out.camera.direction = float3(0.983208f, -0.179105f, -0.034984f);
        out.camera.up        = float3(0.104761f, 0.99449f, -0.00377383f);
        out.camera.fov       = 37.7849f;
        out.spp = 320; out.width = 1920; out.height = 1061;
        out.exposure = 0.85f;
        out.modelFbx = "BistroInterior_Wine.fbx";
        out.skyFile  = "null";
        out.note     = "interior plate-2 look @ 320 spp";
        out.rigEnv   = kInterior2Rig;
        return true;
    }
    if (name == "interior_probe" || name == "interior2_probe") {
        // Look-dev probes: same cameras/rigs as the delivery presets at
        // 640x354 @ 64 spp (A/B glass/metal/lighting variants without
        // paying the native-resolution cost).
        const bool plate2 = name == "interior2_probe";
        out.camera.position  = plate2 ? float3(7.432833f, 3.412304f, -4.649867f)
                                      : float3(-1.196851f, 3.076539f, -1.721735f);
        out.camera.direction = plate2 ? float3(0.983208f, -0.179105f, -0.034984f)
                                      : float3(0.996093f, -0.087114f, -0.014512f);
        out.camera.up        = float3(0.104761f, 0.99449f, -0.00377383f);
        out.camera.fov       = plate2 ? 37.7849f : 37.8244f;
        out.spp = 64; out.width = 640; out.height = 354;
        out.exposure = 0.85f;
        out.modelFbx = "BistroInterior_Wine.fbx";
        out.skyFile  = "null";
        out.note     = plate2 ? "interior plate-2 A/B probe @ 640x354"
                              : "interior plate-1 A/B probe @ 640x354";
        out.rigEnv   = plate2 ? kInterior2Rig : kInteriorRig;
        return true;
    }
    if (name == "daylight") {
        // Official Bistro daylight exterior framing
        // (reference/official_bistro_exterior1_daylight.png). Camera is the 2026-11-25
        // offline PnP resection (scripts/pnp_camera.py: 46/56 inliers,
        // 0.47px median, world-up/no-roll); qwantani_azm55 is the
        // yaw-rotated real-daylight HDRI. The rig is the archived pre-UV
        // baseline (output_gpu/archive_pre_uvfix/final_daylight_v11) with the
        // band LUT removed; exposure and the luma curve were re-calibrated on
        // 2026-11-26 on the NEW rig (neutral sky/blocker/lamps/foliage) against
        // the official plate on this exact pose/UV path
        // (scripts/calib_daylight_uvfix.py, 480p base frames + 9-knot fit).
        out.camera.position  = float3(-23.011794f, 6.429860f, -0.190645f);
        out.camera.direction = float3(0.965115f, -0.260518f, 0.026140f);
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 37.8505f;
        out.spp = 2048; out.width = 1920; out.height = 1061;  // official canvas
        out.exposure = 0.65f;
        out.maxDepth = 12;
        out.modelFbx = "BistroExterior.fbx";
        out.skyFile  = "models/Bistro_v5_2/qwantani_azm55_4k.hdr";
        out.note     = "daylight exterior baseline (official PnP pose; 2026-11-26 exposure/curve recalibration on new rig)";
        out.rigEnv   = kDaylightRig;
        return true;
    }
    if (name == "daylight2") {
        // Official Bistro daylight exterior plate 2
        // (reference/official_bistro_exterior2_daylight.png): the side street
        // seen from the arcade side, terrace in the foreground. Camera is the
        // 2026-12-06 offline PnP resection (scripts/pnp_camera.py, full 6-DOF
        // seed: 25/30 inliers, 0.54px median, roll < 0.5 deg so world-up is
        // kept). Shares the daylight rig (same sun/sky/material calibration as
        // plate 1 — one scene, one lighting); its own display curve is fitted
        // on the delivery composite (README 13.25).
        out.camera.position  = float3(13.615148f, 2.221595f, 11.964417f);
        out.camera.direction = float3(-0.750664f, -0.009096f, -0.660621f);
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 38.0000f;
        out.spp = 2048; out.width = 1920; out.height = 1061;  // official canvas
        out.exposure = 0.65f;
        out.maxDepth = 12;
        out.modelFbx = "BistroExterior.fbx";
        out.skyFile  = "models/Bistro_v5_2/qwantani_azm55_4k.hdr";
        out.note     = "daylight exterior plate 2 (official PnP pose; own display curve/WB)";
        out.rigEnv   = kDaylight2Rig;
        return true;
    }
    if (name == "exterior") {
        // Dusk exterior delivery (2026-09-14 render_20260914_100716.png):
        // bevy-port camera framing the bistro corner, warm low sun, string
        // lights on, dusk HDRI (san_giuseppe).
        out.camera.position  = float3(-10.5f, 1.7f, -1.0f);
        out.camera.direction = glm::normalize(float3(10.5f, 1.8f, 1.0f));  // look_at(0,3.5,0)
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 45.0f;
        out.spp = 320; out.width = 1920; out.height = 1080;
        out.exposure = 0.6f;
        out.modelFbx = "BistroExterior.fbx";
        out.skyFile  = "models/Bistro_v5_2/san_giuseppe_bridge_4k.hdr";
        out.note     = "dusk exterior delivery (warm sun, lights on)";
        out.rigEnv   = kDuskRig;
        return true;
    }
    if (name == "bistro") {
        // Combined interior+exterior scene (Model::createCombined — both FBX
        // in one BVH, windows see-through both ways). Colour baseline
        // calibrated pre-UV fix via kCombinedRig (qwantani real-daylight
        // HDRI + ACES + WB + split-tone; the v11 band LUT is not applied):
        // the old kloppenheim sunset sky + tanh shoulder at exposure 2.5/6.0
        // pushed the street frame into a full orange cast (median R:G 1.53
        // vs official 1.01). Outdoor exposure
        // matches the standalone `daylight` preset (0.65); the indoor tier
        // is calibrated against the interior delivery median.
        // Default browser entry = the daylight STREET pose (same as the
        // `daylight` preset): the showcase opens on the exterior; wheel-zoom
        // in through the front windows to the interior, where the client's
        // indoor auto-exposure tier blends up (2.4) and the server switches
        // to kCombinedRig.
        out.camera.position  = float3(-23.011794f, 6.429860f, -0.190645f);
        out.camera.direction = float3(0.965115f, -0.260518f, 0.026140f);
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 37.8505f;
        out.spp = 320; out.width = 1920; out.height = 1080;
        // exposure = the OUTDOOR (street) value. The standalone delivery
        // uses 0.65; the combined viewer gets 0.675 to compensate for the
        // extra interior-shell occlusion (see kCombinedStreetRig). The
        // indoor tier below is independent of this base.
        out.exposure = 0.675f;
        out.modelFbx = "BistroInterior.fbx + BistroExterior.fbx (combined)";
        out.skyFile  = "models/Bistro_v5_2/qwantani_azm55_4k.hdr";
        out.note     = "combined in+out bistro (daylight street default; wheel in for the auto-exposed interior)";
        out.rigEnv   = kCombinedRig;
        out.rigEnvOutdoor = kCombinedStreetRig;
        // Indoor auto-exposure tier: the exterior shell blocks the calibrated
        // low sun, so the room reads darker than the pure interior. The
        // client uses the interior FBX's bounds (measured at load:
        // min=(-2.06,0.23,-13.94) max=(13.56,7.51,5.47)) as a signed-distance
        // band: the display exposure blends 0.675 -> 2.4 over 1.5 m on EACH
        // side of the wall, so the street does not brighten before the window
        // and the room reaches full exposure 1.5 m inside.
        // Calibrated 2026-11-21 with the daylight rig: indoor tier 2.4 hits
        // median luma 0.433 (official interior ~0.45); outdoor 0.30 keeps the
        // street at median luma ~0.30 without clipping (the rig's low interior
        // sun rakes the street — street DELIVERY renders should use the
        // daylight sun/emission/indirect treatment instead, see README).
        out.indoorExposure = 2.4f;
        out.indoorMin[0] = -2.06f; out.indoorMin[1] = 0.23f; out.indoorMin[2] = -13.94f;
        out.indoorMax[0] = 13.56f; out.indoorMax[1] = 7.51f; out.indoorMax[2] = 5.47f;
        out.indoorMargin = 1.5f;
        // Walk-in aperture = the RIGHT door leaf (the left leaf is a solid
        // panel). 2026-12-05 probed the door from inside-out / outside
        // close-up renders: right leaf glass z -1.77..-0.76, y 1.84..2.93
        // (facade x ~-2.35). The FIRST-PERSON viewer walks at eye height
        // (1.7 m), so the aperture is extended down to the door bottom
        // (y 0.40) — walking through a door at eye level is expected; the
        // 0.35 m inset in z keeps the rail clear of the meeting stile and
        // the diagonal muntins.
        out.entryMin[0] = -2.55f; out.entryMin[1] = 0.40f; out.entryMin[2] = -1.10f;
        out.entryMax[0] = -1.20f; out.entryMax[1] = 2.75f; out.entryMax[2] = -0.86f;
        return true;
    }
    if (name == "counter") {
        // Counter close-up
        out.camera.position  = float3(0.0f, 1.0f, -2.0f);
        out.camera.direction = float3(0.5f, 0.0f, 0.9f);
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 50.0f;
        out.spp = 256; out.width = 640; out.height = 480;
        return true;
    }
    if (name == "wide") {
        // Wide overview from above
        out.camera.position  = float3(0.0f, 30.0f, -30.0f);
        out.camera.direction = float3(0.5f, -0.3f, 0.8f);
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 90.0f;
        out.spp = 128; out.width = 640; out.height = 480;
        return true;
    }
    if (name == "front") {
        // Front view from outside
        out.camera.position  = float3(-30.0f, 1.5f, -20.0f);
        out.camera.direction = float3(0.6f, 0.0f, 0.8f);
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 60.0f;
        out.spp = 128; out.width = 640; out.height = 480;
        return true;
    }
    if (name == "ball") {
        // Single sphere test camera
        out.camera.position  = float3(2.5f, 1.2f, 2.0f);
        out.camera.direction = glm::normalize(float3(-2.5f, -1.4f, -2.0f));
        out.camera.up        = float3(0.0f, 1.0f, 0.0f);
        out.camera.fov       = 35.0f;
        out.spp = 512; out.width = 512; out.height = 512;
        out.exposure = 1.2f;           // Ball scene has brighter direct lighting
        return true;
    }
    return false;
}
