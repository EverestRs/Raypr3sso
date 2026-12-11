#pragma once

#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

#include "render_job.h"
#include "scene_presets.h"   // RigProfile (position-aware rig profiles)
#include "camera.h"
#include "model.h"
#include "gpu_scene.h"
#include "render_gpu.h"

class RenderServer {
public:
    RenderServer(std::string bindAddress, std::uint16_t port, std::string token);
    ~RenderServer();

    RenderServer(const RenderServer&) = delete;
    RenderServer& operator=(const RenderServer&) = delete;

    int run();
    void stop();

private:
    // Per-connection event queue (design 8): the GPU worker publishes
    // serialized JSON events; the WebSocket thread drains and sends them.
    // Bounded — a slow consumer drops the oldest events instead of ever
    // blocking the worker, and the producer never touches sockets.
    //
    // A self-pipe (wakeRead/wakeWrite) wakes the WebSocket thread's poll()
    // the moment an event lands, so preview events no longer sit behind the
    // old 200 ms SO_RCVTIMEO polling tick. If the pipe cannot be created the
    // channel still works, the reader just falls back to a timed poll.
    struct EventChannel {
        static constexpr size_t kMaxEvents = 64;
        EventChannel();
        ~EventChannel();
        EventChannel(const EventChannel&) = delete;
        EventChannel& operator=(const EventChannel&) = delete;

        std::mutex mutex;
        std::deque<std::string> queue;
        bool closed = false;

        void push(std::string event);
        bool tryPop(std::string& out) {
            std::lock_guard<std::mutex> lock(mutex);
            if (queue.empty()) return false;
            out = std::move(queue.front());
            queue.pop_front();
            return true;
        }
        void close();
        bool isClosed();
        int waitFd() const { return wakeRead; }
        void drainWake();

    private:
        int wakeRead = -1;
        int wakeWrite = -1;
    };

    // Resident scene registry (design 4.1): one Model+GPUScene per
    // whitelisted modelId, loaded ONCE by the GPU worker, shared read-only
    // by all sessions. Entries are never evicted in this version, so
    // sessions may hold shared_ptrs / raw pointers into them for the
    // lifetime of a render chain.
    struct SceneEntry {
        std::shared_ptr<Model> model;
        std::shared_ptr<GPUScene> scene;
        enum class State { loading, ready, failed } state = State::loading;
        std::string error;
    };

    // Fixed-window rate limiter (design 13): a counter per key that resets
    // every windowSec. Coarse by design — the single GPU worker is the real
    // bottleneck; this just sheds abusive traffic.
    class RateLimiter {
    public:
        bool allow(const std::string& key, int limit, int windowSec) {
            const auto now = std::chrono::steady_clock::now();
            auto& bucket = buckets_[key];
            const auto window = std::chrono::seconds(windowSec);
            if (now - bucket.second >= window) {
                bucket.first = 0;
                bucket.second = now;
            }
            return ++bucket.first <= limit;
        }

    private:
        std::unordered_map<std::string,
                           std::pair<int, std::chrono::steady_clock::time_point>>
            buckets_;
    };

    // ---- 视角续算缓存（README §13.27，第一级）----
    // The full continuation state of a pose: everything that ever folds
    // into the wavefront accumulators. Re-submitting a matching key lets
    // runRenderChunk RESTORE the accumulation on the GPU worker instead of
    // resetting — the chain resumes at the cached sample count,
    // bit-identical to one that never left (seeds are pure functions of
    // (pixel, absolute sample index); see snapshotAccumulation()).
    // The key is EXACT float equality on purpose: goHome re-applies the
    // verbatim preset payload, so the revisit reproduces bit-for-bit; a
    // fuzzy key would silently serve half-shifted radiance.
    // Deliberately NOT in the key: exposure / tint / saturation / bloom /
    // denoise knobs — display-chain only, never folded into the
    // accumulators (the existing A2 reencode path covers those tweaks).
    // Chunk plan (progressive) and chain budget (spp) are included only
    // because ADAPTIVE drop-out timing reads them; with adaptive off they
    // provably cannot change the image, and the comparison below is
    // relaxed in that case.
    struct ViewKey {
        Camera cam;
        int width = 0, height = 0;
        int maxDepth = 0, neeK = 0;
        uint32_t baseSeed = 0;
        int adaptiveMin = 0, adaptiveCheck = 8;
        float adaptiveThresh = 0.02f;
        bool progressive = false;
        int spp = 0;
        bool sunHas = false;
        float sunAz = 0.0f, sunEl = 0.0f, sunInt = 0.0f;
        static bool feq(const float3& a, const float3& b) {
            return a.x == b.x && a.y == b.y && a.z == b.z;
        }
        // The accumulation is keyed on a QUANTISED camera so the browser's
        // lookAt/YXZ euler re-derivation of the same pose (a few 1e-5 drift,
        // plus the 9-digit JSON round-trip) lands in the same bucket. Grids
        // are far below one sub-pixel of jitter:
        //   position 1 mm, direction/up component 1e-4 (~0.006 deg),
        //   fov/focus/coc 1e-3. A pose that straddles a bucket edge simply
        //   misses (cold restart) — quantisation can never merge two views
        //   far enough apart that reprojecting the accumulation shifts
        //   visible geometry.
        static float quant(float v, float step) {
            return std::round(v / step) * step;
        }
        void canonicalize() {
            cam.position = {quant(cam.position.x, 1e-3f),
                            quant(cam.position.y, 1e-3f), quant(cam.position.z, 1e-3f)};
            cam.direction = {quant(cam.direction.x, 1e-4f), quant(cam.direction.y, 1e-4f),
                             quant(cam.direction.z, 1e-4f)};
            cam.up = {quant(cam.up.x, 1e-4f), quant(cam.up.y, 1e-4f), quant(cam.up.z, 1e-4f)};
            cam.fov = quant(cam.fov, 1e-3f);
            cam.focus = quant(cam.focus, 1e-3f);
            cam.coc = quant(cam.coc, 1e-3f);
            sunAz = quant(sunAz, 1e-3f);
            sunEl = quant(sunEl, 1e-3f);
            sunInt = quant(sunInt, 1e-2f);
        }
        bool operator==(const ViewKey& o) const {
            if (!feq(cam.position, o.cam.position) ||
                !feq(cam.direction, o.cam.direction) ||
                !feq(cam.up, o.cam.up) || cam.fov != o.cam.fov ||
                cam.focus != o.cam.focus || cam.coc != o.cam.coc ||
                width != o.width || height != o.height ||
                maxDepth != o.maxDepth || neeK != o.neeK ||
                baseSeed != o.baseSeed || sunHas != o.sunHas ||
                sunAz != o.sunAz || sunEl != o.sunEl || sunInt != o.sunInt)
                return false;
            if (adaptiveMin > 0 || o.adaptiveMin > 0)
                return adaptiveMin == o.adaptiveMin &&
                       adaptiveCheck == o.adaptiveCheck &&
                       adaptiveThresh == o.adaptiveThresh &&
                       progressive == o.progressive && spp == o.spp;
            return adaptiveMin == o.adaptiveMin;   // both off: plan is free
        }
    };
    struct ViewSlot {
        ViewKey key;
        std::vector<unsigned char> blob;   // accumulationSnapshotBytes()
        int samples = 0;                   // nextSample at snapshot time
    };

    struct SessionInfo {
        std::string id;
        std::string modelId;
        // Preset identity + render defaults for delivery-plate parity: the
        // static delivery frames are produced by CLI presets whose spp /
        // canvas / maxDepth / NEE K / adaptive budget are part of the look.
        // The server publishes them so the browser's interactive chain and
        // the "delivery frame" button submit exactly the preset's numbers
        // instead of hardcoded exterior values.
        std::string presetName;
        int presetWidth = 1920, presetHeight = 1061;
        int presetSpp = 0, presetMaxDepth = 16, presetNeeK = 4;
        bool presetAdaptive = false;
        int presetAdaptiveMin = 0, presetAdaptiveCheck = 8;
        float presetAdaptiveThresh = 0.02f;
        uint64_t generation = 0;
        Camera camera;
        // Exact preset pose/config captured at session creation. The delivery
        // flow (POST /home + fidelity render) restores these so the final
        // frame uses bit-identical camera/display values, not JSON-rounded
        // client values.
        Camera homeCamera;
        // Display parameters (design 10.4) + directional sun override (A3):
        // applied at preview encode / task build time, never part of the
        // accumulated radiance — changing them must not reset accumulation.
        // Defaults come from the session preset. sunHas=false means "follow
        // the RENDER_SUN_* env rig"; sunInt=0 with sunHas=true = sun off.
        // Only the display/sun fields are meaningful here; the physical and
        // grade knobs are filled per chunk from the rig profile (or env).
        RenderConfig config;
        RenderConfig homeConfig;
        // Indoor auto-exposure tier (from the preset, design 10.4): when the
        // camera is inside [indoorMin, indoorMax] the client blends the
        // per-render exposure up to indoorExposure (smoothstep over
        // indoorMargin metres). Parameters only — the CLIENT computes the
        // blend and sends `exposure`; indoorExposure 0 = tier disabled.
        float indoorExposure = 0.0f;
        float indoorMin[3] = {0.0f, 0.0f, 0.0f};
        float indoorMax[3] = {0.0f, 0.0f, 0.0f};
        float indoorMargin = 1.5f;
        // Walk-in entry aperture (from the preset): the one opening in the
        // front wall the client may fly through (door glass). Absent/zero =
        // no guided entry. Published via the session JSON; the client uses
        // it for the wheel fly-dolly rail and the wall collision test.
        float entryMin[3] = {0.0f, 0.0f, 0.0f};
        float entryMax[3] = {0.0f, 0.0f, 0.0f};
        // Position-aware rig profiles (parsed from the preset at session
        // creation — delivered per render via the task channel, NEVER via
        // setenv: HTTP threads must not mutate the process env). outdoorProf
        // valid = the camera position picks between the two profiles.
        RigProfile indoorProf, outdoorProf;
        bool activeOutdoor = false;   // profile the accumulation was built with
        // Wavefront pipeline state owned by the session (design 5.2):
        // buffers and accumulation persist across render chunks; reset
        // when the generation or size changes. Destroying it frees CUDA
        // resources: session GC (design 13) erases idle sessions on the
        // GPU worker, so the free is marshaled there like every CUDA op.
        std::unique_ptr<WavefrontRenderContext> wavefront;
        uint64_t accumGeneration = 0;  // generation the accumulation belongs to
        int accumWidth = 0, accumHeight = 0;
        int accumNeeK = 0;             // NEE K the accumulation was built with (4.2)
        // Sun the accumulation was built with (A3): sunHas=false = the env
        // rig (the process env is fixed for the server's lifetime).
        bool accumSunHas = false;
        float accumSunAz = 0.0f, accumSunEl = 0.0f, accumSunInt = 0.0f;
        // Set by submitRender when the accumulation must restart; consumed
        // (and ONLY executed) by runRenderChunk on the GPU worker. The reset
        // itself calls cudaMemset on the context's buffers, so it must never
        // run on an HTTP thread — and running it there would also race the
        // in-flight chunk's final nextSample store (reset lost → the next
        // chain resumes at a stale sample index).
        bool pendingReset = false;
        // The pending reset came from an EXPLICIT client request
        // (resetAccumulation:1, e.g. the CLI-parity repro tools): view
        // resume cache must NOT resurrect a snapshot for it — the caller
        // asked for a cold chain.
        bool pendingResetHard = false;
        // View resume cache (§13.27). ALL fields below are touched on the
        // GPU worker only (chunk execution + GC both run there) — no
        // cross-thread flag dance like pendingReset needs. `liveKey` names
        // the accumulation currently sitting in the device buffers (its
        // sample count is read from the context itself); a view-switch
        // snapshots it into viewCache (front = MRU LRU, byte cap
        // RENDER_VIEW_CACHE_MB) before the reset runs.
        ViewKey liveKey;
        bool liveValid = false;
        std::vector<std::shared_ptr<ViewSlot>> viewCache;
        size_t viewCacheBytes = 0;
        // Latest progressive preview (design 5.2 staging buffer, 阶段三
        // export point): JPEG bytes re-encoded by the GPU worker at every
        // chunk boundary (P1; the final chain frame ALSO encodes a lossless
        // PNG into RenderRecord::finalBytes); read by GET
        // /api/sessions/{id}/preview. Guarded by mutex_.
        std::vector<unsigned char> previewBytes;
        int previewWidth = 0, previewHeight = 0;
        int previewSpp = 0;             // accumulated samples at encode time
        uint64_t previewGeneration = 0;
        uint64_t previewSequence = 0;   // bumps on every encoded preview
        // Reprojection depth (local browser preview): 16-bit little-endian
        // linear view depth aligned to the preview image, sampled on a
        // <=320x240 grid. 0 = sky/no hit. depthScale maps q/65535 to metres.
        std::vector<unsigned char> previewDepth;
        int previewDepthWidth = 0;
        int previewDepthHeight = 0;
        float previewDepthScale = 64.0f;
        // Session expiry (design 13): touched by every camera/render/WS
        // request; GC erases idle sessions on the GPU worker.
        std::chrono::steady_clock::time_point lastActivity =
            std::chrono::steady_clock::now();
        // Live event channels (design 8): weak refs so a disconnected
        // browser never keeps anything alive; pruned on every publish.
        std::vector<std::weak_ptr<EventChannel>> eventChannels;
        RenderScheduler::Job activeJob;
    };

    // One submitted render chain (design 7.4): the render-scoped view of a
    // session's progressive render. Terminal records are evicted above 64
    // (submitRender) and reaped with their session by the GC loop.
    struct RenderRecord {
        std::string sessionId;
        uint64_t generation = 0;
        int width = 0, height = 0;
        std::chrono::steady_clock::time_point startTime =
            std::chrono::steady_clock::now();
        bool timedOut = false;   // chain exceeded the render timeout (13)
        // A4 encode pipeline: set once the encode thread stored this
        // render's preview/final bytes. REST "completed" is gated on it so
        // a poller never sees completed before GET /image can serve bytes.
        bool encoded = false;
        // Final-image landed gate (§13.27 follow-up): `encoded` flips true on
        // EVERY chunk's encode, but a progressive chain only writes finalBytes
        // on the LAST chunk. Gating REST "completed" on `encoded` alone let a
        // poller see completed one encode early and 404 on GET /image?final=1.
        // Set when finalBytes actually lands (or when a chain terminates with
        // no final encode coming — the startSample>=spp short-circuit).
        bool finalReady = false;
        RenderScheduler::Job job;
        std::vector<unsigned char> previewBytes;  // latest preview of this render (JPEG)
        std::vector<unsigned char> finalBytes;  // lossless PNG captured at chain end
        int previewSpp = 0;
        uint64_t previewSequence = 0;
        // Reprojection depth matching previewBytes (see SessionInfo).
        std::vector<unsigned char> depthBytes;
        int depthWidth = 0, depthHeight = 0;
        float depthScale = 64.0f;
    };

    // One chunk of a progressive render chain (design 4.3). Points into
    // registry/session-owned objects; chain continuation re-validates the
    // session and its generation under the server mutex before
    // re-submitting, and registry entries are never evicted.
    struct ChunkTask {
        std::string sessionId;
        std::string renderId;
        uint64_t generation = 0;
        GPUScene* scene = nullptr;
        WavefrontRenderContext* ctx = nullptr;
        Camera camera;
        int width = 0, height = 0;
        int spp = 0, chunkSpp = 0, maxDepth = 0;
        // Progressive chain (批1): geometric chunk plan — each continuation
        // doubles its spp (2,4,8,16,...) so the first preview lands fast and
        // the encode count drops; the final chunk encodes OIDN-only + PNG.
        bool progressive = false;
        // Adaptive per-pixel sampling (批2): the wavefront path supports it;
        // sanitize requires adaptiveMin < the per-chunk spp, so with the
        // geometric plan only the large chunks actually enable it.
        int adaptiveMin = 0, adaptiveCheck = 8;
        float adaptiveThresh = 0.02f;
        uint32_t baseSeed = 0;
        // NEE samples per rough hit (设计 17); resolved (1..8) at submit.
        int neeK = 0;
        // Physical + display + sun config resolved at submit: the session's
        // display/sun overrides merged with the position-aware rig profile
        // (A3). Physical fields feed GPURenderArgs on the GPU worker; display
        // fields feed the Photo on the encode thread.
        RenderConfig config;
        // Display-only re-encode (A2): the chain is already at budget and
        // only display params changed — run a 0-sample finalize+encode
        // instead of restarting the chain.
        bool reencode = false;
        // 精修链的预览走 CLI 同源 NL-means 降噪器（拖动档保持原始快速帧）。
        bool denoise = false;
        // Delivery fidelity: use the console's denoise quality (2) and the
        // adaptive effective average spp (not the budget) for the encode, so
        // a delivery render matches the CLI output exactly.
        bool fidelity = false;
        // Delivery-frame parity: force the CPU display chain + CPU OIDN for
        // this render (see Photo::cpuParity) so the browser's "交付帧" stays
        // byte-reproducible against the CLI even when preview acceleration
        // (RENDER_POST_GPU / RENDER_OIDN_DEVICE=gpu) is on process-wide.
        bool parity = false;
        int denoiseQuality = 0;   // 0 = server default (3)
        // Position-aware rig profile (resolved at submit from the camera
        // position; neutral defaults = "follow the startup env / CLI path").
        bool hasProfile = false;  // true = config overrides the env path
        // View resume cache key (§13.27), filled in buildChunkTaskLocked
        // from the resolved camera + integrator + sun. Chains of one view
        // share it across chunks (advanceChunkChain copies the task).
        ViewKey viewKey;
    };

    // Self-contained preview-encode work item (encode pipeline): filled by
    // the GPU worker at a chunk boundary and handed to the encode thread.
    // Carries NO pointers into session/scene/context objects — those belong
    // to the GPU worker and may be gone or mutated by the time the encode
    // runs. encodePreview() is a pure function of this struct + server state.
    struct EncodeJob {
        std::string sessionId, renderId;
        uint64_t generation = 0;
        int width = 0, height = 0;
        // Camera the accumulation was rendered with: the browser needs it to
        // unproject the depth map into world space for local reprojection.
        Camera camera;
        int spp = 0;              // chain sample budget (final-chunk flag)
        int accumulatedSpp = 0;   // samples already folded into `output`
        // Adaptive effective average spp from getLastGpuAvgSpp() (delivery
        // fidelity: the CLI feeds this, not the budget, to the denoiser).
        int effectiveSpp = 0;
        bool denoise = false;
        bool fidelity = false;
        // Delivery-frame parity: force the CPU display chain + CPU OIDN for
        // this render (see Photo::cpuParity) so the browser's "交付帧" stays
        // byte-reproducible against the CLI even when preview acceleration
        // (RENDER_POST_GPU / RENDER_OIDN_DEVICE=gpu) is on process-wide.
        bool parity = false;
        int denoiseQuality = 0;   // 0 = server default (3)
        bool progressive = false;
        bool emitCompleted = false;  // final chunk: publish render-completed
                                     // after the bytes are stored (so
                                     // GET /image never races the event)
        // Display + grade config carried from the ChunkTask (10.4).
        // hasProfile=false = the encode falls back to the env grade path.
        RenderConfig config;
        bool hasProfile = false;
        std::vector<PerPixelData> output;
    };

    // Encode pipeline: CPU preview encoding (postProcess + JPEG/PNG, 百
    // 毫秒级 at refine resolutions) runs on its own thread so the GPU
    // worker can start the next chunk immediately. Single thread + FIFO
    // keeps per-session preview sequence order. Bounded queue: when full
    // (or during shutdown) the GPU worker encodes synchronously — the old
    // serialized behavior as backpressure.
    static constexpr size_t kMaxEncodeQueue = 4;
    std::mutex encodeMutex_;
    std::condition_variable encodeCv_;
    std::deque<EncodeJob> encodeQueue_;
    bool encodeStopping_ = false;
    std::thread encodeThread_;

    void handleClient(int clientSocket);
    std::string route(const std::string& method,
                      const std::string& path,
                      const std::string& body,
                      int& status,
                      std::string& contentType);
    std::string createSession(const std::string& body, int& status);
    std::string sessionStatus(const std::string& id, int& status);
    // JSON object with the preset's delivery defaults (see SessionInfo).
    static std::string renderDefaultsJson(const SessionInfo& session);
    std::string updateCamera(const std::string& id, const std::string& body, int& status);
    std::string submitRender(const std::string& id, const std::string& body, int& status);
    std::string cancelSession(const std::string& id, int& status);
    // Restore the exact preset camera/config and invalidate the accumulation
    // (delivery flow). Bumps generation, cancels the active chain.
    std::string homeSession(const std::string& id, int& status);
    // Release a session immediately (browser pagehide): cancel the active
    // job, wake its WebSocket channels with a Close, erase it. Keeps the
    // 900 s TTL from holding GPU/render records for a closed tab.
    std::string closeSession(const std::string& id, int& status);
    std::string previewData(const std::string& id, int& status, std::string& contentType);
    // 16-bit linear view depth (application/octet-stream) matching the last
    // encoded preview of a session / render.
    std::string depthData(const std::string& id, int& status, std::string& contentType);
    std::string renderStatus(const std::string& renderId, int& status);
    std::string cancelRender(const std::string& renderId, int& status);
    std::string renderImage(const std::string& renderId, bool finalImage,
                            int& status, std::string& contentType);
    std::string renderDepth(const std::string& renderId, int& status,
                            std::string& contentType);
    bool handleWebSocket(int clientSocket, const std::string& request);
    void runRenderChunk(const ChunkTask& task, const RenderScheduler::Job& job);
    // submitRender / runRenderChunk stages (pure extraction: same order,
    // same semantics; the big functions only orchestrate now).
    struct RenderParams {
        int width = 320, height = 180, spp = 4, maxDepth = 4, chunkSpp = 0;
        bool resetAccumulation = false;
        uint32_t baseSeed = 0x1234;
        float exposure = 0.0f;   // 0 = keep the session's display exposure
        int neeK = 0;            // 0 = process default (设计 17)
        bool denoise = false;
        bool progressive = false;
        // Delivery fidelity (see ChunkTask): denoise with the CLI quality and
        // effective adaptive spp.
        bool fidelity = false;
        // Delivery-frame parity: force the CPU display chain + CPU OIDN for
        // this render (see Photo::cpuParity) so the browser's "交付帧" stays
        // byte-reproducible against the CLI even when preview acceleration
        // (RENDER_POST_GPU / RENDER_OIDN_DEVICE=gpu) is on process-wide.
        bool parity = false;
        int denoiseQuality = 0;
        int adaptiveMin = 0, adaptiveCheck = 8;
        float adaptiveThresh = 0.02f;
        float warmTint = 0.0f, saturationBoost = 0.0f;
        int bloom = -1;
        bool sunAzSet = false, sunElSet = false, sunIntSet = false;
        float sunAz = 0.0f, sunEl = 0.0f, sunInt = 0.0f;
        bool hasCamera = false;
        Camera camera;
    };
    // Body parse + validation. Non-empty return = 400 error JSON (status set).
    std::string parseRenderParams(const std::string& body, RenderParams& p, int& status);
    void mergeSessionOverridesLocked(SessionInfo& session, const RenderParams& p,
                                     bool& displayChanged, bool& sunChanged);
    bool armAccumulationResetLocked(SessionInfo& session, const RenderParams& p,
                                    int effectiveNeeK, bool sunChanged,
                                    uint64_t generation);
    ChunkTask buildChunkTaskLocked(const std::string& id, SessionInfo& session,
                                   SceneEntry& entry, const RenderParams& p,
                                   int effectiveNeeK, uint64_t generation,
                                   bool reencode);
    // View resume cache (§13.27): consume a pending reset on the GPU
    // worker — snapshotting the `live` accumulation into the session's
    // viewCache before the wipe, and RESTORING instead of resetting when
    // the task's key hits a cached slot. Returns the restored sample count
    // (>=0), or -1 when the chain starts from zero (plain reset/continuation).
    // All CUDA + cache work runs under mutex_, same threading rule as the
    // plain resetAccumulation it replaced.
    int consumePendingResetLocked(const ChunkTask& task,
                                  WavefrontRenderContext* ctx);
    void storeViewLocked(SessionInfo& session, const ViewKey& key, int samples,
                         WavefrontRenderContext* ctx);
    static GPURenderArgs makeRenderArgs(const ChunkTask& task, int startSample);
    bool chunkTimedOutLocked(const std::string& renderId);
    static EncodeJob makeEncodeJob(const ChunkTask& task, int accumulated,
                                   int effectiveSpp,
                                   std::vector<PerPixelData>&& output);
    void advanceChunkChain(const ChunkTask& task, const RenderScheduler::Job& job,
                           int accumulated, int startSample);
    // Hand a finished chunk's output to the encode thread (async), or encode
    // synchronously when the queue is full / shutting down.
    void enqueueEncode(EncodeJob&& job);
    // Encode-thread main loop: drains the FIFO until shutdown.
    void encodeLoop();
    // Fan an event JSON out to every live channel of one session (design 8:
    // the GPU worker is the only producer; HTTP threads only consume).
    void publishEvent(const std::string& sessionId, const std::string& event);
    // Fan an event out to every session bound to a model (session-ready).
    void publishEventToModel(const std::string& modelId, const std::string& event);
    // GPU worker task: builds the Model and uploads the GPUScene for a
    // whitelisted modelId (design 7.1: loading never happens on HTTP
    // threads). Marks the registry entry ready or failed when done.
    void loadSceneEntry(const std::string& modelId);
    // 阶段三 export point: tonemap + encode the current accumulation into
    // the session's preview slot. Runs on the ENCODE thread after every
    // productive chunk (synchronously on the GPU worker only as queue-full
    // backpressure); reuses the CLI's exact postProcess pipeline (10.4).
    void encodePreview(const EncodeJob& job);
    // 设计 13 安全项：Origin 校验（回环/null/白名单）、token 比对辅助、
    // session 过期回收（GPU worker 上释放 CUDA 资源）、任务超时上限。
    bool originAllowed(const std::string& origin) const;
    void gcLoop();
    double renderTimeoutSeconds() const;

    // ---- scene-load progress sink (P2-11) ----
    // The engine (Model ctor / GPUScene::load) reports coarse stages through
    // sceneProgress while loadSceneEntry runs on the GPU worker with NO lock
    // held — so the sink may take mutex_ via publishEventToModel. Throttled
    // to stage changes, stage boundaries, or one event per 400ms.
    static void sceneProgressSink(const char* stage, int done, int total);
    static RenderServer* s_self;
    static std::string s_loadingModelId;
    static std::string s_lastStage;
    static std::chrono::steady_clock::time_point s_lastEmit;

    std::string bindAddress_;
    uint16_t port_;
    std::string token_;
    int listenSocket_ = -1;
    std::atomic<bool> stopping_{false};
    std::mutex mutex_;
    uint64_t nextSessionId_ = 1;
    uint64_t nextRenderId_ = 1;
    double sessionTtlSeconds_ = 900.0;
    // Host-RAM byte budget for the view resume cache (§13.27), read from
    // RENDER_VIEW_CACHE_MB (default 1024, 0 = feature off). Process-wide;
    // enforced per session (LRU eviction of oldest untouched slots).
    size_t viewCacheCapBytes_ = 0;
    // Resume level: 1 = exact-key bit-identical resume (default),
    // 2 = additionally seed adjacent views (approximate, §13.27).
    int viewResumeLevel_ = 1;
    // Max source samples a seeded target pixel may inherit (mean preserved;
    // the ongoing chain dilutes the prior).
    int viewSeedSamples_ = 6;
    RateLimiter rateLimiter_;
    std::unordered_map<std::string, SceneEntry> scenes_;
    std::unordered_map<std::string, SessionInfo> sessions_;
    std::unordered_map<std::string, RenderRecord> renders_;
    RenderScheduler scheduler_;
    std::thread gcThread_;
};