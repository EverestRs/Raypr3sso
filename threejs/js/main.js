/* =========================================================
 * main.js — 渲染器 / 相机轨道 / 全局光照 / 组装场景
 * ========================================================= */
'use strict';
(function (App) {

  App.boot = function () {
    /* ---------- 渲染器 ---------- */
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, logarithmicDepthBuffer: true });
    } catch (e) {
      document.body.innerHTML = '<p style="color:#889;font:14px sans-serif;padding:2em">此浏览器不支持 WebGL。</p>';
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    document.body.appendChild(renderer.domElement);
    renderer.domElement.style.cursor = 'grab';
    renderer.domElement.addEventListener('contextmenu', (e) => e.preventDefault());

    /* ---------- 场景 ---------- */
    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#070a13');
    // 远程模式是默认入口（展示形态）：?local=1 才进本地便利店 demo。
    // 服务端地址缺省 <页面host>:9151（demo.sh 的默认端口），token 缺省 devtoken。
    const remoteParams = new URLSearchParams(location.search);
    const remoteMode = !remoteParams.get('local');
    let remoteBase;
    if (remoteMode) {
      remoteBase = remoteParams.get('remote') ||
        `${location.protocol}//${location.hostname || '127.0.0.1'}:9151`;
    }

    if (!remoteMode) {
    // 夜空渐变穹顶
    const skyMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      uniforms: {},
      vertexShader: `
        varying vec3 vP;
        void main() {
          vP = position;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }`,
      fragmentShader: `
        varying vec3 vP;
        void main() {
          float h = normalize(vP).y * 0.5 + 0.5;
          vec3 top = vec3(0.055, 0.075, 0.14);
          vec3 mid = vec3(0.10, 0.13, 0.22);
          vec3 bot = vec3(0.028, 0.032, 0.055);
          vec3 c = h > 0.5 ? mix(mid, top, (h - 0.5) * 2.0) : mix(bot, mid, h * 2.0);
          // 地平线城市光晕（偏暖）
          float glow = exp(-abs(normalize(vP).y) * 7.0) * 0.35;
          c += vec3(0.16, 0.11, 0.07) * glow;
          gl_FragColor = vec4(c, 1.0);
        }`,
    });
    const sky = new THREE.Mesh(new THREE.SphereGeometry(70, 24, 16), skyMat);
    scene.add(sky);

    // 稀疏星点
    const starGeo = new THREE.BufferGeometry();
    const starPos = [];
    for (let i = 0; i < 240; i++) {
      const th = Math.random() * Math.PI * 2;
      const ph = Math.acos(rand(0.1, 0.95));
      const r = 62;
      starPos.push(r * Math.sin(ph) * Math.cos(th), r * Math.cos(ph), r * Math.sin(ph) * Math.sin(th));
    }
    function rand(a, b) { return a + Math.random() * (b - a); }
    starGeo.setAttribute('position', new THREE.Float32BufferAttribute(starPos, 3));
    const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({
      color: '#c8d4ee', size: 0.14, sizeAttenuation: true, transparent: true, opacity: 0.55,
    }));
    scene.add(stars);
    }


    /* ---------- 相机 ---------- */
    const camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.3, 200);
    camera.position.set(7.6, 6.4, 11.8);
    // 调试：URL ?cam=x,y,z 可覆盖初始机位
    const camParam = new URLSearchParams(location.search).get('cam');
    if (camParam) {
      const v = camParam.split(',').map(Number);
      if (v.length === 3 && v.every(Number.isFinite)) camera.position.set(v[0], v[1], v[2]);
    }
    // 本地演示（非远程）保留 OrbitControls；远程浏览用第一人称控制
    // （键盘位置 / 鼠标视角 / 滚轮 FOV），两套互不影响。
    let controls = null;
    if (!remoteMode) {
      controls = new THREE.OrbitControls(camera, renderer.domElement);
      controls.target.set(0, 0.85, 0);
      controls.enableDamping = true;
      controls.dampingFactor = 0.07;
      controls.rotateSpeed = 0.75;
      controls.zoomSpeed = 0.9;
      controls.panSpeed = 0.6;
      controls.screenSpacePanning = true;
      controls.minDistance = 4.2;
      controls.maxDistance = 28;
      controls.minPolarAngle = 0.12;
      controls.maxPolarAngle = 1.46;
    }
    const homeTarget = new THREE.Vector3(0, 0.85, 0);
    const targetClamp = new THREE.Vector3();

    /* ---------- 远程渲染控制 ---------- */
    const remote = remoteMode
      ? createRemoteClient(remoteBase, camera, renderer) : null;

    if (!remoteMode) {
    /* ---------- 全局光照 ---------- */
    const hemi = new THREE.HemisphereLight('#2e3d5f', '#0e1119', 0.28);
    scene.add(hemi);
    const moon = new THREE.DirectionalLight('#8fa8e0', 0.42);
    moon.position.set(-7, 10, -5);
    moon.castShadow = true;
    moon.shadow.mapSize.set(2048, 2048);
    moon.shadow.camera.left = -7.5;
    moon.shadow.camera.right = 7.5;
    moon.shadow.camera.top = 7.5;
    moon.shadow.camera.bottom = -7.5;
    moon.shadow.camera.near = 2;
    moon.shadow.camera.far = 26;
    moon.shadow.bias = -0.0006;
    moon.shadow.normalBias = 0.02;
    scene.add(moon);
    scene.add(moon.target);
    // 正面微弱冷补光，避免背光死黑
    const fill = new THREE.DirectionalLight('#4a5c86', 0.12);
    fill.position.set(6, 4, 8);
    scene.add(fill);

    /* ---------- 组装 ---------- */
    const streetRefs = App.buildStreet(scene);
    const storeRefs = App.buildStore(scene);
    App.buildCars(scene);
    const fx = App.buildEffects(scene, storeRefs, streetRefs);
    }


    /* ---------- 循环 ---------- */
    const clock = new THREE.Clock();
    function loop() {
      requestAnimationFrame(loop);
      const dt = Math.min(clock.getDelta(), 0.05);
      const t = clock.elapsedTime;
      if (controls) controls.update();
      if (remote) remote.tick(dt);
      if (!remoteMode) {
        // 目标点限制在底座中心附近
        targetClamp.copy(controls.target).sub(homeTarget);
        if (targetClamp.length() > 2.4) {
          targetClamp.setLength(2.4);
          controls.target.copy(homeTarget).add(targetClamp);
        }
        fx.update(dt, t);
        renderer.render(scene, camera);
      }
      // remote 模式：画面全在 overlay，本地空场景的 renderer.render 每帧
      // 纯属浪费——controls.update() 仍跑（阻尼语义依赖它）。
    }
    loop();

    window.addEventListener('resize', () => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    });
  };

  function createRemoteClient(baseUrl, camera, renderer) {
    const base = baseUrl.replace(/\/$/, '');
    const params = new URLSearchParams(location.search);
    // 展示默认：合并内外景（?model= 可切 bistro-interior / sphere-test），
    // P1 场景切换器运行时可改（同步回 URL）
    let model = params.get('model') || 'bistro';
    // 访问 token（设计 13）：服务端启动时生成/由 RENDER_TOKEN 指定，
    // 通过页面 URL ?token= 传入，附加到所有 HTTP/WS/图片请求。
    // 展示缺省 devtoken（demo.sh 的默认值）。
    const token = params.get('token') || 'devtoken';
    // ---- 第一人称控制（远程浏览）----
    // 键盘控制位置（WASD 水平 / Q 降 E 升 / Shift 加速），左键拖动控制
    // 视角（yaw/pitch），滚轮控制 FOV 变焦。相机不再围绕轨道 target 旋转。
    const look = {
      enabled: true,
      yaw: 0,
      pitch: 0,
      // Camera roll around the view axis. The delivery preset cameras carry
      // a non-world up (PnP solved basis; mostly a small forward tilt plus a
      // tiny roll). Mouse look keeps roll, applySessionCamera derives it from
      // the preset's up.
      roll: 0,
      speed: 3.0,          // m/s（Shift ×2.5）
      keys: new Set(),
    };
    camera.rotation.order = 'YXZ';   // yaw/pitch/roll decomposition for applyLook
    const PITCH_LIMIT = 1.48;            // ±85°
    const FOV_MIN = 20, FOV_MAX = 90;    // 与 FOV 滑条范围 (20..100) 对齐
    const LOOK_SENS = 0.0035;            // rad / px
    function applyLook() {
      camera.rotation.set(look.pitch, look.yaw, look.roll, 'YXZ');
      camera.updateMatrixWorld();
      // Keep `up` consistent with the rolled basis: cameraPayload ships it to
      // the server (the renderer builds the camera basis from direction+up,
      // so a rolled preview must send the rolled up, not (0,1,0)).
      camera.up.set(0, 1, 0).applyEuler(camera.rotation).normalize();
      dbg.lookState = [Number(look.yaw.toFixed(4)), Number(look.pitch.toFixed(4)),
                       Number(look.roll.toFixed(4))];
    }
    function syncLookFromDirection(dir) {
      const d = dir.clone().normalize();
      look.pitch = Math.asin(Math.max(-1, Math.min(1, d.y)));
      look.yaw = Math.atan2(-d.x, -d.z);
      look.roll = 0;
      applyLook();
    }
    // &warp=0 关闭本地重投影（回到旧的模糊帧回退；同时省掉深度下载）。
    const warpEnabled = params.get('warp') !== '0';
    // 远程源帧节奏：本地重投影负责每帧跟手，所以不必 10-15Hz 地取消
    // 在跑渲染（120ms 时每个 8spp 块只跑得到 ~2 个 sample，源帧全是
    // 萤火虫）。默认 300ms 让每个拖动源帧拿到 ~4-8 个 sample。
    const dragMs = Math.max(60, parseInt(params.get('dragMs') || '300', 10) || 300);
    const idleMs = Math.max(150, parseInt(params.get('idleMs') || '400', 10) || 400);
    // 设计 17 的两档画质：拖动预览低分辨率低 spp 快照，停止后渐进精修。
    // 拖动档 8spp：2spp 在昏暗场景（合并内外景的室内）几乎全黑，8spp 在
    // 320×180 下仍然即时。IDLE 档走渐进链（progressive:1，几何 chunk 计划
    // 2,4,8,16,...），分辨率默认 960×540（&idleRes=1280x720 可调）。
    // NEE K 维持服务端默认（K 是全局符号，跨 session 配置有竞争，暂不开放）。
    // 拖动档：8spp 单 chunk（progressive=0）。本地重投影负责跟手，远程帧
    // 只负责“更新源图”；2spp 的 progressive 首帧在 Bistro 室内是纯萤火
    // 虫，重投影后会变成星点拖影，所以这里直接要 8spp 的可用源帧。
    const DRAG = { width: 320, height: 180, sppBudget: 8, maxDepth: 4,
                   neeK: 1, denoise: 1, progressive: 0 };
    const idleRes = (params.get('idleRes') || '960x540')
      .split('x').map(v => Math.max(16, parseInt(v, 10) || 0));
    // 浏览器预览默认关闭自适应采样：本场景实测它只省 ~2% 预算，但在
    // OIDN 下会让终帧的暗部/细节被过度平滑，和离线渲染对不上；均匀
    // 采样 + OIDN 与 /image 终帧观感一致。
    const IDLE = { width: idleRes[0] || 960, height: idleRes[1] || 540,
                   sppBudget: 128, maxDepth: 6, neeK: 2, denoise: 1, progressive: 1 };
    // ---- 交付模式（服务端 RENDER_SHOWCASE_MODEL=bistro-*-delivery）----
    // 交互预览仍是渐进链；点“交付帧”按静态交付的完整配置渲染：与静态帧
    // 同一场景/rig/preset + 原生画布 + preset spp + 单 chunk + CLI 降噪
    // 质量 2 + 同 seed。spp/maxDepth/NEE/adaptive 由服务端从 preset 下发
    // （interior 4096spp/maxDepth16/no adaptive，daylight 2048 adaptive/
    // maxDepth12），不再用外景的硬编码值。
    let deliveryMode = false;
    let deliveryRunning = false;
    let deliveryRenderId = null;
    let deliveryRes = (params.get('deliveryRes') || '0x0')
      .split('x').map(v => Math.max(0, parseInt(v, 10) || 0));
    // 0 = 等待服务端 preset 下发；URL &deliverySpp= 可调试覆盖。
    let deliverySpp = Math.max(0, parseInt(params.get('deliverySpp') || '0', 10) || 0);
    let deliveryDefaults = null;   // {preset,width,height,spp,maxDepth,neeK,adaptive…}
    const DELIVERY = {
      width: deliveryRes[0] || 1920, height: deliveryRes[1] || 1061,
      sppBudget: deliverySpp || 2048, maxDepth: 12, neeK: 0, denoise: 1,
      progressive: 0, fidelity: 1, denoiseQuality: 2,
      // Byte-identity guard: even with the server's GPU preview chain on
      // (RENDER_POST_GPU / RENDER_OIDN_DEVICE=gpu), the delivery frame
      // renders through the CPU display path — the exact CLI pipeline.
      parity: 1,
      adaptiveMin: 0, adaptiveCheck: 8, adaptiveThresh: 0.02
    };
    // Delivery previews keep the plate's native aspect (1920x1061), otherwise
    // a 16:9 preview crops the delivered composition horizontally.
    function plateHeight(width) {
      if (!deliveryDefaults || !deliveryDefaults.width) return Math.max(16, Math.round(width * 9 / 16));
      return Math.max(16, Math.round(width * deliveryDefaults.height / deliveryDefaults.width));
    }
    function applyDeliveryDefaults(d) {
      if (!d || !d.width || !d.height) return;
      deliveryDefaults = d;
      if (deliverySpp <= 0) deliverySpp = d.spp || 2048;
      DELIVERY.width = deliveryRes[0] || d.width;
      DELIVERY.height = deliveryRes[1] || d.height;
      DELIVERY.sppBudget = deliverySpp;
      DELIVERY.maxDepth = d.maxDepth > 0 ? d.maxDepth : 12;
      DELIVERY.neeK = d.neeK > 0 ? d.neeK : 0;
      DELIVERY.adaptiveMin = d.adaptive ? (d.adaptiveMin || 48) : 0;
      DELIVERY.adaptiveCheck = d.adaptiveCheck || 8;
      DELIVERY.adaptiveThresh = d.adaptiveThresh || 0.02;
      // Interactive previews use the same integrator depth + NEE K + OIDN
      // quality as the plate, so lighting/GI match the delivered frame; only
      // resolution and sample count are lower (interactive budget).
      IDLE.maxDepth = DELIVERY.maxDepth;
      // The drag tier stays cheap: it is a transient frame (local depth
      // reprojection covers the motion, the idle chain re-refines after).
      // maxDepth 6 + NEE K1 roughly halves the chunk GPU time; the idle
      // tier keeps the preset's exact depth/NEE for parity.
      DRAG.maxDepth = Math.min(6, DELIVERY.maxDepth);
      IDLE.neeK = 0;
      DRAG.neeK = 1;
      IDLE.fidelity = 1;
      DRAG.fidelity = 1;
      IDLE.denoiseQuality = 2;
      DRAG.denoiseQuality = 2;
      if (!params.has('idleRes')) IDLE.width = 960;
      // The idle canvas keeps the plate's native aspect even when the
      // width came from ?idleRes= (a 16:9 height would crop the delivered
      // composition on the 1920x1061 plates).
      IDLE.height = plateHeight(IDLE.width);
      DRAG.width = 320;
      DRAG.height = plateHeight(320);
      deliverBtn.textContent = '交付帧 ' + deliverySpp + 'spp';
      deliverHint.textContent = '静态交付 · ' + (d.preset || 'preset') +
        ' · ' + DELIVERY.width + '×' + DELIVERY.height + ' · ' +
        deliverySpp + 'spp' + (DELIVERY.adaptiveMin > 0 ? ' 自适应' : '') +
        ' · maxDepth ' + DELIVERY.maxDepth;
    }
    // 页面可覆盖显示曝光（&exposure=1.75）；缺省跟随 session preset
    const exposure = Math.max(0, parseFloat(params.get('exposure')) || 0);
    if (exposure > 0) { DRAG.exposure = exposure; IDLE.exposure = exposure; }
    // 室内自动提亮档（bistro 合并场景）：session-ready 时从服务端读
    // indoorExposure/indoorMin/Max/Margin，之后每次提交按相机位置在
    // 室外档(base)与室内档之间做 smoothstep 混合（display-only，不重置
    // 累积）。&exposure= 手动覆盖时禁用自动档。
    let autoExposure = null;
    // 步入入口（可选的 preset 下发）：前墙上唯一允许穿越的开口（bistro 是
    // 右门扇，下沿延伸到门底）。键盘移动时把前墙当有洞的实心面做碰撞，
    // 其他位置停在墙外；null = 无碰撞。
    let entryBox = null;
    // 运行时手动/自动（P0 曝光滑条）：autoOn=false 时用滑条值；URL &exposure=
    // 视为初始手动值并关闭自动档
    let manualExp = exposure > 0 ? exposure : 0;
    let autoOn = !(exposure > 0);
    // ---- B1 相机：FOV 与景深（?fov= &coc=；coc>0 即开启 DOF，对焦距离
    // 每次提交自动取轨道目标距离）----
    // 缺省 ?fov= 必须是 0（未设置），否则 Math.max(10,0)=10 会把
    // session preset 的标定 FOV（如 bistro 的 40.5）覆盖成 10，画面被
    // 放大约 4 倍。只有 URL 明确给了正数才钳到 10..140。
    const urlFovRaw = parseFloat(params.get('fov')) || 0;
    const urlFov = urlFovRaw > 0 ? Math.min(140, Math.max(10, urlFovRaw)) : 0;
    let fovTouched = urlFov > 0;   // 用户是否改过 FOV（URL 写回与 preset 覆盖用）
    let userFov = urlFov;          // 用户当前 FOV（滚轮/滑条），0 = 跟随 preset
    // 与 FOV 同样的坑：Math.max(0.5, 0)=0.5 会把“未设置”变成“开景深”，
    // 每次提交都带 focus=4/coc=0.5，整个预览（含终帧）都是 DOF 糊的。
    const cocRaw = parseFloat(params.get('coc')) || 0;
    let dofCoc = cocRaw > 0 ? Math.min(6, Math.max(0.5, cocRaw)) : 0;
    // ---- B2 画面（display-only，服务端不重置累积）：?sat= &tint= &bloom= ----
    // *Touched=false / bloom=-1 = 未设置（跟随 session preset 默认）
    let satTouched = params.has('sat');
    let dispSat = Math.min(2, Math.max(0, parseFloat(params.get('sat')) || 1));
    let tintTouched = params.has('tint');
    let dispTint = Math.min(2, Math.max(0.5, parseFloat(params.get('tint')) || 1));
    let dispBloom = params.has('bloom') ? (params.get('bloom') === '1' ? 1 : 0) : -1;
    // ---- B3 太阳（radiance 变化，服务端重置累积重染）：?sun=az,el,int ----
    // sunTouched=false 表示“跟随 session preset 的标定阳光”。此前这里把
    // 滑条默认值 90/12/85 当成用户设置随每次提交发送，覆盖了 bistro 的
    // daylight rig（az30/el48/int8 量级），浏览器渲出来的街景过曝发蓝，
    // 与服务端离线渲染完全对不上。只有 URL 或用户真正动过滑条才发送。
    let sun = null;
    let sunTouched = false;
    if (params.get('sun')) {
      const s = params.get('sun').split(',').map(Number);
      if (s.length === 3 && s.every(v => isFinite(v))) {
        sun = { az: Math.max(0, Math.min(360, s[0])),
                el: Math.max(0, Math.min(90, s[1])),
                int: Math.max(0, Math.min(100, s[2])) };
        sunTouched = true;
      }
    }
    // ---- B4 暂停精修：停手后不再自动触发精修链 ----
    let refinePaused = false;
    function tierExposure(pos) {
      if (!autoOn && manualExp > 0) return manualExp;    // 运行时手动（滑条）
      if (exposure > 0) return exposure;                 // URL 手动覆盖
      if (!autoExposure) return 0;                       // 同步前不发送
      if (!autoExposure.indoor) return 0;                // 无室内档：用 session 默认
      const p = [pos.x, pos.y, pos.z];                   // Vector3 没有下标访问
      // 到 AABB 的有符号距离：外面为正，里面为负。过渡带以墙面为中心，
      // 两侧各 indoorMargin（默认 1.5m）：还没进门时不提前提亮，进门后
      // 再走 1.5m 到满档，两侧都不突兀。
      let over2 = 0, inside = Infinity;
      for (let a = 0; a < 3; ++a) {
        const over = Math.max(autoExposure.min[a] - p[a],
                              p[a] - autoExposure.max[a], 0);
        over2 += over * over;
        inside = Math.min(inside, p[a] - autoExposure.min[a],
                          autoExposure.max[a] - p[a]);
      }
      const d = over2 > 0 ? Math.sqrt(over2) : -Math.max(0, inside);
      const m = Math.max(0.25, autoExposure.margin || 1.5);
      const u = Math.min(1, Math.max(0, (m - d) / (2 * m)));
      const s = u * u * (3 - 2 * u);                     // smoothstep
      return autoExposure.base + (autoExposure.indoor - autoExposure.base) * s;
    }

    let sessionId = null;
    let serverReady = false;
    let generation = 0;
    let socketWanted = false;
    let sock = null;                 // WS 句柄（P1 场景切换时需要关闭旧连接）
    let connectAttempts = 0;
    // 旧帧丢弃（设计 8）：renderId + generation + sequence 三元组
    let submittedRenderId = null;
    let shownRenderId = null;
    let shownSequence = 0;
    let overlayObjUrl = null;   // B5：当前 overlay 的 blob: URL（换帧时 revoke）
    // P1 统计面板数据源：有效 spp / chunk 间隔（预览事件到达间隔中位数）
    let lastSample = 0, lastBudget = 0, lastPrevT = 0;
    const cadence = [];
    // P2-11 加载进度：阶段权重（合并场景 parse/decode 各两轮 → 进度单调不降）
    const LOAD_STAGES = { parse: [0, .2], decode: [.2, .6], geometry: [.6, .72],
                          materials: [.72, .78], upload: [.78, .97], sky: [.97, 1] };
    let loadFrac = 0;
    // P2-12 ETA：样本历史（相邻预览的样本增量 ≈ 当前 chunk 大小）
    const sampleHist = [];
    // P2-13 A/B 对比：当前链首帧 + 对比模式状态
    let chainFirstUrl = null, chainFirstSample = 0;
    let abOn = false, abPct = 50;
    // 相机提交状态机
    let dragTimer = null;
    let idleTimer = null;
    let postInFlight = false;
    let dirty = false;

    const overlay = document.createElement('img');
    overlay.alt = '';
    overlay.hidden = true;
    overlay.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;object-fit:contain;pointer-events:none;z-index:10;transition:filter .25s ease-out,opacity .15s linear;';
    document.body.appendChild(overlay);

    // ---- 本地实时预览：深度图网格重投影 ----
    // 服务端在每张预览旁下发 <=320x240 的 16-bit 线性深度和源相机姿态。
    // 拖动时把深度重建为世界空间网格，用当前 OrbitControls 相机在本地
    // 即时渲染；停手收到精修帧后再切回远端清晰图。没有深度（旧服务端 /
    // 下载失败）时自动回退到原来的模糊帧。
    const WARP_MAX_W = 320, WARP_MAX_H = 240;
    const warpTexture = new THREE.Texture();
    warpTexture.encoding = THREE.sRGBEncoding;
    warpTexture.minFilter = THREE.LinearFilter;
    warpTexture.magFilter = THREE.LinearFilter;
    warpTexture.generateMipmaps = false;

    const warpScene = new THREE.Scene();
    const warpCamera = new THREE.PerspectiveCamera(45, 16 / 9, 0.05, 1000);
    const warpPositions = new Float32Array(WARP_MAX_W * WARP_MAX_H * 3);
    const warpUvs = new Float32Array(WARP_MAX_W * WARP_MAX_H * 2);
    const warpIndices = new Uint32Array((WARP_MAX_W - 1) * (WARP_MAX_H - 1) * 6);
    const warpZs = new Float32Array(WARP_MAX_W * WARP_MAX_H);
    const warpSky = new Uint8Array(WARP_MAX_W * WARP_MAX_H);
    const warpPosAttr = new THREE.BufferAttribute(warpPositions, 3);
    const warpUvAttr = new THREE.BufferAttribute(warpUvs, 2);
    const warpIdxAttr = new THREE.BufferAttribute(warpIndices, 1);
    const warpGeometry = new THREE.BufferGeometry();
    warpGeometry.setAttribute('position', warpPosAttr);
    warpGeometry.setAttribute('uv', warpUvAttr);
    warpGeometry.setIndex(warpIdxAttr);
    warpGeometry.setDrawRange(0, 0);
    const warpMaterial = new THREE.MeshBasicMaterial({
      map: warpTexture, side: THREE.DoubleSide, toneMapped: false
    });
    const warpMesh = new THREE.Mesh(warpGeometry, warpMaterial);
    warpMesh.frustumCulled = false;
    warpScene.add(warpMesh);

    // 背景层：源图先铺满 letterbox 区域，深度网格覆盖其上；重投影的
    // 遮挡空洞会露出旧图颜色而不是黑缝。
    const bgScene = new THREE.Scene();
    const bgCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 10);
    const bgQuad = new THREE.Mesh(
      new THREE.PlaneGeometry(2, 2),
      new THREE.MeshBasicMaterial({
        map: warpTexture, depthTest: false, depthWrite: false, toneMapped: false,
        // 遮挡空洞只透出暗底的旧图，不要让 ghost 和拉伸网格一样清晰。
        transparent: true, opacity: 0.45
      }));
    bgQuad.position.z = -1;
    bgQuad.frustumCulled = false;
    bgScene.add(bgQuad);

    let warpReady = false;       // 最新一帧有可用的深度/相机
    let warpActive = false;      // 当前是否在显示本地重投影
    let warpAspect = 16 / 9;
    let previewFetchKey = null;  // renderId:sequence，同一帧只下载一次
    let previewAbort = null;
    // 本地重投影要的是“最新收到的帧”，不是“最新提交的渲染”：连续拖动时
    // 几乎每帧都会因为客户端已提交更新的 renderId 而被丢弃，网格会停在
    // 拖动起点。这里按 generation 单调接受，epoch 防止跨 session 串帧。
    let previewEpoch = 0;
    let shownFrameGeneration = 0;
    // 当前重投影网格的源帧质量/姿态。低质量新帧（如精修链 2spp 首帧）
    // 不降级源图，除非相机已经走远或源帧太旧。
    let warpSource = null;
    const warpCurrentDir = new THREE.Vector3();

    function setWarpVisible(on) {
      const next = warpEnabled && !!on && warpReady;
      if (next === warpActive) {
        if (!next) overlay.style.opacity = '1';
        return;
      }
      warpActive = next;
      dbg.warpActive = next;
      if (next) dbg.warpShown++;
      overlay.style.opacity = next ? '0' : '1';
      // 低 spp 源帧的萤火虫在重投影后会拉成亮点；轻微模糊让它读作
      // “运动中的大概”，而不是满屏闪烁的星点。
      renderer.domElement.style.filter = next ? 'blur(2px)' : '';
      // 切回远端帧时清掉画布，避免 img 的 letterbox 区域露出上一帧网格。
      if (!next) clearWarpCanvas();
    }

    function clearWarpCanvas() {
      const W = window.innerWidth, H = window.innerHeight;
      renderer.setScissorTest(false);
      renderer.setViewport(0, 0, W, H);
      renderer.setClearColor(0x05070c, 1);
      renderer.clear();
    }

    // 从 16-bit 线性深度 + 源相机重建世界空间网格。深度按 320x240 上限
    // 采样；天空（q=0）放在远壳上，轮廓/深度跳变的格子丢弃避免拉丝。
    function buildWarpMesh(depth, dw, dh, srcW, srcH, cam) {
      if (!depth || dw < 2 || dh < 2 || dw > WARP_MAX_W || dh > WARP_MAX_H) return false;
      const fwd = new THREE.Vector3(cam.direction[0], cam.direction[1], cam.direction[2]);
      if (fwd.lengthSq() < 1e-8) return false;
      fwd.normalize();
      const up = new THREE.Vector3(cam.up[0], cam.up[1], cam.up[2]).normalize();
      const right = new THREE.Vector3().crossVectors(fwd, up);
      if (right.lengthSq() < 1e-8) return false;
      right.normalize();
      const vUp = new THREE.Vector3().crossVectors(right, fwd);
      const camPos = new THREE.Vector3(cam.position[0], cam.position[1], cam.position[2]);
      const tanFov = Math.tan((cam.fov || 45) * 0.5 * Math.PI / 180);
      const aspect = srcW / srcH;
      const depthScale = cam.depthScale > 0 ? cam.depthScale : 64;
      const SKY_DIST = 200;
      const ray = new THREE.Vector3();
      for (let y = 0; y < dh; ++y) {
        const ndcY = (1 - 2 * (y + 0.5) / dh) * tanFov;
        for (let x = 0; x < dw; ++x) {
          const i = y * dw + x;
          const p3 = i * 3, p2 = i * 2;
          const ndcX = (2 * (x + 0.5) / dw - 1) * aspect * tanFov;
          ray.copy(fwd).addScaledVector(right, ndcX).addScaledVector(vUp, ndcY).normalize();
          const q = depth[i];
          const z = (q / 65535) * depthScale;
          if (q === 0 || z < 1e-3) {
            warpSky[i] = 1;
            warpZs[i] = 0;
            warpPositions[p3] = camPos.x + ray.x * SKY_DIST;
            warpPositions[p3 + 1] = camPos.y + ray.y * SKY_DIST;
            warpPositions[p3 + 2] = camPos.z + ray.z * SKY_DIST;
          } else {
            warpSky[i] = 0;
            warpZs[i] = z;
            const t = z / Math.max(1e-4, ray.dot(fwd));
            warpPositions[p3] = camPos.x + ray.x * t;
            warpPositions[p3 + 1] = camPos.y + ray.y * t;
            warpPositions[p3 + 2] = camPos.z + ray.z * t;
          }
          warpUvs[p2] = (x + 0.5) / dw;
          warpUvs[p2 + 1] = 1 - (y + 0.5) / dh;
        }
      }
      let n = 0;
      for (let y = 0; y < dh - 1; ++y) {
        for (let x = 0; x < dw - 1; ++x) {
          const i00 = y * dw + x, i10 = i00 + 1, i01 = i00 + dw, i11 = i01 + 1;
          const skyCount = warpSky[i00] + warpSky[i10] + warpSky[i01] + warpSky[i11];
          let keep = false;
          if (skyCount === 4) {
            keep = true;
          } else if (skyCount === 0) {
            const mn = Math.min(warpZs[i00], warpZs[i10], warpZs[i01], warpZs[i11]);
            const mx = Math.max(warpZs[i00], warpZs[i10], warpZs[i01], warpZs[i11]);
            keep = mn > 0 && mx < mn * 2.0;   // 轮廓/深度跳变不连三角面
          }
          if (!keep) continue;
          warpIndices[n++] = i00; warpIndices[n++] = i10; warpIndices[n++] = i01;
          warpIndices[n++] = i10; warpIndices[n++] = i11; warpIndices[n++] = i01;
        }
      }
      warpPosAttr.updateRange.offset = 0;
      warpPosAttr.updateRange.count = dw * dh * 3;
      warpPosAttr.needsUpdate = true;
      warpUvAttr.updateRange.offset = 0;
      warpUvAttr.updateRange.count = dw * dh * 2;
      warpUvAttr.needsUpdate = true;
      warpIdxAttr.updateRange.offset = 0;
      warpIdxAttr.updateRange.count = n;
      warpIdxAttr.needsUpdate = true;
      warpGeometry.setDrawRange(0, n);
      warpAspect = aspect;
      return n > 0;
    }

    // 源帧姿态与当前帧的差异（弧度 / 米），用于决定是否接受低质量新帧。
    function sourceDelta(src, cam) {
      const a = new THREE.Vector3(src.dir[0], src.dir[1], src.dir[2]).normalize();
      const b = new THREE.Vector3(cam.direction[0], cam.direction[1],
                                  cam.direction[2]).normalize();
      const dot = Math.min(1, Math.max(-1, a.dot(b)));
      const angle = Math.acos(dot);
      const dx = src.pos[0] - cam.position[0];
      const dy = src.pos[1] - cam.position[1];
      const dz = src.pos[2] - cam.position[2];
      return { angle, pos: Math.sqrt(dx * dx + dy * dy + dz * dz) };
    }

    // ---- 进门自动下沉 ----
    // 从门洞上方飞进来时（y > 1.75），跨入室内 AABB 的瞬间自动缓降到
    // 步行高度 1.7m，并把俯仰角缓慢抬平到 -5° 左右。第一人称下没有
    // OrbitControls 的极角钳制，直接改 y / pitch 不会反弹。
    // 离开室内立即取消；再次进入会重新触发；下沉结束后补一次精修提交。
    let sinkActive = false;
    let wasIndoor = false;
    function updateAutoSink(dt) {
      if (!entryBox || !autoExposure) return;
      const inside = indoorContains(camera.position);
      dbg.sinkState = [sinkActive ? 1 : 0, inside ? 1 : 0,
                       Number(camera.position.y.toFixed(3))];
      if (inside && !wasIndoor && camera.position.y > WALK_HEIGHT + 0.05) {
        sinkActive = true;
        dbg.autoSink = (dbg.autoSink || 0) + 1;
      }
      wasIndoor = inside;
      if (!sinkActive) return;
      if (!inside) { sinkActive = false; return; }
      const dy = WALK_HEIGHT - camera.position.y;
      if (Math.abs(dy) < 0.02) {
        sinkActive = false;
        dbg.sinkY = camera.position.y;
        // 下沉结束的机位才是最终视角：补一次精修提交，避免画面停在
        // 中途高度（下沉只改本地相机，不会自动触发服务端渲染）。
        lastCameraChange = performance.now();
        if (serverReady) scheduleIdle();
        return;
      }
      const step = Math.max(0, Math.min(dt, 0.1));
      camera.position.y += dy * (1 - Math.exp(-step * 4.5));
      // 抬平视线（-15° → 约 -5°）
      look.pitch += (-0.09 - look.pitch) * (1 - Math.exp(-step * 2.0));
      applyLook();
      dbg.liveCam = [camera.position.x, camera.position.y, camera.position.z];
    }

    function tickWarp(dt) {
      if (!warpActive || !warpReady) return;
      // 单层深度网格无法表达快速甩动产生的新视差：偏差过大时三角形会被
      // 拉成长条，此时回退到远端旧帧（模糊）。门限按“源帧节奏”定：GPU 预
      // 览链下拖动档 ~0.8s 一帧，正常甩视角一秒内 <0.6rad / <1.8m，旧门限
      // （0.35rad / 1.2m / 2.5s）在快甩时频繁触发——画面冻结成旧帧、下一
      // 张远端帧到达再瞬间跳变，正是“先卡后跳”的观感来源。放宽后回退只在
      // 真正的极限甩动/源帧断流时发生。
      if (warpSource) {
        warpCurrentDir.set(0, 0, -1).applyQuaternion(camera.quaternion);
        const d = sourceDelta(warpSource, {
          position: [camera.position.x, camera.position.y, camera.position.z],
          direction: [warpCurrentDir.x, warpCurrentDir.y, warpCurrentDir.z]
        });
        const age = performance.now() - warpSource.time;
        if (d.angle > 0.6 || d.pos > 1.8 || age > 4000) {
          dbg.warpFallback = (dbg.warpFallback || 0) + 1;
          setWarpVisible(false);
          return;
        }
      }
      warpCamera.position.copy(camera.position);
      warpCamera.quaternion.copy(camera.quaternion);
      warpCamera.fov = camera.fov;
      warpCamera.aspect = warpAspect;
      warpCamera.updateProjectionMatrix();
      const W = window.innerWidth, H = window.innerHeight;
      const ar = warpAspect > 0 ? warpAspect : 16 / 9;
      let w = W, h = W / ar;
      if (h > H) { h = H; w = H * ar; }
      const x = (W - w) / 2, y = (H - h) / 2;
      renderer.setScissorTest(false);
      renderer.setViewport(0, 0, W, H);
      renderer.setClearColor(0x05070c, 1);
      renderer.clear();
      renderer.setScissorTest(true);
      renderer.setScissor(x, y, w, h);
      renderer.setViewport(x, y, w, h);
      renderer.autoClear = false;
      renderer.render(bgScene, bgCamera);
      renderer.render(warpScene, warpCamera);
      renderer.autoClear = true;
      renderer.setScissorTest(false);
    }

    // ---- 展示 UI 包装（批：可展示性）----
    const style = document.createElement('style');
    style.textContent = `
      .re-chip { position:fixed; z-index:11; pointer-events:none; color:#e2e8f0;
        background:rgba(5,7,12,.72); border-radius:6px; backdrop-filter:blur(2px); }
      .re-title { top:12px; left:12px; padding:8px 12px; font:600 14px/1.3 system-ui,sans-serif; }
      .re-title small { display:block; font:400 11px/1.4 system-ui,sans-serif; color:#94a3b8; }
      .re-hint { bottom:14px; left:50%; transform:translateX(-50%); padding:6px 12px;
        font:12px system-ui,sans-serif; color:#94a3b8; transition:opacity 1.2s; }
      .re-status { left:12px; bottom:12px; padding:8px 10px 7px; width:250px;
        font:12px monospace; }
      .re-bar { height:3px; margin-bottom:6px; background:rgba(148,163,184,.25);
        border-radius:2px; overflow:hidden; }
      .re-bar i { display:block; height:100%; width:0%; background:#60a5fa;
        border-radius:2px; transition:width .3s; }
      .re-bar.indet i { width:35% !important; animation:re-slide 1.1s ease-in-out infinite; }
      @keyframes re-slide { 0%{margin-left:-35%} 100%{margin-left:100%} }
      .re-bar.done { opacity:0; transition:opacity .8s; }
      .re-ctl { position:fixed; top:12px; right:12px; z-index:11; display:flex;
        flex-direction:column; gap:6px; }
      .re-btn { width:34px; height:34px; border-radius:6px; background:rgba(5,7,12,.72);
        border:1px solid rgba(148,163,184,.25); color:#e2e8f0; cursor:pointer;
        display:flex; align-items:center; justify-content:center; padding:0; }
      .re-btn:hover { background:rgba(15,23,42,.88); border-color:rgba(148,163,184,.55); }
      .re-btn svg { width:17px; height:17px; stroke:#e2e8f0; fill:none;
        stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round; }
      /* 面板让开右缘按钮栏（34px 按钮 + 12px 边距），否则展开后盖住自己的
         开关按钮，面板变得无法关闭。 */
      .re-panel { position:fixed; top:52px; right:56px; z-index:11; width:228px;
        padding:10px 12px 12px; border-radius:6px; background:rgba(5,7,12,.85);
        border:1px solid rgba(148,163,184,.25); color:#e2e8f0;
        font:12px system-ui,sans-serif; max-height:calc(100vh - 70px);
        overflow-y:auto; }
      .re-panel::-webkit-scrollbar { width:6px; }
      .re-panel::-webkit-scrollbar-thumb { background:rgba(148,163,184,.4);
        border-radius:3px; }
      .re-panel h4 { margin:2px 0 7px; font-size:11px; color:#94a3b8;
        font-weight:600; letter-spacing:.05em; text-transform:uppercase; }
      .re-q { display:flex; gap:4px; flex-wrap:wrap; }
      .re-q button { flex:1 1 44%; padding:5px 4px; font:11px system-ui,sans-serif;
        color:#cbd5e1; background:rgba(148,163,184,.12); border:1px solid transparent;
        border-radius:4px; cursor:pointer; }
      .re-q button.on { background:rgba(96,165,250,.25); color:#fff;
        border-color:rgba(96,165,250,.55); }
      .re-row { display:flex; align-items:center; gap:8px; margin-top:11px; }
      .re-row input[type=range] { flex:1; accent-color:#60a5fa; min-width:0; }
      .re-row .re-ev { min-width:28px; text-align:right; font-family:monospace; }
      .re-row label { display:flex; gap:4px; align-items:center; color:#cbd5e1;
        cursor:pointer; white-space:nowrap; }
      .re-row input[type=checkbox] { accent-color:#60a5fa; }
      .re-err { position:fixed; inset:0; z-index:12; display:flex; align-items:center;
        justify-content:center; background:rgba(4,6,10,.55); }
      .re-err[hidden] { display:none; }
      .re-err .card { background:rgba(10,14,22,.95); border:1px solid rgba(148,163,184,.35);
        border-radius:10px; padding:22px 26px; max-width:420px; text-align:center;
        font:14px/1.7 system-ui,sans-serif; color:#e2e8f0; }
      .re-err .card code { display:block; margin:10px 0 14px; padding:8px 10px;
        background:rgba(148,163,184,.12); border-radius:5px; font:12px monospace;
        color:#93c5fd; }
      .re-err .card button { padding:7px 18px; border-radius:5px; cursor:pointer;
        border:1px solid rgba(96,165,250,.5); background:rgba(96,165,250,.2);
        color:#e2e8f0; font:13px system-ui,sans-serif; }
      .re-err .card button:hover { background:rgba(96,165,250,.35); }
      .re-hideui .re-chip, .re-hideui .re-ctl, .re-hideui .re-panel { display:none; }
      .re-ab { position:fixed; inset:0; width:100%; height:100%; object-fit:contain;
        pointer-events:none; z-index:10; }
      .re-ab-div { position:fixed; top:0; bottom:0; width:2px; background:#60a5fa;
        z-index:11; cursor:ew-resize; }
      .re-ab-div::after { content:''; position:absolute; top:50%; left:-8px;
        width:18px; height:18px; margin-top:-9px; border-radius:50%;
        background:#60a5fa; box-shadow:0 0 6px rgba(0,0,0,.6); }
      .re-ab-tag { position:fixed; top:60px; z-index:11; padding:4px 8px;
        font:11px monospace; background:rgba(5,7,12,.72); color:#e2e8f0;
        border-radius:4px; pointer-events:none; }
      @media (pointer: coarse) {
        .re-chip { font-size:13px; }
        .re-title { padding:10px 14px; }
        .re-btn { width:44px; height:44px; }
        .re-btn svg { width:20px; height:20px; }
        .re-panel { width:262px; }
        .re-status { width:300px; }
      }`;
    document.head.appendChild(style);

    const title = document.createElement('div');
    title.className = 're-chip re-title';
    title.innerHTML = 'Raypr3sso <small>CUDA path tracing · remote progressive viewer</small>';
    document.body.appendChild(title);

    const hint = document.createElement('div');
    hint.className = 're-chip re-hint';
    hint.textContent = '左键拖动 视角 · WASD 移动 · Q/E 升降 · 滚轮 变焦 · 停手自动精修';
    document.body.appendChild(hint);
    setTimeout(() => { hint.style.opacity = '0'; }, 9000);

    const status = document.createElement('div');
    status.className = 're-chip re-status';
    status.innerHTML = '<div class="re-bar indet"><i></i></div><span>remote: connecting</span>';
    document.body.appendChild(status);
    const bar = status.querySelector('.re-bar');
    function setBar(fraction) {
      // fraction 0..1 → 确定性收敛进度；null → 不确定动画（场景加载中）
      if (fraction == null) { bar.className = 're-bar indet'; bar.querySelector('i').style.width = ''; }
      else {
        bar.className = 're-bar' + (fraction >= 1 ? ' done' : '');
        bar.querySelector('i').style.width = (Math.min(1, fraction) * 100).toFixed(1) + '%';
      }
    }
    function show(text) {
      status.querySelector('span').textContent = 'remote: ' + text;
      // 依据状态文本切换加载/收敛条形态（保持 'remote: ' 前缀供 E2E 探针）
      if (/loading|connecting|unavailable/.test(text)) setBar(null);
    }

    // ---- 控制面板（P0：保存帧 / 回位 / 质量档 / 曝光 / 全屏；B1-B4：相机 /
    // 画面 / 太阳 / 暂停精修）----
    const SVG = {
      settings: '<svg viewBox="0 0 24 24"><line x1="4" y1="6" x2="20" y2="6"/><circle cx="14" cy="6" r="2.2"/><line x1="4" y1="12" x2="20" y2="12"/><circle cx="8" cy="12" r="2.2"/><line x1="4" y1="18" x2="20" y2="18"/><circle cx="16" cy="18" r="2.2"/></svg>',
      save: '<svg viewBox="0 0 24 24"><path d="M12 4v10m0 0l-4-4m4 4l4-4M5 19h14"/></svg>',
      home: '<svg viewBox="0 0 24 24"><path d="M4 11l8-7 8 7M6 10v9h12v-9"/></svg>',
      full: '<svg viewBox="0 0 24 24"><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg>',
      pause: '<svg viewBox="0 0 24 24"><path d="M9 5v14M15 5v14"/></svg>',
      play: '<svg viewBox="0 0 24 24"><path d="M8 5l11 7-11 7z"/></svg>'
    };
    const ctl = document.createElement('div');
    ctl.className = 're-ctl';
    const mkBtn = (id, icon, title, fn) => {
      const b = document.createElement('button');
      b.id = 're-btn-' + id;
      b.className = 're-btn'; b.title = title; b.innerHTML = icon;
      b.addEventListener('click', fn);
      ctl.appendChild(b);
      return b;
    };
    const panel = document.createElement('div');
    panel.className = 're-panel';
    panel.hidden = true;

    let saving = false;
    function saveFrame(renderId, force) {
      // 无损 PNG（服务端 /image = 精修终帧）；页面与服务器跨端口，用
      // fetch+blob 下载（a[download] 对跨源 URL 会被浏览器忽略）。
      const rid = renderId || submittedRenderId;
      if (!rid || saving) return;
      // /image 只在链终帧的编码落盘后存在；中途点击会 404。
      if (!force && !(lastBudget > 0 && lastSample >= lastBudget)) {
        show('仍在精修，完成后再保存');
        return;
      }
      saving = true;
      fetch(endpoint(authPath(`/api/renders/${rid}/image`)))
        .then(r => { if (!r.ok) throw new Error(r.status); return r.blob(); })
        .then(b => {
          const a = document.createElement('a');
          a.href = URL.createObjectURL(b);
          a.download = `raypr3sso_${rid}.png`;
          document.body.appendChild(a); a.click(); a.remove();
          setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        })
        .catch(() => show('保存失败'))
        .finally(() => { saving = false; });
    }

    // ---- 模糊→清晰（反馈：移动视角后由模糊变清晰，而非黑屏到出现）----
    // 拖动档帧固定 4px 模糊（低 spp 的"大概"观感）；精修帧随 spp 5→0px；
    // 相机一开始移动就把当前（旧）帧糊 4px——旧帧全程保留，不出现黑屏。
    function applyBlur(sample, budget) {
      if (abOn) { overlay.style.filter = ''; return; }
      // 所有预览帧都用 OIDN 强降噪后，旧的 4–5px “遮噪”模糊反而把
      // 首帧街景糊成一团。只保留 1.5–2px 的运动柔化，随预算收敛到 0。
      const frac = budget > 0 ? sample / budget : 1;
      const blurPx = budget <= 16 ? 1.5 : 2.0 * (1 - Math.min(1, frac));
      overlay.style.filter = `blur(${Math.max(0, blurPx).toFixed(1)}px)`;
    }
    let presetCam = null;   // session-ready 时的标定机位（服务端 preset）
    function applySessionCamera(info) {
      const c = info.camera;
      camera.position.set(c.position[0], c.position[1], c.position[2]);
      camera.fov = c.fov;
      camera.updateProjectionMatrix();
      // Preset cameras are not always world-up: the interior delivery plates
      // were PnP-solved with a slightly tilted basis (up has a forward
      // component and a small roll). Rebuild the exact basis with lookAt,
      // then read it back as YXZ so mouse look continues from the same basis
      // instead of snapping to a pure direction-derived yaw/pitch.
      if (c.up) {
        camera.up.set(c.up[0], c.up[1], c.up[2]).normalize();
        const target = new THREE.Vector3(c.position[0], c.position[1], c.position[2])
          .add(new THREE.Vector3(c.direction[0], c.direction[1], c.direction[2]));
        camera.lookAt(target);
        camera.rotation.reorder('YXZ');
        look.yaw = camera.rotation.y;
        look.pitch = camera.rotation.x;
        look.roll = camera.rotation.z;
        camera.updateMatrixWorld();
        camera.up.set(0, 1, 0).applyEuler(camera.rotation).normalize();
        dbg.lookState = [Number(look.yaw.toFixed(4)), Number(look.pitch.toFixed(4)),
                         Number(look.roll.toFixed(4))];
      } else {
        syncLookFromDirection(
          new THREE.Vector3(c.direction[0], c.direction[1], c.direction[2]));
      }
      presetCam = c;
    }
    function goHome() {
      if (!presetCam) return;
      applySessionCamera({ camera: presetCam });
      setBar(0);
      show(model + ' ready');
      scheduleDrag();
      scheduleIdle();
    }
    function toggleFullscreen() {
      document.fullscreenElement
        ? document.exitFullscreen()
        : document.documentElement.requestFullscreen();
    }

    // 质量档：改 IDLE 分辨率并立即触发一次精修（服务端在分辨率变化时
    // 自动重置累积，无需刷新页面）。
    const QUALITIES = [
      { name: '流畅', w: 640, h: 360 },
      { name: '标准', w: 960, h: 540 },
      { name: '高清', w: 1280, h: 720 },
      { name: '超清', w: 1920, h: 1080 }
    ];
    let qualityIdx = QUALITIES.findIndex(
      q => q.w === IDLE.width && q.h === IDLE.height);
    if (qualityIdx < 0) qualityIdx = 1;
    function setQuality(i) {
      qualityIdx = i;
      IDLE.width = QUALITIES[i].w;
      // Delivery plates keep their native aspect; the generic viewer uses the
      // 16:9 tiers unchanged.
      IDLE.height = (deliveryMode && deliveryDefaults)
        ? plateHeight(QUALITIES[i].w) : QUALITIES[i].h;
      syncUrl();
      qRow.querySelectorAll('button')
        .forEach((b, j) => b.classList.toggle('on', j === i));
      updateStats();
      if (serverReady) submitRender(IDLE);
    }

    // 与统计面板互斥（原来只单向：统计打开时隐藏设置，反之两板同位叠放）。
    mkBtn('settings', SVG.settings, '质量 / 曝光', () => {
      panel.hidden = !panel.hidden;
      if (!panel.hidden) statsPanel.hidden = true;
    });
    mkBtn('save', SVG.save, '保存当前帧 (PNG)', saveFrame);
    mkBtn('home', SVG.home, '回到标定机位 (R)', goHome);
    mkBtn('full', SVG.full, '全屏 (F)', toggleFullscreen);
    document.body.appendChild(ctl);

    // 设置面板内容。注意：曝光滑条必须是面板里第一个 input[type=range]
    // （E2E 脚本以 .re-panel input[type=range] 定位它）。
    const rowHtml = (label, input, valId) =>
      `<div class="re-row"><span>${label}</span>${input}` +
      (valId ? `<span class="re-ev" id="${valId}"></span>` : '') + `</div>`;
    const rangeHtml = (id, min, max, step, val) =>
      `<input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${val}">`;
    panel.innerHTML = '<h4>精修分辨率</h4><div class="re-q"></div>'
      + rowHtml('曝光',
          rangeHtml('re-in-exp', 0.5, 8, 0.1, (exposure > 0 ? exposure : 2.5).toFixed(1)),
          're-v-exp')
      + `<div class="re-row"><label title="室内自动提亮档按相机位置混合；手动时用滑条值">`
        + `<input type="checkbox" id="re-in-expauto" ${exposure > 0 ? '' : 'checked'}>自动</label></div>`
      + '<h4>画面</h4>'
      + `<div class="re-row"><label title="亮部溢光（display-only，即时生效）">`
        + `<input type="checkbox" id="re-in-bloom">Bloom 溢光</label></div>`
      + rowHtml('饱和', rangeHtml('re-in-sat', 0, 2, 0.05, dispSat > 0 ? dispSat : 1), 're-v-sat')
      + rowHtml('暖色', rangeHtml('re-in-tint', 0.5, 2, 0.05, dispTint > 0 ? dispTint : 1), 're-v-tint')
      + '<h4>相机</h4>'
      + rowHtml('FOV', rangeHtml('re-in-fov', 20, 100, 1, 45), 're-v-fov')
      + `<div class="re-row"><label title="景深：对焦距离自动取观察目标，光圈控制虚化强度">`
        + `<input type="checkbox" id="re-in-dof">景深</label></div>`
      + rowHtml('光圈', rangeHtml('re-in-coc', 0.5, 6, 0.1, dofCoc > 0 ? dofCoc : 2), 're-v-coc')
      + '<h4>太阳</h4>'
      + rowHtml('方位', rangeHtml('re-in-sunaz', 0, 360, 1, sun ? sun.az : 90), 're-v-sunaz')
      + rowHtml('高度', rangeHtml('re-in-sunel', 0, 90, 1, sun ? sun.el : 12), 're-v-sunel')
      + rowHtml('强度', rangeHtml('re-in-sunint', 0, 100, 1, sun ? sun.int : 85), 're-v-sunint')
      // 交付：仅交付模式显示（服务端 showcase = 静态交付 plate）
      + '<div id="re-deliver-wrap" hidden><h4 style="margin-top:12px">交付</h4>'
      + '<div class="re-row"><button id="re-btn-deliver" style="flex:1;padding:6px 8px;'
      + 'border-radius:4px;border:1px solid rgba(96,165,250,.5);'
      + 'background:rgba(96,165,250,.2);color:#e2e8f0;cursor:pointer;'
      + 'font:12px system-ui,sans-serif">交付帧'
      + (deliverySpp > 0 ? ' ' + deliverySpp + 'spp' : '') + '</button></div>'
      + '<div class="re-row" id="re-deliver-hint" style="margin-top:4px;'
      + 'color:#94a3b8;font-size:11px">静态交付 plate · 等待 preset…</div>'
      + '<div class="re-q" id="re-plates" hidden style="margin-top:6px"></div></div>';
    document.body.appendChild(panel);
    const deliverWrap = document.getElementById('re-deliver-wrap');
    const deliverBtn = document.getElementById('re-btn-deliver');
    const deliverHint = document.getElementById('re-deliver-hint');
    const platesRow = document.getElementById('re-plates');
    deliverBtn.addEventListener('click', toggleDelivery);
    // Optional multi-plate launcher (`plates=interior1:9151,exterior1:9153`):
    // each plate lives on its own server process (the rig is process-global).
    // One server per visited plate keeps a full scene resident, so the launcher
    // starts only what the operator asked for.
    const PLATE_LABELS = {
      interior1: '内景 1', interior2: '内景 2',
      exterior1: '外景 1', exterior2: '外景 2'
    };
    // Plate id -> showcase scene id (the server rejects anything else with a
    // 409 in delivery mode, and only auto-switches on that 409 — an unknown
    // model id would fail with 400 instead).
    const PLATE_MODELS = {
      interior1: 'bistro-interior-delivery',
      interior2: 'bistro-interior2-delivery',
      exterior1: 'bistro-delivery',
      exterior2: 'bistro-delivery2'
    };
    const platesParam = params.get('plates') || '';
    function plateEntries() {
      return platesParam.split(',')
        .map(s => s.trim()).filter(Boolean)
        .map(tok => {
          const [id, port] = tok.split(':');
          return { id, port: parseInt(port, 10) || 0 };
        })
        .filter(p => p.id && p.port > 0);
    }
    function syncPlateRow() {
      if (!deliveryMode) return;
      const list = plateEntries();
      if (list.length <= 1) return;
      platesRow.hidden = false;
      platesRow.textContent = '';
      list.forEach(p => {
        const b = document.createElement('button');
        b.textContent = PLATE_LABELS[p.id] || p.id;
        b.classList.toggle('on', PLATE_MODELS[p.id] === model);
        b.addEventListener('click', () => {
          if (PLATE_MODELS[p.id] === model) return;
          const u = new URL(base);
          u.port = String(p.port);
          const page = new URL(location.href);
          page.searchParams.set('remote', u.origin);
          page.searchParams.set('model', PLATE_MODELS[p.id] || 'bistro');
          page.searchParams.set('plates', platesParam);
          location.href = page.toString();
        });
        platesRow.appendChild(b);
      });
    }
    const qRow = panel.querySelector('.re-q');
    QUALITIES.forEach((q, j) => {
      const b = document.createElement('button');
      b.textContent = q.name;
      b.classList.toggle('on', j === qualityIdx);
      b.addEventListener('click', () => setQuality(j));
      qRow.appendChild(b);
    });
    const expSlider = document.getElementById('re-in-exp');
    const expLabel = document.getElementById('re-v-exp');
    const expAuto = document.getElementById('re-in-expauto');
    expLabel.textContent = (exposure > 0 ? exposure : 2.5).toFixed(1);
    let expTimer = null;
    expSlider.addEventListener('input', () => {
      autoOn = false;                       // 拖滑条 = 切手动
      manualExp = parseFloat(expSlider.value);
      expLabel.textContent = manualExp.toFixed(1);
      expAuto.checked = false;
      // 防抖：拖动过程 input 高频触发，停手 250ms 后才提交一次精修
      if (expTimer) clearTimeout(expTimer);
      expTimer = setTimeout(() => { syncUrl(); if (serverReady) submitRender(IDLE); }, 250);
    });
    expAuto.addEventListener('change', () => {
      autoOn = expAuto.checked;
      if (!autoOn) {
        manualExp = parseFloat(expSlider.value);
        if (serverReady) submitRender(IDLE);
      } else if (serverReady) {
        submitRender(IDLE);                 // 回到自动档（室内提亮恢复）
      }
      syncUrl();
    });

    // ---- B1 相机：FOV / 景深 ----
    // FOV 拖动中走拖动档（即时预览），释放后精修——与视角拖动同一条路径。
    const fovSlider = document.getElementById('re-in-fov');
    const fovVal = document.getElementById('re-v-fov');
    fovVal.textContent = fovSlider.value + '°';
    fovSlider.addEventListener('input', () => {
      fovTouched = true;
      userFov = parseFloat(fovSlider.value);
      camera.fov = userFov;
      camera.updateProjectionMatrix();
      fovVal.textContent = fovSlider.value + '°';
      if (serverReady) scheduleDrag();
    });
    fovSlider.addEventListener('change', () => { syncUrl(); if (serverReady) scheduleIdle(); });
    const dofBox = document.getElementById('re-in-dof');
    const cocSlider = document.getElementById('re-in-coc');
    const cocVal = document.getElementById('re-v-coc');
    const syncDofUi = () => {
      dofBox.checked = dofCoc > 0;
      cocSlider.disabled = dofCoc <= 0;
      cocVal.textContent = (dofCoc > 0 ? parseFloat(cocSlider.value) : 0).toFixed(1);
    };
    syncDofUi();
    dofBox.addEventListener('change', () => {
      dofCoc = dofBox.checked ? parseFloat(cocSlider.value) : 0;
      syncDofUi(); syncUrl();
      if (serverReady) { scheduleDrag(); scheduleIdle(); }
    });
    cocSlider.addEventListener('input', () => {
      if (dofBox.checked) { dofCoc = parseFloat(cocSlider.value); cocVal.textContent = dofCoc.toFixed(1); }
      if (serverReady) scheduleDrag();
    });
    cocSlider.addEventListener('change', () => { syncUrl(); if (serverReady) scheduleIdle(); });

    // ---- B2 画面（display-only：不重置累积，链完成后服务端 0-sample 再编码）----
    let dispTimer = null;
    function submitDisplay() {
      if (dispTimer) clearTimeout(dispTimer);
      dispTimer = setTimeout(() => {
        dispTimer = null;
        if (serverReady) submitRender(IDLE, { noCamera: true });
      }, 250);
    }
    const bloomBox = document.getElementById('re-in-bloom');
    const satSlider = document.getElementById('re-in-sat');
    const tintSlider = document.getElementById('re-in-tint');
    const satVal = document.getElementById('re-v-sat');
    const tintVal = document.getElementById('re-v-tint');
    satVal.textContent = (dispSat > 0 ? dispSat : 1).toFixed(2);
    tintVal.textContent = (dispTint > 0 ? dispTint : 1).toFixed(2);
    bloomBox.checked = dispBloom === 1;
    bloomBox.addEventListener('change', () => {
      dispBloom = bloomBox.checked ? 1 : 0;
      syncUrl(); submitDisplay();
    });
    satSlider.addEventListener('input', () => {
      satTouched = true;
      dispSat = parseFloat(satSlider.value);
      satVal.textContent = dispSat.toFixed(2);
      submitDisplay();
    });
    tintSlider.addEventListener('input', () => {
      tintTouched = true;
      dispTint = parseFloat(tintSlider.value);
      tintVal.textContent = dispTint.toFixed(2);
      submitDisplay();
    });

    // ---- B3 太阳（radiance 变化：释放才提交，服务端重置累积重染）----
    const sunAzSl = document.getElementById('re-in-sunaz');
    const sunElSl = document.getElementById('re-in-sunel');
    const sunIntSl = document.getElementById('re-in-sunint');
    const sunAzV = document.getElementById('re-v-sunaz');
    const sunElV = document.getElementById('re-v-sunel');
    const sunIntV = document.getElementById('re-v-sunint');
    const readSun = (touched) => {
      sun = { az: parseFloat(sunAzSl.value), el: parseFloat(sunElSl.value),
              int: parseFloat(sunIntSl.value) };
      if (touched) sunTouched = true;
      sunAzV.textContent = sun.az.toFixed(0) + '°';
      sunElV.textContent = sun.el.toFixed(0) + '°';
      sunIntV.textContent = sun.int.toFixed(0);
    };
    readSun(false);   // 只刷新标签；preset 同步前不发送
    [sunAzSl, sunElSl, sunIntSl].forEach(sl => {
      sl.addEventListener('input', () => readSun(true));
      sl.addEventListener('change', () => {   // 释放即重染
        syncUrl();
        if (serverReady) submitRender(IDLE, { noCamera: true });
      });
    });

    // ---- B4 暂停/继续精修 ----
    const pauseBtn = mkBtn('pause', SVG.pause, '暂停/继续精修 (P)', () => {
      refinePaused = !refinePaused;
      pauseBtn.innerHTML = refinePaused ? SVG.play : SVG.pause;
      pauseBtn.title = refinePaused ? '继续精修 (P)' : '暂停精修 (P)';
      if (refinePaused) {
        // 取消在跑链；显示中的帧保留
        if (submittedRenderId)
          fetch(endpoint(authPath(`/api/renders/${submittedRenderId}/cancel`)),
                { method: 'POST' }).catch(() => {});
        show(model + ' 精修已暂停');
      } else {
        show(model + ' 继续精修');
        scheduleIdle();
      }
    });

    // ---- P1-6 实时统计面板（与设置面板互斥，同位右侧）----
    const statsPanel = document.createElement('div');
    statsPanel.className = 're-panel';
    statsPanel.hidden = true;
    statsPanel.innerHTML = '<h4>实时统计</h4>'
      + '<div class="re-row"><span>场景</span><b id="re-stat-model" style="margin-left:auto;font-weight:600"></b></div>'
      + '<div class="re-row"><span>预览分辨率</span><b id="re-stat-res" style="margin-left:auto;font-weight:600"></b></div>'
      + '<div class="re-row"><span>采样</span><b id="re-stat-spp" style="margin-left:auto;font-weight:600"></b></div>'
      + '<div class="re-row"><span>chunk 间隔</span><b id="re-stat-cad" style="margin-left:auto;font-weight:600"></b></div>'
      + '<div class="re-row"><span>warp 跟手</span><b id="re-stat-warp" style="margin-left:auto;font-weight:600"></b></div>'
      + '<div class="re-row"><span>提交节奏</span><b id="re-stat-submit" style="margin-left:auto;font-weight:600"></b></div>'
      + '<div class="re-row"><span>曝光</span><b id="re-stat-exp" style="margin-left:auto;font-weight:600"></b></div>'
      + '<div class="re-row"><span>预计剩余</span><b id="re-stat-eta" style="margin-left:auto;font-weight:600"></b></div>';
    document.body.appendChild(statsPanel);
    const stat = (id, v) => { const el = document.getElementById(id); if (el && v != null) el.textContent = v; };
    function median(arr) {
      if (!arr.length) return null;
      const s = [...arr].sort((a, b) => a - b);
      return s[s.length >> 1];
    }
    // P2-12：剩余 chunk 数 × 间隔中位数（几何计划下用最近一次样本增量估 chunk）
    function etaSeconds() {
      if (lastBudget <= 0 || lastSample >= lastBudget) return 0;
      if (cadence.length < 2 || sampleHist.length < 2) return null;
      const n = sampleHist.length;
      const chunk = Math.max(1, sampleHist[n - 1] - sampleHist[n - 2]);
      const remainingChunks = Math.max(1, (lastBudget - lastSample) / chunk);
      return remainingChunks * median(cadence) / 1000;
    }
    function updateStats() {
      if (statsPanel.hidden) return;
      stat('re-stat-model', model);
      stat('re-stat-res', `${IDLE.width}×${IDLE.height}`);
      stat('re-stat-spp', lastBudget > 0 ? `${lastSample}/${lastBudget} spp` : '—');
      const m = median(cadence);
      stat('re-stat-cad', m != null ? `${Math.round(m)} ms` : '—');
      // 交互诊断计数（= window.__remoteDebug，F12 控制台可看全量）。
      const rd = window.__remoteDebug || {};
      stat('re-stat-warp',
        `显 ${rd.warpShown || 0} · 冻结 ${rd.warpFallback || 0} · 拒源 ${rd.warpRejected || 0}`);
      stat('re-stat-submit',
        `拖 ${rd.dragFired || 0} · 提 ${rd.submits || 0} · 让路 ${rd.skippedInFlight || 0}`);
      const e = tierExposure(camera.position);
      stat('re-stat-exp', e > 0 ? e.toFixed(1) : (autoOn ? '自动' : '—'));
      const eta = etaSeconds();
      stat('re-stat-eta', eta == null ? '—' : (eta <= 0 ? '完成' : `~${Math.max(1, Math.round(eta))} s`));
    }
    mkBtn('stats', '<svg viewBox="0 0 24 24"><line x1="5" y1="20" x2="5" y2="12"/><line x1="12" y1="20" x2="12" y2="6"/><line x1="19" y1="20" x2="19" y2="10"/></svg>',
          '实时统计', () => {
            statsPanel.hidden = !statsPanel.hidden;
            panel.hidden = true;
            if (!statsPanel.hidden) updateStats();
          });

    // ---- P2-13 首帧/当前帧 A/B 对比 ----
    const abImg = document.createElement('img');
    abImg.className = 're-ab'; abImg.alt = ''; abImg.hidden = true;
    document.body.appendChild(abImg);
    const abDiv = document.createElement('div');
    abDiv.className = 're-ab-div'; abDiv.hidden = true;
    document.body.appendChild(abDiv);
    const abTagA = document.createElement('div');
    abTagA.className = 're-ab-tag'; abTagA.style.left = '12px'; abTagA.hidden = true;
    const abTagB = document.createElement('div');
    abTagB.className = 're-ab-tag'; abTagB.style.right = '64px'; abTagB.hidden = true;
    document.body.appendChild(abTagA); document.body.appendChild(abTagB);
    function abApply() {
      overlay.style.clipPath = `inset(0 0 0 ${abPct}%)`;
      abDiv.style.left = `calc(${abPct}% - 1px)`;
    }
    function abShow() {
      if (!chainFirstUrl) return;
      abOn = true;
      setWarpVisible(false);   // A/B 分割线基于远端帧，不能用重投影网格
      abImg.src = chainFirstUrl;
      abImg.hidden = false; abDiv.hidden = false;
      abTagA.hidden = false; abTagB.hidden = false;
      abTagA.textContent = '首帧 ' + chainFirstSample + ' spp';
      abTagB.textContent = '当前 ' + lastSample + ' spp';
      abPct = 50; abApply();
    }
    function abHide() {
      abOn = false;
      overlay.style.clipPath = '';
      abImg.hidden = true; abDiv.hidden = true;
      abTagA.hidden = true; abTagB.hidden = true;
    }
    abDiv.addEventListener('pointerdown', (ev) => {
      ev.preventDefault();
      const move = (e) => {
        abPct = Math.min(98, Math.max(2, e.clientX / innerWidth * 100));
        abApply();
      };
      const up = () => {
        removeEventListener('pointermove', move);
        removeEventListener('pointerup', up);
      };
      addEventListener('pointermove', move);
      addEventListener('pointerup', up);
    });
    mkBtn('compare', '<svg viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="14" rx="1"/><line x1="12" y1="5" x2="12" y2="19"/></svg>',
          '首帧/当前对比', () => { abOn ? abHide() : abShow(); });

    // ---- P1-7 场景切换器（设置面板内一行）----
    const SCENES = [
      { name: '内外景', id: 'bistro' },
      { name: '内景', id: 'bistro-interior' },
      { name: '测试球', id: 'sphere-test' }
    ];
    const sceneRow = panel.querySelector('.re-row');
    const sceneWrap = document.createElement('div');
    sceneWrap.innerHTML = '<h4 style="margin-top:12px">场景</h4><div class="re-q" id="re-scene"></div>';
    panel.insertBefore(sceneWrap, sceneRow);
    function syncSceneButtons() {
      document.querySelectorAll('#re-scene button')
        .forEach(b => b.classList.toggle('on', b.dataset.model === model));
    }
    SCENES.forEach(s => {
      const b = document.createElement('button');
      b.textContent = s.name; b.dataset.model = s.id;
      b.classList.toggle('on', s.id === model);
      b.addEventListener('click', () => switchScene(s.id));
      sceneWrap.lastElementChild.appendChild(b);
    });
    function switchScene(m) {
      if (deliveryMode) return;   // 交付模式只服务独立外景
      if (m === model) return;
      model = m;
      serverReady = false;
      autoExposure = null;
      warpReady = false;
      warpSource = null;
      setWarpVisible(false);
      previewFetchKey = null;
      ++previewEpoch;
      shownFrameGeneration = 0;
      if (previewAbort) { previewAbort.abort(); previewAbort = null; }
      clearWarpCanvas();
      setBar(null);
      overlay.hidden = true;               // 旧场景帧不再代表新场景
      show('切换 ' + model);
      // 关旧链 + 关旧 WS（先摘 onclose 防止触发重连逻辑）
      if (sessionId) fetch(endpoint(authPath(`/api/sessions/${sessionId}/cancel`)),
                           { method: 'POST' }).catch(() => {});
      socketWanted = false;
      if (sock) { sock.onclose = null; try { sock.close(); } catch (_) {} sock = null; }
      syncUrl();
      syncSceneButtons();
      updateStats();
      createSession();
    }

    // ---- P1-10 URL 状态同步（分享当前画面设置）----
    function syncUrl() {
      params.set('model', model);
      params.set('idleRes', `${IDLE.width}x${IDLE.height}`);
      if (!autoOn && manualExp > 0) params.set('exposure', manualExp);
      else params.delete('exposure');
      // B1/B2/B3：相机、画面与太阳设置（画面为 display-only，太阳重染）
      if (fovTouched) params.set('fov', Math.round(camera.fov));
      else params.delete('fov');
      if (dofCoc > 0) params.set('coc', dofCoc.toFixed(1)); else params.delete('coc');
      if (satTouched) params.set('sat', dispSat); else params.delete('sat');
      if (tintTouched) params.set('tint', dispTint); else params.delete('tint');
      if (dispBloom >= 0) params.set('bloom', dispBloom ? '1' : '0'); else params.delete('bloom');
      if (sunTouched && sun)
        params.set('sun', `${Math.round(sun.az)},${Math.round(sun.el)},${Math.round(sun.int)}`);
      else params.delete('sun');
      history.replaceState(null, '', `${location.pathname}?${params}`);
    }

    // ---- P1-9 连接失败错误卡片 ----
    const errCard = document.createElement('div');
    errCard.className = 're-err';
    errCard.hidden = true;
    errCard.innerHTML = '<div class="card"><b>无法连接渲染服务端</b>'
      + '<span style="display:block;color:#94a3b8;font-size:12px;margin-top:6px">'
      + '正在自动重试。也可以在仓库根目录手动启动：</span>'
      + '<code>./demo.sh</code>'
      + '<button id="re-err-retry">立即重试</button></div>';
    document.body.appendChild(errCard);
    errCard.querySelector('#re-err-retry').addEventListener('click', () => {
      if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
      createSession();
    });

    // 键盘：F 全屏 · R 回位 · 1-4 质量档 · H 隐藏 UI（不干扰输入框）
    window.addEventListener('keydown', (ev) => {
      if (ev.target && /INPUT|TEXTAREA/.test(ev.target.tagName)) return;
      const k = ev.key.toLowerCase();
      if (k === 'f') toggleFullscreen();
      else if (k === 'r') goHome();
      else if (k === 'h') document.body.classList.toggle('re-hideui');
      else if (k === 'p') document.getElementById('re-btn-pause').click();
      else if (k >= '1' && k <= '4') setQuality(parseInt(k, 10) - 1);
    });
    // 触控适配：粗指针下芯片放大、提示换触控文案（第一人称移动/升降需键盘）
    if (window.matchMedia && matchMedia('(pointer: coarse)').matches)
      hint.textContent = '单指 视角 · 停手自动精修（移动/升降需键盘）';

    function endpoint(path) { return base + path; }
    function authPath(path) {
      if (!token) return path;
      return path + (path.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(token);
    }
    function websocketUrl() {
      const url = new URL(base);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      url.pathname = '/api/sessions/' + sessionId + '/events';
      if (token) url.search = 'token=' + encodeURIComponent(token);
      return url.toString();
    }
    function postJson(path, payload) {
      return fetch(endpoint(authPath(path)), {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload || {})
      }).then((response) =>
        // 非 2xx 不能静默当成成功：session 过期（404）必须让调用方重建，
        // 否则客户端会一直向已删除的 session 提交渲染，画面永远不再更新。
        response.json().catch(() => ({})).then((data) => {
          data = data || {};
          if (!response.ok) {
            data.status = response.status;
            data.error = data.error || ('http_' + response.status);
          }
          return data;
        })
      );
    }

    function cameraPayload() {
      const direction = new THREE.Vector3();
      camera.getWorldDirection(direction);
      // 现场排障：记录最近一次提交的相机（target 仅为调试保留）
      dbg.lastCamera = {
        position: [camera.position.x, camera.position.y, camera.position.z],
        target: [camera.position.x + direction.x * 4,
                 camera.position.y + direction.y * 4,
                 camera.position.z + direction.z * 4],
        fov: camera.fov
      };
      return {
        position: [camera.position.x, camera.position.y, camera.position.z],
        direction: [direction.x, direction.y, direction.z],
        up: [camera.up.x, camera.up.y, camera.up.z],
        fov: camera.fov,
        // B1 景深：第一人称没有轨道目标，固定对焦 4m（coc=0 关闭）
        focus: dofCoc > 0 ? 4 : 0,
        coc: dofCoc
      };
    }

    // 相机先落库，成功后跟一帧对应档位的渲染（服务端 submitRender 读的是
    // session 当前相机）。
    // 现场排障计数器（控制台可直接读 window.__remoteDebug）
    const dbg = window.__remoteDebug = { dragFired: 0, idleFired: 0, submits: 0,
                                         skippedInFlight: 0, idleRetried: 0,
                                         depthFetches: 0, warpBuilt: 0,
                                         warpRejected: 0,
                                         warpShown: 0, warpActive: false,
                                         sceneStages: [] };
    let interacting = false;
    // Last camera change (damping long tail): the idle submit waits for the
    // pose to settle so the refined frame matches what the user sees.
    let lastCameraChange = 0;

    let lastSubmitOk = false;
    // opts.noCamera：display-only / 太阳变更的重提交不带相机（服务端相机
    // 未变化本来也不会 bump generation，显式省略更干净）。
    function submitRender(tier, opts) {
      opts = opts || {};
      if (deliveryRunning) return;   // 交付帧渲染中，普通预览一律让路
      if (refinePaused && opts.noCamera) return;   // 暂停时不再自动精修
      if (!serverReady) return;   // P1：断线/场景切换期间不提交（防杂散请求）
      if (postInFlight) { dbg.skippedInFlight++; dirty = true; return; }
      dbg.submits++;
      postInFlight = true;
      // 批1：camera 并入 render 请求体（一次 RTT），服务端 applyCamera 语义
      // 与 POST /camera 相同（generation++、取消在跑链）。
      const payload = Object.assign({}, tier);
      if (!opts.noCamera) {
        payload.cameraGeneration = generation;
        payload.camera = cameraPayload();
      }
      const e = tierExposure(camera.position);
      if (e > 0) payload.exposure = e;
      // B2/B3：画面与太阳参数随每次提交幂等携带——服务端 display-only 不
      // 重置累积，太阳值不变也不重置；断线/切场景后自动恢复生效。
      if (satTouched) payload.saturationBoost = dispSat;
      if (tintTouched) payload.warmTint = dispTint;
      if (dispBloom >= 0) payload.bloom = dispBloom;
      if (sunTouched && sun) {
        payload.sunAz = sun.az; payload.sunEl = sun.el; payload.sunInt = sun.int;
      }
      dbg.lastExposure = e;
      dbg.lastPayload = payload;   // 排障：浏览器实际提交的渲染参数
      // 自动档下滑条跟随当前有效曝光（手动时用户在拖，不打扰）
      if (autoOn) {
        expSlider.value = e;
        expLabel.textContent = e.toFixed(1);
      }
      postJson('/api/sessions/' + sessionId + '/render', payload)
        .then((result) => {
          if (result && (result.status === 404 || result.error === 'session_not_found')) {
            // Session 被 TTL/服务端重启回收：立刻重建，不要继续向死
            // session 提交（旧代码忽略 HTTP 状态，表现为“假死”）。
            serverReady = false;
            lastSubmitOk = false;
            createSession();
            return;
          }
          lastSubmitOk = true;
          if (result.generation) generation = result.generation;
          if (result.renderId && result.renderId !== submittedRenderId) {
            submittedRenderId = result.renderId;
            chainFirstUrl = null;      // 新链：A/B 首帧基准重取
            if (abOn) abHide();
          }
        })
        .catch(() => { dirty = true; lastSubmitOk = false; })
        .finally(() => {
          postInFlight = false;
          // 批1：in-flight 期间被丢弃的拖动 tick 在请求完成后立即以最新相机
          // 补发（不再等下一个 change 事件）；失败的提交不链式重试（防 429 自旋）。
          if (dirty && serverReady && lastSubmitOk) {
            dirty = false;
            submitRender(interacting ? DRAG : IDLE);
          }
        });
    }

    // 拖动档：throttle 节流（设计 9：约 10-15Hz，服务端只保留最新 generation）。
    // change 事件在 damping 下有长尾，所以只认 start..end 区间内的 change。
    function scheduleDrag() {
      if (deliveryRunning) return;   // 交付渲染期间不接受任何预览提交
      dirty = true;
      if (dragTimer) return;
      dragTimer = setTimeout(() => {
        dragTimer = null;
        if (!dirty) return;
        dirty = false;
        dbg.dragFired++;
        submitRender(DRAG);
      }, dragMs);
    }

    // 精修档：用户停手（'end'）后 idleMs 触发；被 in-flight 跳过时短暂重试，
    // 保证精修链最终一定被提交。OrbitControls 的 damping 在 'end' 之后还会
    // 持续发 change（相机惯性滑动），所以提交前还要等姿态静默一小段，
    // 否则精修帧用的是滑动中途的机位，和最终视角对不上。
    const IDLE_RETRY_MAX = 5;
    let idleRetries = 0;
    function scheduleIdle() {
      if (deliveryRunning) return;   // 交付渲染期间不自动精修
      if (idleTimer) clearTimeout(idleTimer);
      const attempt = () => {
        idleTimer = null;
        if (refinePaused) { idleRetries = 0; return; }   // B4：暂停精修
        if (interacting) { idleRetries = 0; return; }
        if (performance.now() - lastCameraChange < 180) {
          idleTimer = setTimeout(attempt, 80);
          return;
        }
        if (postInFlight) {
          if (++idleRetries > IDLE_RETRY_MAX) { idleRetries = 0; return; }
          dbg.idleRetried++;
          scheduleIdle();
          return;
        }
        idleRetries = 0;
        dbg.idleFired++;
        dirty = false;
        submitRender(IDLE);
      };
      idleTimer = setTimeout(attempt, idleMs);
    }

    // ---- 交付帧（服务端 showcase plate + 静态交付同配置）----
    function deliveryResetUi(message) {
      deliveryRunning = false;
      deliveryRenderId = null;
      look.enabled = true;
      deliverBtn.textContent = deliverySpp > 0
        ? '交付帧 ' + deliverySpp + 'spp' : '交付帧';
      if (message) show(message);
    }
    function cancelDelivery() {
      if (!deliveryRunning) return;
      const rid = deliveryRenderId;
      deliveryResetUi('交付已取消');
      if (rid)
        fetch(endpoint(authPath(`/api/renders/${rid}/cancel`)),
              { method: 'POST' }).catch(() => {});
      scheduleIdle();
    }
    function toggleDelivery() {
      if (deliveryRunning) { cancelDelivery(); return; }
      if (!serverReady || !sessionId) { show('服务端未连接'); return; }
      if (!presetCam) { show('机位未同步'); return; }
      deliveryRunning = true;
      deliveryRenderId = null;
      look.enabled = false;
      if (dragTimer) { clearTimeout(dragTimer); dragTimer = null; }
      if (idleTimer) { clearTimeout(idleTimer); idleTimer = null; }
      if (previewAbort) { previewAbort.abort(); previewAbort = null; }
      setWarpVisible(false);
      // 回标定机位 + 复位显示/太阳覆盖：/home 在服务端做同样的事，
      // 但这里先把本地轨道和滑条同步，避免用户误以为用的是旧视角。
      applySessionCamera({ camera: presetCam });
      autoOn = true;
      satTouched = false; tintTouched = false; sunTouched = false;
      if (autoExposure && autoExposure.base > 0) {
        expSlider.value = autoExposure.base;
        expLabel.textContent = autoExposure.base.toFixed(1);
      }
      satSlider.value = 1; satVal.textContent = '1.00';
      tintSlider.value = 1; tintVal.textContent = '1.00';
      deliverBtn.textContent = '取消交付';
      show('交付渲染中 · ' + DELIVERY.width + '×' + DELIVERY.height +
           ' / ' + deliverySpp + 'spp（单帧，无中间帧）');
      setBar(null);
      postJson('/api/sessions/' + sessionId + '/home', {})
        .then((home) => {
          if (!home || home.status === 404) throw new Error('session');
          // /home restored the preset's EXACT camera + display values on the
          // server (floats, not JSON round-trips). Do not send an exposure /
          // camera here: the static plate's exposure is 0.85 for the interior
          // and 0.65 for the exterior, and only the server knows it.
          const payload = Object.assign({}, DELIVERY, { resetAccumulation: 1 });
          return postJson('/api/sessions/' + sessionId + '/render', payload);
        })
        .then((result) => {
          if (!result) return;
          if (result.status === 404) throw new Error('session');
          if (!result.renderId) {
            deliveryResetUi('交付提交失败: ' + (result.error || '?'));
            return;
          }
          deliveryRenderId = result.renderId;
          submittedRenderId = result.renderId;
          if (result.generation) generation = result.generation;
          chainFirstUrl = null;
          if (abOn) abHide();
        })
        .catch((err) => {
          const lost = err && err.message === 'session';
          deliveryResetUi(lost ? '会话已重建，请重试交付' : '交付提交失败');
          if (lost) createSession();
        });
    }

    // ---- 第一人称交互：键盘位置 / 左键视角 / 滚轮 FOV ----
    // 相机不再围绕轨道 target 旋转；begin/touch/end 三段沿用原来的
    // "拖动档即时预览 → 停手精修" 节奏。
    function beginInteract() {
      interacting = true;
      if (idleTimer) { clearTimeout(idleTimer); idleTimer = null; }
      if (serverReady && !overlay.hidden && !abOn) overlay.style.filter = 'blur(4px)';
      if (serverReady) scheduleDrag();
      if (warpReady && !abOn) setWarpVisible(true);
    }
    function touchCamera() {
      lastCameraChange = performance.now();
      if (serverReady && interacting) scheduleDrag();
    }
    function endInteract() {
      interacting = false;
      lastCameraChange = performance.now();
      if (!serverReady) return;
      scheduleDrag();
      scheduleIdle();
    }

    const WALK_HEIGHT = 1.7;      // 步行/人眼高度（世界坐标）

    function indoorContains(p) {
      if (!autoExposure) return false;
      const mn = autoExposure.min, mx = autoExposure.max;
      return p.x >= mn[0] && p.x <= mx[0] &&
             p.y >= mn[1] && p.y <= mx[1] &&
             p.z >= mn[2] && p.z <= mx[2];
    }

    // 前墙平面碰撞：只拦 x 方向穿越。入口矩形内放行；矩形外停在墙外
    // 0.35m（从室内往外同理），y/z 分量保留（表现为沿墙滑动）。
    function clampAtWall(from, delta) {
      if (!entryBox || Math.abs(delta.x) < 1e-9) return;
      const wallX = entryBox.min[0];
      if ((from.x - wallX) * (from.x + delta.x - wallX) >= 0) return;
      const k = (wallX - from.x) / delta.x;
      const cy = from.y + delta.y * k;
      const cz = from.z + delta.z * k;
      if (cy >= entryBox.min[1] && cy <= entryBox.max[1] &&
          cz >= entryBox.min[2] && cz <= entryBox.max[2]) return;  // 走开口
      if (autoExposure) {
        const mn = autoExposure.min, mx = autoExposure.max;
        if (cz < mn[2] - 1 || cz > mx[2] + 1 ||
            cy < mn[1] - 1 || cy > mx[1] + 1) return;   // 建筑立面范围外
      }
      delta.x = (from.x < wallX ? wallX - 0.35 : wallX + 0.35) - from.x;
    }

    // ---- 视角：按住左键拖动（无指针锁定，UI 可正常操作）----
    let looking = false, lookX = 0, lookY = 0;
    renderer.domElement.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || !look.enabled || deliveryRunning) return;
      looking = true;
      lookX = e.clientX; lookY = e.clientY;
      try { renderer.domElement.setPointerCapture(e.pointerId); } catch (_) {}
      beginInteract();
    });
    renderer.domElement.addEventListener('pointermove', (e) => {
      if (!looking) return;
      const dx = e.clientX - lookX, dy = e.clientY - lookY;
      lookX = e.clientX; lookY = e.clientY;
      if (!dx && !dy) return;
      look.yaw -= dx * LOOK_SENS;
      look.pitch = Math.max(-PITCH_LIMIT,
        Math.min(PITCH_LIMIT, look.pitch - dy * LOOK_SENS));
      applyLook();
      touchCamera();
    });
    const stopLook = () => {
      if (!looking) return;
      looking = false;
      endInteract();
    };
    renderer.domElement.addEventListener('pointerup', stopLook);
    renderer.domElement.addEventListener('pointercancel', stopLook);
    window.addEventListener('blur', () => {
      if (looking) stopLook();
      if (look.keys.size) { look.keys.clear(); endInteract(); }
    });

    // ---- 键盘：WASD 水平移动，Q/E 降/升，Shift 加速 ----
    const MOVE_KEYS = {
      KeyW: 'w', KeyA: 'a', KeyS: 's', KeyD: 'd',
      KeyQ: 'q', KeyE: 'e', ShiftLeft: 'shift', ShiftRight: 'shift'
    };
    window.addEventListener('keydown', (e) => {
      if (e.target && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      const k = MOVE_KEYS[e.code];
      if (!k || !look.enabled || deliveryRunning) return;
      e.preventDefault();
      if (!look.keys.size) beginInteract();
      look.keys.add(k);
    });
    window.addEventListener('keyup', (e) => {
      const k = MOVE_KEYS[e.code];
      if (!k) return;
      if (!look.keys.delete(k)) return;
      if (!look.keys.size) endInteract();
    });

    // ---- 滚轮：FOV 变焦（只改镜头，不移动相机）----
    let zoomEndTimer = null;
    function onWheelZoom(e) {
      if (e.target !== renderer.domElement) return;   // 面板/滑条不劫持
      if (!look.enabled || deliveryRunning) { e.preventDefault(); return; }
      e.preventDefault();
      e.stopPropagation();
      const dy = e.deltaMode === 1 ? e.deltaY * 33
               : e.deltaMode === 2 ? e.deltaY * 800 : e.deltaY;
      const fov = Math.max(FOV_MIN, Math.min(FOV_MAX, camera.fov + dy * 0.02));
      if (Math.abs(fov - camera.fov) < 1e-3) return;
      camera.fov = fov;
      camera.updateProjectionMatrix();
      fovTouched = true;
      userFov = fov;
      fovSlider.value = Math.round(fov);
      fovVal.textContent = Math.round(fov) + '°';
      if (!interacting) beginInteract();
      touchCamera();
      if (zoomEndTimer) clearTimeout(zoomEndTimer);
      zoomEndTimer = setTimeout(() => {
        zoomEndTimer = null;
        syncUrl();
        endInteract();
      }, 220);
    }
    window.addEventListener('wheel', onWheelZoom, { capture: true, passive: false });

    // ---- 每帧移动（键盘持续按住）：水平方向由 yaw 决定，Q/E 单独升降 ----
    function tickMovement(dt) {
      if (!look.enabled || deliveryRunning || !look.keys.size) return;
      const k = look.keys;
      let f = 0, s = 0, v = 0;
      if (k.has('w')) f += 1;
      if (k.has('s')) f -= 1;
      if (k.has('d')) s += 1;
      if (k.has('a')) s -= 1;
      if (k.has('e')) v += 1;
      if (k.has('q')) v -= 1;
      if (!f && !s && !v) return;
      const dist = look.speed * (k.has('shift') ? 2.5 : 1) *
                   Math.max(0, Math.min(dt, 0.05));
      const sy = Math.sin(look.yaw), cy = Math.cos(look.yaw);
      const delta = new THREE.Vector3(
        (-sy * f + cy * s) * dist,
        v * dist,
        (-cy * f - sy * s) * dist);
      clampAtWall(camera.position, delta);
      camera.position.add(delta);
      // 高度钳制：地面 0.35m；在室内 x/z 范围内且还没高过屋顶时，
      // 钳到天花板下方（在屋顶上方飞行不受影响）
      let maxY = 60;
      if (autoExposure) {
        const mn = autoExposure.min, mx = autoExposure.max;
        const p = camera.position;
        if (p.x > mn[0] && p.x < mx[0] && p.z > mn[2] && p.z < mx[2] &&
            p.y < mx[1] + 0.1)
          maxY = mx[1] - 0.3;
      }
      camera.position.y = Math.max(0.35, Math.min(maxY, camera.position.y));
      camera.updateMatrixWorld();
      touchCamera();
    }

    function onEvent(msg) {
      if (msg.type === 'session-ready') {
        serverReady = true;
        // 服务端 session 的相机是标定机位（preset）：同步位置/朝向再提交，
        // 避免页面默认机位覆盖它（例如 Bistro 内景被推到墙外导致一片漆黑）。
        // 第一人称模式没有轨道 target；&targetDist 参数已不再使用。
        fetch(endpoint(authPath('/api/sessions/' + sessionId)))
          .then((response) => response.json())
          .then((info) => {
            applySessionCamera(info);          // 同步标定机位 + 缓存（R 回位用）
            // B1：FOV 默认跟随 session preset；用户滚轮/滑条/URL 改过则保留
            if (userFov > 0) {
              camera.fov = userFov;
              camera.updateProjectionMatrix();
            }
            fovSlider.value = Math.round(camera.fov);
            fovVal.textContent = Math.round(camera.fov) + '°';
            // B2/B3：画面与太阳初值从 session 同步（仅当 URL 未覆盖）
            if (!satTouched && info.saturationBoost > 0) {
              satSlider.value = info.saturationBoost;
              satVal.textContent = info.saturationBoost.toFixed(2);
            }
            if (!tintTouched && info.warmTint > 0) {
              tintSlider.value = info.warmTint;
              tintVal.textContent = info.warmTint.toFixed(2);
            }
            if (!sunTouched && info.sun && info.sun.has) {
              sunAzSl.value = info.sun.az; sunElSl.value = info.sun.el;
              sunIntSl.value = info.sun.int;
              readSun(false);   // 显示 preset 阳光，但不构成 override
            }
            // 室内自动提亮档参数（server 从 preset 下发；indoorExposure 0 = 无）
            autoExposure = {
              base: info.exposure || 1.0,
              indoor: info.indoorExposure || 0,
              min: info.indoorMin || [0, 0, 0],
              max: info.indoorMax || [0, 0, 0],
              margin: info.indoorMargin || 1.5
            };
            dbg.autoExposure = autoExposure;   // E2E：核对跨界位置与曝光
            if (info.entryMin && info.entryMax) {
              entryBox = { min: info.entryMin, max: info.entryMax };
              dbg.entryBox = entryBox;
            }
            // 自动档下把滑条/读数同步到当前基准曝光
            if (autoOn) {
              expSlider.value = autoExposure.base;
              expLabel.textContent = autoExposure.base.toFixed(1);
            }
            // Delivery plate defaults (spp/canvas/depth/NEE/adaptive/aspect)
            // ride the session JSON; apply them before the first refine submit.
            if (deliveryMode) applyDeliveryDefaults(info.renderDefaults);
            setBar(0);
            show(model + ' ready');
            // 首帧由精修链负责；此前这里还会立即提交一帧拖动档，但 400ms
            // 后的精修提交会把拖动块取消在半路（实测只剩 2spp），首帧反而
            // 是萤火虫。只留精修链，源帧质量单调上升。
            scheduleIdle();
          })
          .catch(() => { setBar(0); show(model + ' ready'); scheduleIdle(); });
        return;
      }
      if (msg.type === 'scene-progress') {
        // P2-11：真实加载进度（阶段权重映射，单调不降——合并场景
        // parse/decode 各跑两轮）
        const w = LOAD_STAGES[msg.stage] || [0, 1];
        const inner = msg.total > 0 ? Math.min(1, msg.done / msg.total) : 1;
        loadFrac = Math.max(loadFrac, w[0] + (w[1] - w[0]) * inner);
        if (dbg.sceneStages.indexOf(msg.stage) < 0) dbg.sceneStages.push(msg.stage);
        setBar(loadFrac);
        show(model + ' 加载中 · ' + msg.stage +
             (msg.total > 0 ? ' ' + msg.done + '/' + msg.total :
              (msg.done > 0 ? ' ' + msg.done : '')));
        return;
      }
      // progress 只是元数据；图像统一由 preview-ready 驱动，避免同一帧
      // 被两个事件各下载一次，也避免 chunk 间隔统计被重复事件污染。
      if (msg.type === 'progress') return;
      if (msg.type === 'preview-ready') {
        // 旧帧丢弃：generation 单调（取消链的晚到帧不会回退），同一 render
        // 内 sequence 单调。注意不再要求 renderId == submittedRenderId：
        // 连续拖动时那条规则会丢掉所有在途帧，本地重投影永远追不上相机。
        if (msg.generation < shownFrameGeneration) return;
        if (msg.renderId === shownRenderId && msg.sequence <= shownSequence) return;
        if (!msg.previewUrl) return;
        const epoch = previewEpoch;
        const key = msg.renderId + ':' + msg.sequence;
        if (previewFetchKey === key) return;   // 同一帧只下载一次
        previewFetchKey = key;
        if (previewAbort) previewAbort.abort();
        const abort = previewAbort = new AbortController();
        // P1 统计：chunk 间隔（预览事件到达时刻）+ 采样计数
        const nowT = performance.now();
        if (lastPrevT) { cadence.push(nowT - lastPrevT); if (cadence.length > 8) cadence.shift(); }
        lastPrevT = nowT;
        lastSample = msg.sample; lastBudget = msg.sampleBudget;
        sampleHist.push(msg.sample); if (sampleHist.length > 8) sampleHist.shift();
        if (!chainFirstUrl) { chainFirstUrl = new URL(authPath(msg.previewUrl), base).toString(); chainFirstSample = msg.sample; }
        // 图像 + 深度并行取（旧的 in-flight 直接 abort）；解码完成后再上屏，
        // 晚到的旧帧按 sequence 丢弃。
        const url = new URL(authPath(msg.previewUrl), base).toString();
        const depthUrl = warpEnabled && msg.depthUrl
          ? new URL(authPath(msg.depthUrl), base).toString() : null;
        const seq = msg.sequence, rid = msg.renderId;
        const depthW = msg.depthWidth | 0, depthH = msg.depthHeight | 0;
        const cameraMsg = msg.camera || null;
        const imgP = fetch(url, {signal: abort.signal})
          .then((r) => { if (!r.ok) throw new Error(r.status); return r.blob(); });
        const depP = depthUrl
          ? fetch(depthUrl, {signal: abort.signal})
              .then((r) => (r.ok ? r.arrayBuffer() : null))
              .catch(() => null)
          : Promise.resolve(null);
        Promise.all([imgP, depP])
          .then(([blob, depBuf]) => {
            if (epoch !== previewEpoch || msg.generation < shownFrameGeneration) return;
            const objUrl = URL.createObjectURL(blob);
            const probe = new Image();
            probe.onload = () => {
              if (epoch !== previewEpoch ||
                  msg.generation < shownFrameGeneration ||
                  (rid === shownRenderId && seq <= shownSequence)) {
                URL.revokeObjectURL(objUrl);
                return;
              }
              if (overlayObjUrl) URL.revokeObjectURL(overlayObjUrl);
              overlayObjUrl = objUrl;
              overlay.src = objUrl;
              overlay.hidden = false;
              if (!warpActive) overlay.style.opacity = '1';
              shownRenderId = rid;
              shownSequence = seq;
              shownFrameGeneration = msg.generation;
              // 排障：确认上屏的到底是哪一帧/哪台相机（浏览器 vs 服务端对比）
              dbg.lastPreview = {
                renderId: rid, sequence: seq, sample: msg.sample,
                budget: msg.sampleBudget, camera: cameraMsg,
                width: msg.width, height: msg.height
              };
              dbg.lastShown = {
                renderId: rid, sequence: seq, sample: msg.sample,
                naturalWidth: probe.naturalWidth,
                naturalHeight: probe.naturalHeight,
                opacity: overlay.style.opacity, filter: overlay.style.filter,
                warpActive: warpActive
              };
              // 深度 + 源相机 → 本地重投影网格。失败（旧服务端/下载失败）
              // 时 warpReady=false，沿用原来的模糊帧回退。
              let built = false, keepSource = false;
              if (depBuf && cameraMsg && depthW >= 2 && depthH >= 2 &&
                  depBuf.byteLength >= depthW * depthH * 2) {
                dbg.depthFetches++;
                // 质量/姿态策略：低 spp 新帧不降级源图（精修链首帧 2spp
                // 在 Bistro 室内是纯萤火虫），除非相机已经明显走远或源帧
                // 超过 1.5s——否则重投影会一直停留在旧的高质量帧。
                let accept = true;
                if (warpSource) {
                  const d = sourceDelta(warpSource, cameraMsg);
                  const age = performance.now() - warpSource.time;
                  accept = msg.sample >= warpSource.sample || age > 1500 ||
                           d.angle > 0.25 || d.pos > 0.5 ||
                           Math.abs((cameraMsg.fov || 45) -
                                    (warpSource.fov || 45)) > 5;
                  // 姿态几乎没变、样本却更少：拒绝降级（运动中低质量源帧
                  // 重投影后会拉出长条/萤火虫拖影）。
                  if (accept && msg.sample < warpSource.sample &&
                      d.angle < 0.12 && d.pos < 0.35)
                    accept = false;
                }
                if (!accept) {
                  keepSource = true;
                  dbg.warpRejected = (dbg.warpRejected || 0) + 1;
                } else {
                  const depth = new Uint16Array(depBuf, 0, depthW * depthH);
                  const srcW = msg.width || probe.naturalWidth || depthW;
                  const srcH = msg.height || probe.naturalHeight || depthH;
                  warpTexture.image = probe;
                  warpTexture.needsUpdate = true;
                  built = buildWarpMesh(
                    depth, depthW, depthH, srcW, srcH,
                    { position: cameraMsg.position, direction: cameraMsg.direction,
                      up: cameraMsg.up, fov: cameraMsg.fov,
                      depthScale: msg.depthScale });
                  if (built) {
                    warpSource = {
                      sample: msg.sample, generation: msg.generation,
                      time: performance.now(), pos: cameraMsg.position.slice(),
                      dir: cameraMsg.direction.slice(), fov: cameraMsg.fov
                    };
                    dbg.warpBuilt++;
                  }
                }
              }
              if (built) {
                warpReady = true;
                if (interacting && !abOn && msg.sampleBudget <= 16) {
                  // 拖动档帧到达：切到本地重投影（覆盖旧帧，跟手）
                  setWarpVisible(true);
                } else if (!interacting && msg.sampleBudget > 16 &&
                           msg.sample >= 8) {
                  // 精修帧到达且已经有可用样本：切回远端清晰图。
                  // 2spp 首帧继续用本地重投影，避免闪回萤火虫画面。
                  setWarpVisible(false);
                }
              } else if (keepSource) {
                // 新帧被质量策略拒绝（例如精修链 2spp 首帧）：继续显示
                // 已有的高质量源网格，直到精修样本足够再切回远端图。
                if (!interacting && msg.sampleBudget > 16 &&
                    msg.sample < 8 && warpReady) {
                  setWarpVisible(true);
                }
              } else {
                // 深度缺失/网格无效：清掉源元数据，下一帧有深度时重新接受。
                warpReady = false;
                warpSource = null;
                if (warpActive) setWarpVisible(false);
              }
              applyBlur(msg.sample, msg.sampleBudget);
              setBar(msg.sampleBudget > 0 ? msg.sample / msg.sampleBudget : null);
              const eta = etaSeconds();
              show(model + ' spp ' + msg.sample + '/' + msg.sampleBudget +
                   (eta > 0 ? ' · ~' + Math.max(1, Math.round(eta)) + 's' : ''));
              updateStats();
              if (abOn) abTagB.textContent = '当前 ' + msg.sample + ' spp';
            };
            probe.onerror = () => URL.revokeObjectURL(objUrl);
            probe.src = objUrl;
          })
          .catch(() => {})
          .finally(() => {
            if (previewFetchKey === key) previewFetchKey = null;
          });
        return;
      }
      if (msg.type === 'render-completed') {
        setBar(1);
        if (deliveryRunning && msg.renderId === deliveryRenderId) {
          const rid = deliveryRenderId;
          deliveryResetUi('交付完成 · 正在保存 PNG');
          saveFrame(rid, true);
          return;
        }
        show(model + ' done spp ' + msg.sample);
        return;
      }
      if (msg.type === 'render-canceled' || msg.type === 'render-failed') {
        if (deliveryRunning && msg.renderId === deliveryRenderId) {
          deliveryResetUi(msg.type === 'render-failed' ? '交付失败' : '交付已中止');
          return;
        }
        show(msg.type === 'render-failed' ? (model + ' failed')
                                          : (model + ' canceled — moving?'));
        return;
      }
      if (msg.type === 'server-error') {
        show('error: ' + (msg.message || 'server error'));
      }
    }

    function connect() {
      if (!socketWanted || !sessionId) return;
      sock = new WebSocket(websocketUrl());
      sock.onopen = () => {
        connectAttempts = 0;
        show(serverReady ? 'connected' : 'loading ' + model);
      };
      sock.onmessage = (e) => {
        try { onEvent(JSON.parse(e.data)); } catch (_) { /* 非 JSON 帧忽略 */ }
      };
      sock.onclose = () => {
        if (!socketWanted) return;
        show('reconnecting');
        // 服务端重启等导致 session 丢失时，重建 session 再连。重建前先取消
        // 旧 session 的在跑渲染链，避免其空跑到 TTL 白耗 GPU（若服务端已
        // 重启则该请求 404，忽略即可）。
        if (++connectAttempts >= 3) {
          connectAttempts = 0;
          serverReady = false;
          if (sessionId) {
            fetch(endpoint(authPath('/api/sessions/' + sessionId + '/cancel')),
                  { method: 'POST' }).catch(() => {});
          }
          createSession();
          return;
        }
        setTimeout(connect, Math.min(300 * connectAttempts, 5000));
      };
      sock.onerror = () => { try { sock.close(); } catch (_) {} };
    }

    let retryTimer = null;
    function createSession() {
      shownRenderId = null;
      shownSequence = 0;
      submittedRenderId = null;
      serverReady = false;
      loadFrac = 0;
      sampleHist.length = 0;
      cadence.length = 0;
      chainFirstUrl = null;
      warpReady = false;
      warpSource = null;
      setWarpVisible(false);
      previewFetchKey = null;
      ++previewEpoch;
      shownFrameGeneration = 0;
      if (previewAbort) { previewAbort.abort(); previewAbort = null; }
      clearWarpCanvas();
      abHide();
      setBar(null);
      errCard.hidden = true;
      postJson('/api/sessions', { model: model })
        .then((result) => {
          // 交付模式：服务端只安装 daylight rig，普通场景会被 409 拒绝，
          // 自动切到服务端指定的 showcase 场景再建一次 session。
          if (result.error === 'delivery_mode' && result.showcaseModel &&
              result.showcaseModel !== model) {
            model = result.showcaseModel;
            deliveryMode = true;
            params.set('model', model);
            syncUrl();
            syncSceneButtons();
            createSession();
            return;
          }
          if (result.error === 'delivery_mode_required') {
            errCard.hidden = false;
            show('服务端未启用交付模式');
            return;
          }
          if (!result.sessionId) { errCard.hidden = false; show('rejected: ' + (result.error || '?')); return; }
          if (result.showcaseModel) deliveryMode = true;
          sessionId = result.sessionId;
          dbg.sessionId = sessionId;   // 排障：确认重建后的 session
          generation = 0;
          socketWanted = true;
          errCard.hidden = true;
          if (deliveryMode) {
            sceneWrap.style.display = 'none';   // 交付模式只服务一个场景
            deliverWrap.hidden = false;
            syncPlateRow();
          }
          show('loading ' + model);
          connect();
        })
        .catch(() => {
          // P1-9：连接失败 → 居中错误卡片（保持 2s 自动重试，卡片可手动触发）
          show('unavailable, retrying');
          errCard.hidden = false;
          if (retryTimer) clearTimeout(retryTimer);
          retryTimer = setTimeout(createSession, 2000);
        });
    }

    // 关页/刷新：立刻释放 session（GPU 显存与在跑渲染链），不要等 900s TTL。
    // sendBeacon 无法带 Authorization 头，token 走 query（服务端两种都认）。
    function releaseSession() {
      socketWanted = false;
      if (sock) {
        sock.onclose = null;
        try { sock.close(); } catch (_) {}
        sock = null;
      }
      if (!sessionId) return;
      dbg.sessionId = null;
      const url = endpoint(authPath('/api/sessions/' + sessionId + '/close'));
      if (navigator.sendBeacon) navigator.sendBeacon(url);
      else fetch(url, { method: 'POST', keepalive: true }).catch(() => {});
    }
    window.addEventListener('pagehide', releaseSession);
    // bfcache 恢复：session 已被关掉，重新建（socketWanted 在 release 里置 false）。
    window.addEventListener('pageshow', (e) => {
      if (e.persisted) createSession();
    });

    createSession();
    // 统计面板开着时按 2Hz 刷诊断（warp 冻结/让路计数每帧都在变，
    // 只靠预览帧到达刷新会滞后）。
    let statsTick = 0;
    return {
      tick: (dt) => {
        tickMovement(dt || 0.016);
        tickWarp();
        updateAutoSink(dt || 0.016);
        if (!statsPanel.hidden && performance.now() - statsTick > 500) {
          statsTick = performance.now();
          updateStats();
        }
      },
      refresh: () => { if (serverReady) { scheduleDrag(); scheduleIdle(); } }
    };
  }

  window.addEventListener('DOMContentLoaded', App.boot);

})(window.App);
