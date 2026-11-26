#pragma once

#include "../include/types.h"
#include "component.h"
#include "material.h"
#include "bvh.h"
#include "bvh_gpu.h"
#ifndef __CUDACC__
#include <memory>
#include <string>
#include <vector>
#endif

// ---- GPU Light Structures ----
struct GPUPointLight {
    float3 position;
    float3 color;
    float power;
};

struct GPULightTri {
    float3 v0, v1, v2;
    float3 emission;
    float  area;
    int    faceId;   // source face index; lets implicit hits match NEE picks
    int    matId;    // owning material index; emitter-level MIS matching
};

// ---- GPU Model Data (SoA) ----
struct GPUModelData {
    // SoA triangle data
    float3* vertPositions;    // [numFaces * 3]
    float3* vertNormals;      // [numFaces * 3]
    float2* vertUVs;          // [numFaces * 3]
    int*    materialIds;      // [numFaces]
    int     numFaces;

    // Lights — triangles sorted by object for two-level selection:
    // pick object by power CDF, then a point uniformly over its area
    GPUPointLight* pointLights;
    GPULightTri*   lightTriangles;
    int*           lightObjFirst;    // [numLightObjects+1] tri range per object
    float*         lightObjArea;     // [numLightObjects] total area
    float*         lightObjPower;    // [numLightObjects] luminous power
    float3*        lightObjCentroid; // [numLightObjects] area-weighted center
    float*         lightTriPrefix;   // [numLightTriangles] inclusive area prefix
    int numPointLights;
    int numLightTriangles;
    int numLightObjects;

    // BVH
    LinearBVHNode* bvhNodes;
    int numBVHNodes;

    // Materials (SoA, see 5.3)
    GPUMaterialBuffer materials;
};

#ifndef __CUDACC__
class Model {
public:
    Model() = default;
    Model(Model&&) = default;
    Model& operator=(Model&&) = default;

    // Load FBX scene via assimp
    // allowInteriorBlocker=false for createCombined's parts: the merge copies
    // faces into a new vertex pool, so a part-local blocker's vertex pointers
    // would dangle (the combined scene has a real interior anyway).
    Model(const std::string& model_folder,
          const std::string& model_name,
          const std::string& skyMap_name,
          bool allowInteriorBlocker = true);

    // Create a procedural Cornell box test scene
    static Model createTestScene();

    // Create a single sphere test scene (diffuse|rough|glass)
    static Model createSphereTestScene(const std::string& type);

    // Load several FBX files into ONE scene (single BVH/material/texture
    // pool, e.g. Bistro Interior + Exterior so windows look through).
    static Model createCombined(const std::string& model_folder,
                                const std::vector<std::string>& files,
                                const std::string& skyMap_name);

    // Ray intersection: find closest hit along ray
    HitRecord rayHit(const Ray& ray) const;

    // Shadow test: check occlusion between two points
    bool rayOccluded(const Ray& ray, float maxDist) const;

    // Data access
    const std::vector<Face>& faces() const { return m_faces; }
    const std::vector<Material>& materials() const { return m_materials; }
    const std::vector<LightObject>& lightObjects() const { return m_lightObjects; }
    const BVH& bvh() const { return m_bvh; }
    const SkyBox& skyMap() const { return m_skyMap; }
    Box bounds() const { return m_bvh.bounds(); }

    // GPU export — pack model data into GPU-friendly format
    GPUModelData uploadToGPU() const;

private:
    void addQuad(const float3& v0, const float3& v1,
                 const float3& v2, const float3& v3,
                 const float3& normal, const Material* material);
    void addTriangle(const float3& v0, const float3& v1, const float3& v2,
                     const float3& n0, const float3& n1, const float3& n2,
                     const float2& uv0, const float2& uv1, const float2& uv2,
                     const Material* material);
    void addBox(const float3& center, const float3& halfExtents,
                const Material* material);
    // Q1 blue-window fix: dark inward blocker box behind the window openings
    // of the standalone exterior. Rays that enter the empty shell hit this
    // instead of the sky-lit inner walls (the panes read bright blue: B/G
    // 2.23 vs the official plate's 1.47, measured 2026-11-25). The combined
    // interior+exterior scene does not need it (real interior present).
    // Gated by RENDER_INTERIOR_BLOCKER=1; exterior loads only.
    //   RENDER_BLOCKER_MIN / MAX = "x y z" (default: Bistro interior bounds)
    //   RENDER_BLOCKER_INSET     = metres (default 0.15)
    void addInteriorBlocker(const float3& bmin, const float3& bmax);
    void addSphere(const float3& center, float radius,
                   int segments, int stacks,
                   const Material* material);
    bool importFbx(const std::string& model_folder, const std::string& model_name);
    void finalizeScene(const std::string& skyMap_name);

    std::vector<Face> m_faces;
    std::vector<VertexData> m_vertexData;
    // Stable vertex storage for addInteriorBlocker(): m_vertexData is
    // reserved exactly for the FBX scene (face.data[] holds raw pointers),
    // so the blocker must not grow it. Buffer survives Model moves.
    std::vector<VertexData> m_blockerVerts;
    std::vector<Material> m_materials;
    std::vector<LightObject> m_lightObjects;
    std::vector<ImageTexture> m_textures;
    BVH m_bvh;
    SkyBox m_skyMap;
    // Per-instance flag: the FBX loader reserves m_vertexData for the whole
    // scene up-front because Face.data[] holds raw pointers into it. This
    // MUST be per-Model — a function-level static made a second Model built
    // in the same process (createCombined's parts!) skip the reserve, and
    // push_back reallocations then left most Face.data pointers dangling.
    bool m_vertsReserved = false;
};
#endif
