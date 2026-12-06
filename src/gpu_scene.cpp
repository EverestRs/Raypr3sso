#include "gpu_scene.h"
#include "scene_progress.h"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <memory>

GPUScene::GeometryData GPUScene::packGeometry(const Model& model) {
	GeometryData result;
	const auto& faces = model.faces();
	const auto& materials = model.materials();
	std::unordered_map<const Material*, int> materialIds;
	materialIds.reserve(materials.size());
	for (int i = 0; i < int(materials.size()); ++i)
		materialIds[&materials[i]] = i;

	result.vertices.reserve(faces.size() * 3);
	result.normals.reserve(faces.size() * 3);
	result.uvs.reserve(faces.size() * 3);
	result.materialIds.reserve(faces.size());
	for (const auto& face : faces) {
		result.vertices.push_back(face.v[0]);
		result.vertices.push_back(face.v[1]);
		result.vertices.push_back(face.v[2]);

		result.normals.push_back(face.data[0] ? face.data[0]->normal : float3(0, 1, 0));
		result.normals.push_back(face.data[1] ? face.data[1]->normal : float3(0, 1, 0));
		result.normals.push_back(face.data[2] ? face.data[2]->normal : float3(0, 1, 0));

		result.uvs.push_back(face.data[0] ? face.data[0]->uv : float2(0));
		result.uvs.push_back(face.data[1] ? face.data[1]->uv : float2(0));
		result.uvs.push_back(face.data[2] ? face.data[2]->uv : float2(0));

		int materialId = 0;
		if (face.material) {
			auto it = materialIds.find(face.material);
			if (it != materialIds.end()) materialId = it->second;
		}
		result.materialIds.push_back(materialId);
	}
	return result;
}

	std::unique_ptr<GPUScene> GPUScene::load(const Model& model) {
	auto scene = std::make_unique<GPUScene>();
	// RENDER_EMISSION_SCALE moved OFF the load-time bake: a resident scene
	// (server registry) must render daytime (fixtures ~off) and evening
	// (fixtures on) views without a reload, so the scale is a per-render
	// GPURenderArgs knob applied in gpu_shadeBounce. Load stays raw (1.0).
	const float emissionScale = 1.0f;
	fprintf(stderr, "  load-stage: packGeometry\n");
	sceneProgress::report("geometry", 0, 1);
	GeometryData geometry = packGeometry(model);
	sceneProgress::report("geometry", 1, 1);
	fprintf(stderr, "  load-stage: collectTextures\n");
	TextureData textures = collectTextures(model);
	fprintf(stderr, "  load-stage: createMaterialData\n");
	sceneProgress::report("materials", 0, 1);
	MaterialData materials = createMaterialData(model, textures, emissionScale);
	fprintf(stderr, "  load-stage: applyMaterialTuning\n");
	applyMaterialTuning(model, materials);
	materials.shadowOpaque = classifyOpaqueMaterials(materials, textures);
	fprintf(stderr, "  load-stage: collectLights\n");
	LightData lights = collectLights(model, materials, emissionScale);
	sceneProgress::report("materials", 1, 1);
	fprintf(stderr, "  load-stage: uploadTextures\n");
	sceneProgress::report("upload", 0, 1);
	TextureUploadData textureUpload = uploadTextures(textures);
	SkyData sky = uploadSky(model);
	sceneProgress::report("upload", 1, 1);
	sceneProgress::report("sky", 1, 1);

	GPUMaterialBuffer gpuMaterials{};
	gpuMaterials.baseColorFactors = materials.baseColorFactors.data();
	gpuMaterials.roughnessFactors = materials.roughnessFactors.data();
	gpuMaterials.metallicFactors = materials.metallicFactors.data();
	gpuMaterials.specularFactors = materials.specularFactors.data();
	gpuMaterials.specularScales = materials.specularScales.data();
	gpuMaterials.indirectScales = materials.indirectScales.data();
	gpuMaterials.opacities = materials.opacities.data();
	gpuMaterials.iors = materials.iors.data();
	gpuMaterials.absorptionSig = materials.absorptionSig.data();
	gpuMaterials.hasAbsorption = materials.hasAbsorption.data();
	gpuMaterials.emissionFactors = materials.emissionFactors.data();
	gpuMaterials.transmittingColors = nullptr;
	gpuMaterials.baseColorTexIds = materials.baseColorTexIds.data();
	gpuMaterials.normalTexIds = materials.normalTexIds.data();
	gpuMaterials.roughnessTexIds = materials.roughnessTexIds.data();
	gpuMaterials.metallicTexIds = materials.metallicTexIds.data();
	gpuMaterials.emissionTexIds = materials.emissionTexIds.data();
	gpuMaterials.packedSpecFlags = materials.packedSpecFlags.data();
	gpuMaterials.emissionAxis = materials.emissionAxis.data();
	gpuMaterials.emissionLobeK = materials.emissionLobeK.data();
	gpuMaterials.emissionLobeU = materials.emissionLobeU.data();
	gpuMaterials.emissionGamma = materials.emissionGamma.data();
	gpuMaterials.alphaCutout = materials.alphaCutout.data();
	gpuMaterials.uvFlipU = materials.uvFlipU.data();
	gpuMaterials.foliage = materials.foliage.data();
	gpuMaterials.shadowOpaque = materials.shadowOpaque.data();
	gpuMaterials.numMaterials = int(model.materials().size());
	gpuMaterials.texObjects = textureUpload.objects;
	gpuMaterials.numTextures = int(textures.unique.size());
	gpuMaterials.texData = textureUpload.rawData;
	gpuMaterials.texDataOffsets = textureUpload.texelOffsets.data();
	gpuMaterials.texDataWidths = textureUpload.widths;
	gpuMaterials.texDataHeights = textureUpload.heights;
	gpuMaterials.texFormats = textureUpload.formats.data();
	gpuMaterials.texByteOffsets = textureUpload.byteOffsets.data();
	gpuMaterials.mipData = textureUpload.mipRawData;
	gpuMaterials.mipByteOffsets = textureUpload.mipByteOffsetsGpu;
	gpuMaterials.mipLevels = textureUpload.mipLevelsGpu;
	gpuMaterials.mipWidths = textureUpload.mipWidthsGpu;
	gpuMaterials.mipHeights = textureUpload.mipHeightsGpu;
	gpuMaterials.mipLevelStart = textureUpload.mipStartGpu;

	LinearBVHNode* flatBvh = flattenBVH(model);
	fprintf(stderr, "  load-stage: uploadModel\n");
	GPUModelData gpuModel = uploadModel(
		geometry, flatBvh, model.bvh().numNodesTotal(), gpuMaterials,
		lights.triangles.data(), int(lights.triangles.size()),
		lights.trianglePrefix.data(), lights.objectFirst.data(),
		lights.objectArea.data(), lights.objectPower.data(),
		lights.objectCentroid.data(), int(lights.objectArea.size()));
	delete[] flatBvh;
	scene->attach(UploadedResources{
		gpuModel, textureUpload.objects, textureUpload.uploaded,
		textureUpload.rawData, textureUpload.widths, textureUpload.heights,
		textureUpload.mipRawData,
		sky.texture, sky.cdf, sky.cdfSum, sky.width, sky.height});
	return scene;
}

GPUScene::TextureData GPUScene::collectTextures(const Model& model) {
	TextureData result;
	const auto& materials = model.materials();
	result.unique.reserve(materials.size());
	result.ids.reserve(materials.size() * 5);

	auto registerTexture = [&](ImageTexture* texture) {
		if (!texture) return;
		if (result.ids.find(texture) != result.ids.end()) return;
		const int id = int(result.unique.size());
		result.unique.push_back(texture);
		result.ids[texture] = id;
		result.widths.push_back(texture->getWidth());
		result.heights.push_back(texture->getHeight());
		result.channels.push_back(texture->getChannels());
		result.data.push_back(texture->getData());
		if (id < 3 && texture->getData()) {
			const uint8_t* data = texture->getData();
			fprintf(stderr,
					"  TEX_DATA[%d]: first 8 bytes = %02x %02x %02x %02x %02x %02x %02x %02x\n",
					id, data[0], data[1], data[2], data[3],
					data[4], data[5], data[6], data[7]);
		}
	};

	for (const auto& material : materials) {
		registerTexture(material.baseColorMap);
		registerTexture(material.normalMap);
		registerTexture(material.roughnessMap);
		registerTexture(material.metallicMap);
		registerTexture(material.emissionMap);
	}
	// P0: mip chains must be built in each texture's DECODE domain:
	//   baseColor -> pow 2.2 (shader gpu_toLinear)
	//   emission  -> pow(emissionGamma): 5.0 default, 2.2 for string lights
	//                (the shader raises the sampled texel to emG directly)
	//   normal/roughness/metallic -> linear bytes (unchanged; not decoded)
	// Averaging in the wrong domain bias-darkens every mip (Jensen), which
	// measured as a 9% interior luma drop before this existed.
	{
		std::unordered_map<ImageTexture*, float> gammaUse;
		for (const auto& material : materials) {
			if (material.baseColorMap) gammaUse.emplace(material.baseColorMap, 2.2f);
			if (material.emissionMap) {
				std::string lower = material.name;
				for (auto& ch : lower)
					ch = char(std::tolower(static_cast<unsigned char>(ch)));
				const float g = lower.find("stringlight") != std::string::npos ? 2.2f : 5.0f;
				auto it = gammaUse.find(material.emissionMap);
				if (it == gammaUse.end() || it->second < g) gammaUse[material.emissionMap] = g;
			}
		}
		for (auto* tex : result.unique) {
			auto it = gammaUse.find(tex);
			if (tex && it != gammaUse.end()) tex->rebuildMipmapsSrgb(it->second);
		}
	}
	return result;
}

GPUScene::MaterialData GPUScene::createMaterialData(const Model& model,
													const TextureData& textures,
													float emissionScale) {
	MaterialData result;
	const auto& materials = model.materials();
	const int count = int(materials.size());
	result.baseColorFactors.resize(count);
	result.emissionFactors.resize(count);
	result.roughnessFactors.resize(count);
	result.metallicFactors.resize(count);
	result.specularFactors.resize(count);
	result.specularScales.resize(count);
	result.indirectScales.resize(count);
	result.opacities.resize(count);
	result.iors.resize(count);
	result.absorptionSig.assign(count, float3(0.0f));
	result.hasAbsorption.assign(count, 0);
	result.baseColorTexIds.assign(count, -1);
	result.normalTexIds.assign(count, -1);
	result.roughnessTexIds.assign(count, -1);
	result.metallicTexIds.assign(count, -1);
	result.emissionTexIds.assign(count, -1);
	result.packedSpecFlags.assign(count, 0);
	result.alphaCutout.assign(count, 0);
	result.uvFlipU.assign(count, 0);
	result.shadowOpaque.assign(count, 0);
	result.foliage.assign(count, 0);
	result.emissionAxis.assign(count, float3(0.0f));
	result.emissionLobeK.assign(count, 0.0f);
	result.emissionLobeU.assign(count, 0.0f);
	result.emissionGamma.assign(count, 5.0f);

	auto textureId = [&textures](ImageTexture* texture) {
		if (!texture) return -1;
		auto it = textures.ids.find(texture);
		return it == textures.ids.end() ? -1 : it->second;
	};
	for (int i = 0; i < count; ++i) {
		const auto& material = materials[i];
		result.baseColorFactors[i] = material.baseColorFactor;
		result.emissionFactors[i] = material.emissionFactor * emissionScale;
		result.roughnessFactors[i] = material.roughnessFactor;
		result.metallicFactors[i] = material.metallicFactor;
		result.specularFactors[i] = material.specularFactor;
		result.specularScales[i] = material.specularScale;
		result.indirectScales[i] = material.indirectScale;
		result.opacities[i] = material.opacity;
		result.iors[i] = material.ior;
		result.baseColorTexIds[i] = textureId(material.baseColorMap);
		result.normalTexIds[i] = textureId(material.normalMap);
		result.roughnessTexIds[i] = textureId(material.roughnessMap);
		result.metallicTexIds[i] = textureId(material.metallicMap);
		result.emissionTexIds[i] = textureId(material.emissionMap);
		result.packedSpecFlags[i] = material.packedSpecularMap ? 1 : 0;
	}
	// Diagnostic dump (RENDER_MATSTAT=1: emissive materials only; =2: all).
	if (const char* ms = std::getenv("RENDER_MATSTAT")) {
		const bool all = std::atoi(ms) >= 2;
		for (int i = 0; i < count; ++i) {
			const auto& m = materials[i];
			if (!all && glm::length(m.emissionFactor) <= 0.0f) continue;
			printf("MATSTAT %2d '%s' emi=(%.3f,%.3f,%.3f) base=(%.3f,%.3f,%.3f) "
				   "rough=%.2f metal=%.2f opac=%.2f\n",
				   i, m.name.c_str(), m.emissionFactor.x, m.emissionFactor.y,
				   m.emissionFactor.z, m.baseColorFactor.x, m.baseColorFactor.y,
				   m.baseColorFactor.z, m.roughnessFactor, m.metallicFactor,
				   m.opacity);
		}
	}
	return result;
}

void GPUScene::applyMaterialTuning(const Model& model, MaterialData& materials) {
	const auto& modelMaterials = model.materials();
	const bool gloss = std::getenv("RENDER_GLOSS") && std::getenv("RENDER_GLOSS")[0] == '1';
	float facadeAlbedo = 1.0f;
	if (const char* value = std::getenv("RENDER_FACADE_ALBEDO"))
		facadeAlbedo = fmaxf(0.0f, std::strtof(value, nullptr));
	float ceilingEmission = 1.0f;
	if (const char* value = std::getenv("RENDER_CEILING_EMI"))
		ceilingEmission = std::strtof(value, nullptr);
	float emissionLobe = 2.0f;
	if (const char* value = std::getenv("RENDER_EMI_LOBE"))
		emissionLobe = std::strtof(value, nullptr);
	float uniformEmission = 0.3f;
	if (const char* value = std::getenv("RENDER_EMI_UNIFORM"))
		uniformEmission = glm::clamp(std::strtof(value, nullptr), 0.0f, 1.0f);
	// RENDER_EMI_AXIS=0: leave the emission axis zero so the kernel weights
	// the lobe by each emitter triangle's own normal (Falcor's Lambert
	// emitter: L_e * max(0, dot(n, wo))). Default 1 keeps the -Y axis trick
	// used by the exterior street lanterns.
	bool emissionAxisOn = true;
	if (const char* value = std::getenv("RENDER_EMI_AXIS"))
		emissionAxisOn = std::atoi(value) != 0;
	float fixtureGain = 1.0f;
	if (const char* value = std::getenv("RENDER_FIXTURE_GAIN"))
		fixtureGain = std::strtof(value, nullptr);
	// RENDER_FIXTURE_EMI_GAMMA: decode gamma for the FIXTURE emission maps.
	// The pow5 default is a contrast trick for grayscale bulb masks; the
	// Bistro lamp shades carry sRGB swirl maps whose mid-greys must emit
	// (Falcor's pyscene decodes them at 2.2), so the interior match needs
	// 2.2 here or the fixtures lose most of their flux.
	float fixtureEmiGamma = 5.0f;
	if (const char* value = std::getenv("RENDER_FIXTURE_EMI_GAMMA"))
		fixtureEmiGamma = glm::clamp(std::strtof(value, nullptr), 1.0f, 5.0f);
	// RENDER_GLASS_OPACITY: force the opacity of every *glass* material
	// (name match). The standalone BistroExterior has no interior behind its
	// windows, so the dielectric glass transmits the HDRI sky and the panes
	// read bright blue (Q1 blue diagnosis 2026-11-25). >= 0.99 makes the
	// panes opaque + reflective (isDielectric requires opacity < 0.99), which
	// matches the official plate's dark windows. < 0 = leave untouched.
	float glassOpacity = -1.0f;
	if (const char* value = std::getenv("RENDER_GLASS_OPACITY"))
		glassOpacity = glm::clamp(std::strtof(value, nullptr), 0.0f, 1.0f);
	int glassMatched = 0;
	// RENDER_LAMP_TINT="r g b" / RENDER_LAMP_GAIN=g: street-light / lantern
	// materials (name match). Hue knob on top of the emission gamma: the
	// amber map decoded at 2.2 lands slightly MORE saturated than the
	// official plate (linear R/G 3.5 vs the plate's ~2.0), so a mild G/B
	// lift finishes the match. The old (1,2.3,8) tint was a band-aid for
	// the pow5 hue crush (see the emissionGamma note below) and is
	// meaningless now that the gamma is fixed: B could never survive pow5
	// (0.278^5 = 0.0016; x8 = 0.013). Gain dims emission so the R channel
	// stops clipping.
	float3 lampTint(1.0f);
	if (const char* value = std::getenv("RENDER_LAMP_TINT"))
		std::sscanf(value, "%f %f %f", &lampTint.x, &lampTint.y, &lampTint.z);
	float lampGain = 1.0f;
	if (const char* value = std::getenv("RENDER_LAMP_GAIN"))
		lampGain = fmaxf(0.0f, std::strtof(value, nullptr));
	// RENDER_FOLIAGE_ALBEDO/SAT/TINT are applied per pixel in the kernel
	// (see GPUMaterialBuffer::foliage) — they are not factor-side knobs.
	int lampMatched = 0, foliageMatched = 0;
	// RENDER_WINE_FIDELITY=1: adopt BistroInterior_Wine.pyscene's authored
	// glass/liquid optics verbatim (IOR 1.55 glass, 1.33 liquids, 1.31 ice,
	// per-meter extinction for wine bottles / red / white wine / beer). The
	// FBX ships white IOR-less glass and the kernel's baseColor-derived sigma
	// caps at 60/m, so without this the wine bottles render clear instead of
	// the plate's near-black ruby glass.
	const bool wineFidelity = std::getenv("RENDER_WINE_FIDELITY") &&
							  std::getenv("RENDER_WINE_FIDELITY")[0] == '1';
	int wineIorMatched = 0, wineSigMatched = 0;
	// RENDER_GLASS_IOR: override the general TransparentGlass IOR only (the
	// authored pyscene value is 1.55). The official plates look like THIN
	// glass: crisp contents, mild highlights, light passes at any angle. A
	// thick 1.55 shell instead bends the jar interiors into smooth blobs and
	// its grazing-incidence Fresnel (~1.0) starves shadow rays, leaving the
	// cookie jars unlit. Clamp >= 1.02 so the surface stays dielectric.
	float glassIor = 1.55f;
	if (const char* value = std::getenv("RENDER_GLASS_IOR"))
		glassIor = glm::clamp(std::strtof(value, nullptr), 1.02f, 2.0f);
	// RENDER_CHROME_ROUGH: override the punch-bowl chrome roughness map
	// (Metal_Chrome1). The FBX ships a constant ~0.35 map that smears the
	// pendant lamps across the bowl into a flat white veil; the plate's bowl
	// mirrors the dark wall paneling. < 0 leaves the authored map intact.
	float chromeRough = -1.0f;
	if (const char* value = std::getenv("RENDER_CHROME_ROUGH")) {
		const float raw = std::strtof(value, nullptr);
		chromeRough = raw < 0.0f ? -1.0f : glm::clamp(raw, 0.0f, 1.0f);
	}
	int chromeMatched = 0;
	// RENDER_WINE_ABSORB_SCALE: multiplies the pyscene extinction
	// coefficients (wine bottles / red / white / beer). The reported-paper
	// values are per-meter and the bottle glass reads ~4x too bright vs the
	// near-black plate; this is the A/B lever to find the effective path
	// length of the modelled bottle shells. 1.0 = pyscene verbatim.
	float wineAbsorbScale = 1.0f;
	if (const char* value = std::getenv("RENDER_WINE_ABSORB_SCALE"))
		wineAbsorbScale = glm::clamp(std::strtof(value, nullptr), 0.05f, 20.0f);
	// RENDER_JAR_ROUGH: override the cookie/toffee content roughness. Both
	// materials ship the same constant 16x16 specular map (G=0.737); the
	// A/B lever for the pale, veiled jar contents vs the official's darker
	// matte look. < 0 leaves the authored map intact.
	float jarRough = -1.0f;
	if (const char* value = std::getenv("RENDER_JAR_ROUGH")) {
		const float raw = std::strtof(value, nullptr);
		jarRough = raw < 0.0f ? -1.0f : glm::clamp(raw, 0.0f, 1.0f);
	}
	// RENDER_JAR_ALBEDO: scale the cookie/toffee content albedo. The plates'
	// jar contents read ~25% darker (deep roasted brown) than our render
	// under the same glass and lamps; A/B lever for the content tint.
	float jarAlbedo = -1.0f;
	if (const char* value = std::getenv("RENDER_JAR_ALBEDO")) {
		const float raw = std::strtof(value, nullptr);
		jarAlbedo = raw < 0.0f ? -1.0f : glm::clamp(raw, 0.0f, 2.0f);
	}
	int jarMatched = 0;
	int jarAlbedoMatched = 0;

	for (size_t i = 0; i < modelMaterials.size(); ++i) {
		const std::string& name = modelMaterials[i].name;
		std::string lower = name;
		std::transform(lower.begin(), lower.end(), lower.begin(),
					   [](unsigned char c) { return std::tolower(c); });
		std::string normalized;
		for (char c : lower) if (c != '_' && c != ' ') normalized += c;

		materials.packedSpecFlags[i] = modelMaterials[i].packedSpecularMap
			? (gloss ? 2 : 1) : 0;

		// Street-light / lantern tint & gain (RENDER_LAMP_TINT/GAIN): tint the
		// red glass albedo AND the emission, dim the emission.
		// Emissive-only: the streetlight POST metal shares the name prefix and
		// must not be tinted (a (1,1.3,2.5) tint turned it blue-violet in the
		// 2026-11-26 A/B). The glass/emissive materials are the ones with a
		// non-zero emission factor.
		const bool lampName =
			normalized.find("emissivestreetlight") != std::string::npos ||
			normalized.find("streetlight") != std::string::npos ||
			normalized.find("lantern") != std::string::npos ||
			normalized.find("spotlightemissive") != std::string::npos ||
			normalized.find("lightbulb") != std::string::npos;
		const bool lamp = lampName &&
			glm::length(modelMaterials[i].emissionFactor) > 0.0f;
		if (lamp && (lampGain != 1.0f || lampTint != float3(1.0f))) {
			materials.baseColorFactors[i] *= lampTint;
			materials.emissionFactors[i] =
				materials.emissionFactors[i] * lampTint * lampGain;
			++lampMatched;
		}
		// Foliage flag (P0/P1): the leaf colour lives in the baseColor
		// texture and the material factor is white, so scaling/desaturating
		// the FACTOR was a no-op on the visible leaf colour (12 materials
		// matched, the baskets stayed neon green). The RENDER_FOLIAGE_*
		// transform now runs per pixel in gpu_getHitInfo; the shadow path
		// uses the flag to enable coverage-aware transmission
		// (RENDER_LEAF_TRANSMISSION). Name list deliberately excludes
		// "plant" (Plantpots are ceramic).
		const bool foliage =
			normalized.find("foliage") != std::string::npos ||
			normalized.find("leaves") != std::string::npos ||
			normalized.find("flowers") != std::string::npos ||
			normalized.find("hedge") != std::string::npos ||
			normalized.find("bush") != std::string::npos ||
			normalized.find("grass") != std::string::npos;
		if (foliage) {
			materials.foliage[i] = 1;
			++foliageMatched;
		}
		if (facadeAlbedo < 1.0f &&
			(lower.find("plaster") != std::string::npos ||
			 lower.find("concrete") != std::string::npos ||
			 lower.find("balcony_concrete") != std::string::npos ||
			 lower.find("balcony_trims") != std::string::npos))
			materials.baseColorFactors[i] *= facadeAlbedo;

		// Emission-map decode gamma. pow5 is a CONTRAST trick for grayscale
		// bulb masks (bulb texels stay white, dark frames/stems stay dark).
		// COLORED emission maps must use ~2.2 (true sRGB->linear): the
		// streetlight lantern map is amber (1.0,0.57,0.28) and pow5 crushed
		// its G/B to (0.06,0.0016) — the lanterns rendered pure red
		// (R/G 15.8 with a neutral tint, measured 2026-11-29) while the
		// official plate shows the map's own amber (0.788,0.546,0.278).
		// 2.2 also matches the CPU path, which samples these maps in the
		// linear domain everywhere (getHitInfo + emissionTexAvg NEE).
		if (normalized.find("stringlight") != std::string::npos ||
			normalized.find("emissivestreetlight") != std::string::npos)
			materials.emissionGamma[i] = 2.2f;
		const bool fixture = normalized.find("ceilinglamp") != std::string::npos ||
							 normalized.find("ceilingfan") != std::string::npos ||
							 normalized.find("walllight") != std::string::npos ||
							 normalized.find("lantern") != std::string::npos;
		if (fixture) {
			if (emissionLobe > 0.0f) {
				if (emissionAxisOn)
					materials.emissionAxis[i] = float3(0.0f, -1.0f, 0.0f);
				materials.emissionLobeK[i] = emissionLobe;
				materials.emissionLobeU[i] = uniformEmission;
			}
			materials.emissionFactors[i] *= ceilingEmission * fixtureGain;
			materials.emissionGamma[i] = fixtureEmiGamma;
		}

		if (wineFidelity) {
			float iorV = 0.0f;
			float3 sig(0.0f);
			bool hasSig = false;
			if (normalized == "transparentglass") {
				iorV = glassIor;
			} else if (normalized == "transparentglasswine") {
				iorV = 1.55f;
				sig = float3(102.68063f, 168.015f, 246.80438f);
				hasSig = true;
			} else if (normalized == "water") {
				iorV = 1.33f;
			} else if (normalized == "whitewine") {
				iorV = 1.33f;
				sig = float3(12.28758f, 16.51818f, 20.30273f);
				hasSig = true;
			} else if (normalized == "redwine") {
				iorV = 1.33f;
				sig = float3(117.13133f, 251.91133f, 294.33867f);
				hasSig = true;
			} else if (normalized == "beer") {
				iorV = 1.33f;
				sig = float3(11.78552f, 25.45862f, 58.37241f);
				hasSig = true;
			} else if (normalized == "ice") {
				iorV = 1.31f;
			}
			if (iorV > 0.0f) {
				materials.iors[i] = iorV;
				// The pyscene overrides roughness/metallic on these materials
				// with scalar values (glass 0, ice 0.1, metallic 0). A scalar
				// factor is ignored when a texture is bound, so unbind the
				// maps to make the override effective.
				materials.roughnessTexIds[i] = -1;
				materials.roughnessFactors[i] = normalized == "ice" ? 0.1f : 0.0f;
				materials.metallicTexIds[i] = -1;
				materials.metallicFactors[i] = 0.0f;
				++wineIorMatched;
			}
			if (hasSig) {
				materials.absorptionSig[i] = sig * wineAbsorbScale;
				materials.hasAbsorption[i] = 1;
				++wineSigMatched;
			}
		}

		if (chromeRough >= 0.0f && normalized == "metalchrome1") {
			// Unbind the constant FBX roughness map so the scalar takes effect
			// (same pattern as the wineFidelity glass overrides).
			materials.roughnessTexIds[i] = -1;
			materials.roughnessFactors[i] = chromeRough;
			++chromeMatched;
		}

		if (jarRough >= 0.0f &&
			(normalized == "cookiejarcookies" || normalized == "toffeejartoffee")) {
			materials.roughnessTexIds[i] = -1;
			materials.roughnessFactors[i] = jarRough;
			++jarMatched;
		}

		if (jarAlbedo >= 0.0f &&
			(normalized == "cookiejarcookies" || normalized == "toffeejartoffee")) {
			materials.baseColorFactors[i] *= jarAlbedo;
			++jarAlbedoMatched;
		}

		if (glassOpacity >= 0.0f && normalized.find("glass") != std::string::npos) {
			materials.opacities[i] = glassOpacity;
			// The texture alpha still modulates the effective opacity
			// (info.opacity = factor * baseColor.a), so the factor alone
			// cannot escape the dielectric path — measured: panes unchanged
			// (0.385/0.408/0.444). Eta=1 makes |eta-1| = 0, which fails
			// isDielectric's > 0.01 test, so the pane turns opaque +
			// reflective regardless of the alpha mask.
			if (glassOpacity >= 0.99f) materials.iors[i] = 1.0f;
			++glassMatched;
		}

		const char* flipList = std::getenv("RENDER_UVFLIP_U");
		if (flipList) {
			std::string list(flipList);
			size_t begin = 0;
			while (begin < list.size()) {
				size_t end = list.find(',', begin);
				std::string token = list.substr(begin, end == std::string::npos
														? std::string::npos : end - begin);
				std::transform(token.begin(), token.end(), token.begin(),
							   [](unsigned char c) { return std::tolower(c); });
				std::string normalizedToken;
				for (char c : token) if (c != '_' && c != ' ') normalizedToken += c;
				if (!normalizedToken.empty() && normalized.find(normalizedToken) != std::string::npos)
					materials.uvFlipU[i] = 1;
				if (end == std::string::npos) break;
				begin = end + 1;
			}
		}
		if (normalized.find("foliage") != std::string::npos ||
			normalized.find("flower") != std::string::npos ||
			normalized.find("hedge") != std::string::npos ||
			normalized.find("leaf") != std::string::npos ||
			normalized.find("plant") != std::string::npos ||
			normalized.find("bush") != std::string::npos ||
			normalized.find("grass") != std::string::npos)
			materials.alphaCutout[i] = 1;
	}
	if (glassOpacity >= 0.0f)
		fprintf(stderr, "  glass opacity override: %d materials -> %.3f\n",
				glassMatched, glassOpacity);
	if (lampMatched > 0)
		fprintf(stderr, "  lamp tint/gain: %d materials <- (%.2f,%.2f,%.2f) x %.2f\n",
				lampMatched, lampTint.x, lampTint.y, lampTint.z, lampGain);
	if (foliageMatched > 0)
		fprintf(stderr, "  foliage flagged: %d materials (per-pixel albedo in kernel)\n",
				foliageMatched);
	if (wineFidelity)
		fprintf(stderr, "  wine fidelity: %d ior (glass %.2f), %d absorption materials (x%.2f)\n",
				wineIorMatched, glassIor, wineSigMatched, wineAbsorbScale);
	if (chromeMatched > 0)
		fprintf(stderr, "  chrome roughness override: %d materials <- %.3f\n",
				chromeMatched, chromeRough);
	if (jarMatched > 0)
		fprintf(stderr, "  jar content roughness override: %d materials <- %.3f\n",
				jarMatched, jarRough);
	if (jarAlbedoMatched > 0)
		fprintf(stderr, "  jar content albedo scale: %d materials <- %.3f\n",
				jarAlbedoMatched, jarAlbedo);
}

std::vector<int> GPUScene::classifyOpaqueMaterials(const MaterialData& materials,
												   const TextureData& textures) {
	std::vector<int> minimumAlpha(textures.unique.size(), 255);
	for (size_t textureIndex = 0; textureIndex < textures.unique.size(); ++textureIndex) {
		const unsigned char* data = textures.data[textureIndex];
		const int channels = textures.channels[textureIndex];
		const int width = textures.widths[textureIndex];
		const int height = textures.heights[textureIndex];
		if (!data || channels < 4 || width <= 0 || height <= 0) continue;
		int minimum = 255;
		const size_t texelCount = size_t(width) * height;
		for (size_t texel = 0; texel < texelCount; texel += 16)
			minimum = std::min(minimum, int(data[texel * channels + 3]));
		minimumAlpha[textureIndex] = minimum;
	}

	std::vector<int> result(materials.opacities.size(), 0);
	int opaqueCount = 0;
	for (size_t materialIndex = 0; materialIndex < result.size(); ++materialIndex) {
		if (materials.alphaCutout[materialIndex] ||
			materials.opacities[materialIndex] < 0.99f)
			continue;
		const int textureId = materials.baseColorTexIds[materialIndex];
		const float minimum = textureId >= 0 && textureId < int(minimumAlpha.size())
			? float(minimumAlpha[textureId]) * (1.0f / 255.0f) : 1.0f;
		if (materials.opacities[materialIndex] * minimum < 0.99f) continue;
		result[materialIndex] = 1;
		++opaqueCount;
	}
	fprintf(stderr, "  SHADOWFAST: %d/%zu materials are provably opaque blockers\n",
			opaqueCount, result.size());
	return result;
}

GPUScene::LightData GPUScene::collectLights(const Model& model,
											const MaterialData& materials,
											float emissionScale) {
	LightData result;
	const auto& faces = model.faces();
	const auto& modelMaterials = model.materials();
	std::unordered_map<const Material*, int> materialIds;
	for (int i = 0; i < int(modelMaterials.size()); ++i)
		materialIds[&modelMaterials[i]] = i;

	struct Record {
		GPULightTri triangle;
		const Material* material = nullptr;
	};
	std::vector<Record> records;
	for (size_t faceIndex = 0; faceIndex < faces.size(); ++faceIndex) {
		const Face& face = faces[faceIndex];
		if (!face.material || !face.material->isEmissive()) continue;
		Record record;
		record.material = face.material;
		record.triangle.v0 = face.v[0];
		record.triangle.v1 = face.v[1];
		record.triangle.v2 = face.v[2];
		record.triangle.faceId = int(faceIndex);
		record.triangle.matId = materialIds[face.material];
		float3 emission = face.material->emissionFactor * emissionScale;
		const int materialId = record.triangle.matId;
		const float gamma = materialId >= 0 && materialId < int(materials.emissionLobeK.size())
			? materials.emissionGamma[materialId] : 5.0f;
		if (face.material->emissionMap && !face.material->emissionMap->empty()) {
			const ImageTexture& texture = *face.material->emissionMap;
			const float2 uv = (face.data[0]->uv + face.data[1]->uv + face.data[2]->uv) * (1.0f / 3.0f);
			const float4 texel = texture.sample(uv.x, uv.y, 0.0f);
			emission *= float3(std::pow(fmaxf(texel.x, 0.0f), gamma),
							   std::pow(fmaxf(texel.y, 0.0f), gamma),
							   std::pow(fmaxf(texel.z, 0.0f), gamma));
		}
		const float luminance = dot(emission, float3(0.299f, 0.587f, 0.114f));
		if (luminance > 200.0f) emission *= 200.0f / luminance;
		record.triangle.emission = emission;
		const float3 edge1 = face.v[1] - face.v[0];
		const float3 edge2 = face.v[2] - face.v[0];
		record.triangle.area = 0.5f * glm::length(glm::cross(edge1, edge2));
		records.push_back(record);
	}

	std::vector<const Material*> objects;
	std::unordered_map<const Material*, int> objectIds;
	for (const auto& record : records) {
		if (objectIds.find(record.material) == objectIds.end()) {
			objectIds[record.material] = int(objects.size());
			objects.push_back(record.material);
		}
	}
	std::sort(records.begin(), records.end(), [&](const Record& a, const Record& b) {
		return objectIds[a.material] < objectIds[b.material];
	});

	const int objectCount = int(objects.size());
	result.objectFirst.assign(objectCount + 1, 0);
	result.objectArea.assign(objectCount, 0.0f);
	result.objectPower.assign(objectCount, 0.0f);
	result.objectCentroid.assign(objectCount, float3(0.0f));
	std::vector<double> cx(objectCount, 0.0), cy(objectCount, 0.0), cz(objectCount, 0.0);
	result.triangles.reserve(records.size());
	for (const auto& record : records) {
		const int object = objectIds[record.material];
		result.objectFirst[object + 1]++;
		result.objectArea[object] += record.triangle.area;
		const float weight = record.triangle.area / 3.0f;
		cx[object] += double(record.triangle.v0.x + record.triangle.v1.x + record.triangle.v2.x) * weight;
		cy[object] += double(record.triangle.v0.y + record.triangle.v1.y + record.triangle.v2.y) * weight;
		cz[object] += double(record.triangle.v0.z + record.triangle.v1.z + record.triangle.v2.z) * weight;
		result.triangles.push_back(record.triangle);
	}
	result.trianglePrefix.resize(result.triangles.size());
	float areaPrefix = 0.0f;
	for (size_t i = 0; i < result.triangles.size(); ++i) {
		areaPrefix += result.triangles[i].area;
		result.trianglePrefix[i] = areaPrefix;
	}
	for (int object = 0; object < objectCount; ++object) {
		result.objectFirst[object + 1] += result.objectFirst[object];
		if (result.objectArea[object] > 0.0f)
			result.objectCentroid[object] = float3(
				float(cx[object] / result.objectArea[object]),
				float(cy[object] / result.objectArea[object]),
				float(cz[object] / result.objectArea[object]));
		if (result.objectFirst[object] < int(result.triangles.size())) {
			const auto& emission = result.triangles[result.objectFirst[object]].emission;
			const float luminance = dot(emission, float3(0.299f, 0.587f, 0.114f));
			result.objectPower[object] = fmaxf(1e-8f, luminance * result.objectArea[object]);
		}
	}
	fprintf(stderr, "LIGHTSTAT: %zu emissive tris in %d objects\n",
			result.triangles.size(), objectCount);
	return result;
}

GPUScene::TextureUploadData GPUScene::uploadTextures(const TextureData& textures) {
	TextureUploadData result;
	const size_t count = textures.unique.size();
	result.formats.assign(count, 0);
	result.blocks.assign(count, nullptr);
	result.byteOffsets.assign(count + 1, 0);
	result.texelOffsets.assign(count + 1, 0);

	long long byteCursor = 0;
	int bcCount = 0, rgbaCount = 0;
	int bcEnable = 1, bcMask = 7;
	if (const char* value = std::getenv("RENDER_BC_TEX"))
		bcEnable = std::atoi(value) != 0;
	if (const char* value = std::getenv("RENDER_BC_FMT"))
		bcMask = std::atoi(value);
	for (size_t i = 0; i < count; ++i) {
		result.byteOffsets[i] = byteCursor;
		const ImageTexture* texture = textures.unique[i];
		const int width = textures.widths[i];
		const int height = textures.heights[i];
		const int format = texture && !texture->compressedBlocks.empty() && !texture->cpuModified
			? texture->bcFormat : -1;
		if (bcEnable && format > 0 && (bcMask & (1 << (format - 1))) &&
			width > 0 && height > 0) {
			const size_t blockWidth = (size_t(width) + 3) / 4;
			const size_t blockHeight = (size_t(height) + 3) / 4;
			const size_t bytes = blockWidth * blockHeight * (format == 1 ? 8u : 16u);
			if (bytes <= texture->compressedBlocks.size()) {
				result.formats[i] = format;
				result.blocks[i] = texture->compressedBlocks.data();
				byteCursor += static_cast<long long>(bytes);
				++bcCount;
				continue;
			}
		}
		byteCursor += static_cast<long long>(width) * height * 4;
		++rgbaCount;
	}
	result.byteOffsets[count] = byteCursor;
	int texelCursor = 0;
	for (size_t i = 0; i < count; ++i) {
		result.texelOffsets[i] = texelCursor;
		texelCursor += textures.widths[i] * textures.heights[i];
	}
	result.texelOffsets[count] = texelCursor;

	// ---- P0 mipmap chain staging ----
	// Levels 1..N (RGBA8, built by generateMipmaps at load) are uploaded to a
	// SEPARATE GPU buffer so the level-0 layout (byteOffsets/texelOffsets)
	// stays bit-identical. Textures with channels != 4 (e.g. HDR-loaded 3ch)
	// are skipped: the kernel's RGBA8 mip fetch assumes 4 bytes/texel.
	// Levels are separate allocations (not contiguous) → flat per-level
	// pointer/size arrays + per-texture [start,count] + per-texture GPU byte
	// offsets are all the kernel needs.
	result.mipLevelCounts.assign(count, 0);
	result.mipLevelStart.assign(count + 1, 0);
	std::vector<long long> mipTexByteOffsets(count + 1, 0);
	long long mipCursor = 0;
	int levelIdx = 0;
	for (size_t i = 0; i < count; ++i) {
		result.mipLevelStart[i] = levelIdx;
		mipTexByteOffsets[i] = mipCursor;
		const ImageTexture* tex = textures.unique[i];
		if (!tex || tex->getChannels() != 4) continue;
		const int levels = tex->getMipLevels();
		int stored = 0;
		for (int l = 1; l <= levels; ++l) {
			const int mw = tex->getMipWidth(l), mh = tex->getMipHeight(l);
			if (mw <= 0 || mh <= 0 || !tex->getMipData(l)) continue;
			result.mipLevelPointers.push_back(tex->getMipData(l));
			result.mipLevelWidths.push_back(mw);
			result.mipLevelHeights.push_back(mh);
			mipCursor += (long long)mw * mh * 4;
			++levelIdx; ++stored;
		}
		result.mipLevelCounts[i] = stored;
	}
	result.mipLevelStart[count] = levelIdx;
	mipTexByteOffsets[count] = mipCursor;
	result.mipTexByteOffsets = mipTexByteOffsets;
	fprintf(stderr, "  Texture storage: %d BC-compressed + %d RGBA8 (%.2f GB GPU layout), "
			"%d mip levels staged (%.2f GB)\n",
			bcCount, rgbaCount, double(byteCursor) / 1e9, levelIdx,
			double(mipCursor) / 1e9);

	if (count > 0) {
		result.uploaded = uploadTexturesToGPU(
			textures.widths.data(), textures.heights.data(), textures.channels.data(),
			textures.data.data(), result.formats.data(), result.blocks.data(),
			result.byteOffsets.data(), int(count), &result.objects, &result.widths,
			&result.heights, &result.rawData,
			result.mipLevelCounts.empty() ? nullptr : result.mipLevelCounts.data(),
			result.mipLevelStart.empty() ? nullptr : result.mipLevelStart.data(),
			result.mipTexByteOffsets.empty() ? nullptr : result.mipTexByteOffsets.data(),
			result.mipLevelPointers.empty() ? nullptr : result.mipLevelPointers.data(),
			result.mipLevelWidths.empty() ? nullptr : result.mipLevelWidths.data(),
			result.mipLevelHeights.empty() ? nullptr : result.mipLevelHeights.data(),
			&result.mipRawData, &result.mipByteOffsetsGpu, &result.mipLevelsGpu,
			&result.mipWidthsGpu, &result.mipHeightsGpu, &result.mipStartGpu);
		if (result.uploaded < int(count))
			fprintf(stderr, "!! WARNING: only %d/%zu textures uploaded to GPU\n",
					result.uploaded, count);
	}
	return result;
}

LinearBVHNode* GPUScene::flattenBVH(const Model& model) {
	return model.bvh().flattenForGPU();
}

GPUScene::SkyData GPUScene::uploadSky(const Model& model) {
	SkyData result;
	const auto& sky = model.skyMap();
	if (sky.empty() || sky.getWidth() <= 0 || sky.getHeight() <= 0 || !sky.getData())
		return result;

	const int pixelCount = sky.getWidth() * sky.getHeight();
	std::vector<float> flatData(size_t(pixelCount) * 3);
	const float3* source = sky.getData();
	for (int i = 0; i < pixelCount; ++i) {
		flatData[size_t(i) * 3 + 0] = source[i].x;
		flatData[size_t(i) * 3 + 1] = source[i].y;
		flatData[size_t(i) * 3 + 2] = source[i].z;
	}

	result.texture = uploadSkyBoxToGPU_float(flatData.data(), sky.getWidth(), sky.getHeight());
	result.width = sky.getWidth();
	result.height = sky.getHeight();
	const auto& cdf = sky.getCDF();
	if (!cdf.empty()) {
		result.cdf = uploadSkyCDF(cdf.data(), int(cdf.size()));
		result.cdfSum = sky.getCDFSum();
	}
	return result;
}

GPUModelData GPUScene::uploadModel(const GeometryData& geometry,
								   const LinearBVHNode* bvhNodes,
								   int numBVHNodes,
								   const GPUMaterialBuffer& materials,
								   const GPULightTri* lightTriangles,
								   int numLightTriangles,
								   const float* trianglePrefix,
								   const int* objectFirst,
								   const float* objectArea,
								   const float* objectPower,
								   const float3* objectCentroid,
								   int numObjects) {
	return uploadModelToGPU(
		geometry.vertices.data(), int(geometry.vertices.size()),
		geometry.normals.data(), geometry.uvs.data(),
		geometry.materialIds.data(), int(geometry.materialIds.size()),
		bvhNodes, numBVHNodes, materials,
		lightTriangles, numLightTriangles, trianglePrefix,
		objectFirst, objectArea, objectPower, objectCentroid, numObjects);
}