(() => {
  // --- 1. Magnetic GPU-Composited Guided Cursor + Soft Trailing Crimson Aura ---
  const dot = document.getElementById("cDot");
  const ring = document.getElementById("cRing");
  const aura = document.getElementById("cAura");
  const hint = document.getElementById("cHint");
  const fine = window.matchMedia && window.matchMedia("(pointer: fine)").matches;

  let mx = window.innerWidth * 0.5;
  let my = window.innerHeight * 0.5;
  let rx = mx, ry = my;
  let ax = mx, ay = my;
  let seen = false;

  function updateHintAt(target) {
    if (!hint) return;
    const hinted = target && target.closest && target.closest("[data-hint]");
    if (hinted && hinted.dataset.hint) {
      hint.textContent = hinted.dataset.hint;
      hint.classList.add("is-visible");
    } else {
      hint.classList.remove("is-visible");
    }
  }

  if (fine && dot && ring && aura) {
    document.documentElement.classList.add("has-custom-cursor");

    window.addEventListener(
      "pointermove",
      (e) => {
        mx = e.clientX;
        my = e.clientY;
        if (!seen) {
          rx = ax = mx;
          ry = ay = my;
          seen = true;
        }
        dot.style.transform = `translate3d(${mx}px, ${my}px, 0)`;
        if (hint) hint.style.transform = `translate3d(${mx}px, ${my}px, 0)`;

        const hit = e.target && e.target.closest && e.target.closest("a, button, input[type='range'], canvas, .film-card");
        ring.classList.toggle("is-hover", Boolean(hit));
        dot.classList.toggle("is-hover", Boolean(hit));
        updateHintAt(e.target);
      },
      { passive: true }
    );

    window.addEventListener("pointerdown", () => {
      ring.classList.add("is-down");
      const p = document.createElement("div");
      p.className = "c-pulse";
      p.style.left = `${mx}px`;
      p.style.top = `${my}px`;
      document.body.appendChild(p);
      setTimeout(() => p.remove(), 500);
    });
    window.addEventListener("pointerup", () => ring.classList.remove("is-down"));

    document.addEventListener("mouseleave", () => {
      dot.style.opacity = ring.style.opacity = aura.style.opacity = "0";
      if (hint) hint.classList.remove("is-visible");
    });
    document.addEventListener("mouseenter", () => {
      dot.style.opacity = ring.style.opacity = aura.style.opacity = "1";
    });

    function tickCursor() {
      rx += (mx - rx) * 0.36;
      ry += (my - ry) * 0.36;
      ax += (mx - ax) * 0.1;
      ay += (my - ay) * 0.1;
      ring.style.transform = `translate3d(${rx.toFixed(1)}px, ${ry.toFixed(1)}px, 0)`;
      aura.style.transform = `translate3d(${ax.toFixed(1)}px, ${ay.toFixed(1)}px, 0)`;
      requestAnimationFrame(tickCursor);
    }
    requestAnimationFrame(tickCursor);

    // Magnetic button lean
    document.querySelectorAll(".magnetic").forEach((el) => {
      el.addEventListener("pointermove", (e) => {
        const r = el.getBoundingClientRect();
        const dx = (e.clientX - (r.left + r.width * 0.5)) * 0.22;
        const dy = (e.clientY - (r.top + r.height * 0.5)) * 0.22;
        el.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
      });
      el.addEventListener("pointerleave", () => {
        el.style.transform = "";
      });
    });
  }

  // --- 2. Scroll Engine: Progress Line, Hero Parallax, Pinned 3D Assembly & Horizontal Filmstrip ---
  const scrollFill = document.getElementById("scrollLineFill");
  const heroInner = document.getElementById("heroInner");
  const heroShowcase = document.getElementById("heroShowcase");
  const cinema = document.getElementById("cinema");
  const cinemaBarFill = document.getElementById("cinemaBarFill");
  const phaseTitle = document.getElementById("phaseTitle");
  const phaseDesc = document.getElementById("phaseDesc");
  const stepItems = document.querySelectorAll(".step-item");
  const stripTrack = document.getElementById("shaders");
  const filmstrip = document.getElementById("filmstrip");
  const stripFill = document.getElementById("stripFill");

  const phases = [
    ["Auto-Datum Acquisition", "Detects part bounds, locks principal axes, and stages STL, STEP, IGES, or 3MF geometry directly onto GPU buffers."],
    ["Explode & Clearance Audit", "Scroll smoothly separates every stacked collar, flange, and retainer so internal bores and draft slopes are crystal clear."],
    ["Parametric fx Cascade", "Re-evaluates bolt-circle pitch, wall thickness, and sheet-metal bend allowances across the entire dependency timeline."],
    ["Manifold B-Rep Lock", "Closes the assembly back to zero clearance, runs OpenGL shader diagnostics, and arms STEP, STL, 3MF, and DXF export."],
  ];

  let cinemaProgress = 0;
  let lastPhase = -1;

  function syncScroll() {
    const sy = window.scrollY;
    const maxS = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    if (scrollFill) scrollFill.style.width = `${(Math.min(1, sy / maxS) * 100).toFixed(1)}%`;

    // Hero parallax depth
    if (heroInner && sy < 1100) {
      heroInner.style.transform = `translate3d(0, ${(sy * 0.16).toFixed(1)}px, 0)`;
    }
    if (heroShowcase && sy < 1200) {
      const sc = 1 + Math.min(0.05, sy * 0.00008);
      heroShowcase.style.transform = `translate3d(0, ${(sy * -0.08).toFixed(1)}px, 0) scale(${sc.toFixed(3)})`;
    }

    // Pinned 3D Assembly Cinema
    if (cinema) {
      const r = cinema.getBoundingClientRect();
      const span = Math.max(1, r.height - window.innerHeight);
      cinemaProgress = Math.min(1, Math.max(0, -r.top / span));
      if (cinemaBarFill) cinemaBarFill.style.width = `${(cinemaProgress * 100).toFixed(1)}%`;

      const idx = cinemaProgress < 0.25 ? 0 : cinemaProgress < 0.55 ? 1 : cinemaProgress < 0.82 ? 2 : 3;
      if (idx !== lastPhase) {
        lastPhase = idx;
        if (phaseTitle) phaseTitle.textContent = phases[idx][0];
        if (phaseDesc) phaseDesc.textContent = phases[idx][1];
        stepItems.forEach((el, i) => el.classList.toggle("active", i === idx));
      }
    }

    // Page 3: Horizontal Scroll-Scrubbed Filmstrip
    if (stripTrack && filmstrip && window.innerWidth > 980) {
      const sr = stripTrack.getBoundingClientRect();
      const sSpan = Math.max(1, sr.height - window.innerHeight);
      const sp = Math.min(1, Math.max(0, -sr.top / sSpan));
      const maxShift = Math.max(0, filmstrip.scrollWidth - window.innerWidth + 64);
      filmstrip.style.transform = `translate3d(${(-sp * maxShift).toFixed(1)}px, 0, 0)`;
      if (stripFill) stripFill.style.width = `${(sp * 100).toFixed(1)}%`;
    }

    // Refresh cursor hint smoothly during scrolling
    if (fine && seen) {
      updateHintAt(document.elementFromPoint(mx, my));
    }

    // Active nav highlight
    document.querySelectorAll("section[id]").forEach((sec) => {
      const rr = sec.getBoundingClientRect();
      if (rr.top <= window.innerHeight * 0.45 && rr.bottom >= 140) {
        document.querySelectorAll(".nav-links a").forEach((a) => {
          a.classList.toggle("active", a.getAttribute("href") === `#${sec.id}`);
        });
      }
    });
  }

  window.addEventListener("scroll", syncScroll, { passive: true });
  window.addEventListener("resize", syncScroll, { passive: true });
  syncScroll();

  // --- 3. 3D Flanged Actuator Assembly Canvas ---
  const asmCanvas = document.getElementById("assemblyCanvas");
  const asmHud = document.getElementById("asmHud");
  const asmModeTag = document.getElementById("asmModeTag");
  let asmMode = "solid";

  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      asmMode = btn.dataset.mode || "solid";
      if (asmModeTag) asmModeTag.textContent = btn.textContent.trim().toUpperCase();
    });
  });

  if (asmCanvas) {
    const ctx = asmCanvas.getContext("2d");
    function ringGeom(rOut, rIn, y0, y1, segs, rgb) {
      const v = [], f = [], e = [];
      for (let i = 0; i < segs; i++) {
        const a = (i / segs) * Math.PI * 2;
        const c = Math.cos(a), s = Math.sin(a);
        v.push([c * rOut, y0, s * rOut], [c * rOut, y1, s * rOut], [c * rIn, y1, s * rIn], [c * rIn, y0, s * rIn]);
      }
      for (let i = 0; i < segs; i++) {
        const n = (i + 1) % segs;
        const b = i * 4, nb = n * 4;
        f.push([b, nb, nb + 1, b + 1], [b + 1, nb + 1, nb + 2, b + 2]);
        e.push([b, nb], [b + 1, nb + 1], [b + 2, nb + 2], [b, b + 1], [b + 1, b + 2]);
      }
      return { v, f, e, rgb };
    }
    const layers = [
      { g: ringGeom(142, 38, -16, 12, 20, [175, 16, 36]), y: -50, exp: -96 },
      { g: ringGeom(108, 44, -14, 24, 18, [235, 24, 48]), y: -6, exp: -12 },
      { g: ringGeom(72, 34, -10, 26, 18, [255, 78, 44]), y: 34, exp: 58 },
      { g: ringGeom(52, 22, -8, 12, 16, [255, 175, 182]), y: 66, exp: 122 },
    ];
    function proj(pt, ry, rx, w, h) {
      const [x, y, z] = pt;
      const cy = Math.cos(ry), sy = Math.sin(ry);
      const cx = Math.cos(rx), sx = Math.sin(rx);
      const x1 = x * cy - z * sy, z1 = x * sy + z * cy;
      const y2 = y * cx - z1 * sx, z2 = y * sx + z1 * cx;
      const sc = 560 / (560 + z2 + 110);
      return [w * 0.5 + x1 * sc, h * 0.54 + y2 * sc, z2];
    }

    let t = 0;
    function render() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = asmCanvas.getBoundingClientRect();
      if (asmCanvas.width !== Math.floor(rect.width * dpr) || asmCanvas.height !== Math.floor(rect.height * dpr)) {
        asmCanvas.width = Math.max(320, Math.floor(rect.width * dpr));
        asmCanvas.height = Math.max(260, Math.floor(rect.height * dpr));
      }
      const w = asmCanvas.width, h = asmCanvas.height;
      ctx.clearRect(0, 0, w, h);

      t += 0.0055;
      const explode = Math.sin(cinemaProgress * Math.PI);
      const yaw = t + cinemaProgress * Math.PI * 2.6 + ((mx / window.innerWidth) - 0.5) * 0.45;
      const pitch = 0.54 + ((my / window.innerHeight) - 0.5) * 0.16;

      const pTop = proj([0, -190, 0], yaw, pitch, w, h);
      const pBot = proj([0, 215, 0], yaw, pitch, w, h);
      ctx.setLineDash([5 * dpr, 5 * dpr]);
      ctx.strokeStyle = "rgba(255, 255, 255, 0.22)";
      ctx.beginPath(); ctx.moveTo(pTop[0], pTop[1]); ctx.lineTo(pBot[0], pBot[1]); ctx.stroke();
      ctx.setLineDash([]);

      const scanY = ((t * 150) % (h * 0.8)) + h * 0.1;

      layers.forEach(({ g, y, exp }) => {
        const yOff = y + explode * exp;
        const pts = g.v.map(([vx, vy, vz]) => proj([vx, vy + yOff, vz], yaw, pitch, w, h));
        const faces = g.f
          .map((f, idx) => ({ f, idx, z: (pts[f[0]][2] + pts[f[1]][2] + pts[f[2]][2] + pts[f[3]][2]) * 0.25 }))
          .sort((a, b) => b.z - a.z);

        if (asmMode !== "wire") {
          faces.forEach(({ f, idx }) => {
            const p = f.map((i) => pts[i]);
            ctx.beginPath();
            ctx.moveTo(p[0][0], p[0][1]); ctx.lineTo(p[1][0], p[1][1]); ctx.lineTo(p[2][0], p[2][1]); ctx.lineTo(p[3][0], p[3][1]);
            ctx.closePath();
            if (asmMode === "zebra") {
              ctx.fillStyle = (idx + Math.floor(t * 10)) % 2 === 0 ? "rgba(255,30,56,0.9)" : "rgba(255,245,246,0.88)";
            } else if (asmMode === "section" && (p[0][1] + p[2][1]) * 0.5 < scanY) {
              ctx.fillStyle = "rgba(255,30,56,0.08)";
            } else {
              const s = idx % 2 === 0 ? 0.96 : 0.7;
              ctx.fillStyle = `rgba(${Math.round(g.rgb[0] * s)}, ${Math.round(g.rgb[1] * s)}, ${Math.round(g.rgb[2] * s)}, 0.88)`;
            }
            ctx.fill();
          });
        }
        ctx.strokeStyle = asmMode === "wire" ? "#ff3b52" : "rgba(255, 224, 228, 0.45)";
        ctx.lineWidth = (asmMode === "wire" ? 1.35 : 0.8) * dpr;
        g.e.forEach(([a, b]) => {
          ctx.beginPath(); ctx.moveTo(pts[a][0], pts[a][1]); ctx.lineTo(pts[b][0], pts[b][1]); ctx.stroke();
        });
      });

      if (asmMode === "section") {
        ctx.strokeStyle = "rgba(255,255,255,0.88)";
        ctx.lineWidth = 1.4 * dpr;
        ctx.beginPath(); ctx.moveTo(20 * dpr, scanY); ctx.lineTo(w - 20 * dpr, scanY); ctx.stroke();
      }
      if (asmHud) asmHud.textContent = `EXPLODE ${Math.round(explode * 100)}% · YAW ${(((yaw * 180) / Math.PI) % 360).toFixed(0)}°`;
      requestAnimationFrame(render);
    }
    requestAnimationFrame(render);
  }

  // --- 4. Upgraded Page 4: Dual Live Flat Pattern + Isometric Bent Bracket Canvas ---
  const slLen = document.getElementById("slLen");
  const slLeg = document.getElementById("slLeg");
  const slThk = document.getElementById("slThk");
  const slRad = document.getElementById("slRad");
  const slK = document.getElementById("slK");
  const unfoldCanvas = document.getElementById("unfoldCanvas");
  const bendCanvas = document.getElementById("bendCanvas");
  const formulaOut = document.getElementById("formulaOut");

  let density = 2.7;
  let matName = "Aluminum 6061";
  let bendAngle = 90;

  document.querySelectorAll(".mat-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".mat-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      density = parseFloat(b.dataset.density || "2.7");
      matName = b.textContent.trim();
      recalc();
    });
  });

  document.querySelectorAll(".ang-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".ang-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      bendAngle = parseFloat(b.dataset.angle || "90");
      recalc();
    });
  });

  function recalc() {
    if (!slLen) return;
    const L1 = +slLen.value, L2 = +slLeg.value, t = +slThk.value, r = +slRad.value, k = +slK.value;
    document.getElementById("valLen").textContent = `${L1} mm`;
    document.getElementById("valLeg").textContent = `${L2} mm`;
    document.getElementById("valThk").textContent = `${t.toFixed(1)} mm`;
    document.getElementById("valRad").textContent = `${r.toFixed(1)} mm`;
    document.getElementById("valK").textContent = k.toFixed(2);

    const radAng = (bendAngle * Math.PI) / 180;
    const ba = radAng * (r + k * t);
    const legA = Math.max(8, L1 - r - t);
    const legB = Math.max(8, L2 - r - t);
    const flat = legA + ba + legB;
    const mass = (flat * 45 * t * density) / 1000;

    document.getElementById("outBA").textContent = `${ba.toFixed(2)} mm`;
    document.getElementById("outFlat").textContent = `${flat.toFixed(2)} mm`;
    document.getElementById("outMass").textContent = `${mass.toFixed(1)} g`;
    document.getElementById("outMat").textContent = matName;
    if (formulaOut) {
      formulaOut.textContent = `BA = (${bendAngle}° × π/180) × (${r.toFixed(1)} + ${k.toFixed(2)} × ${t.toFixed(1)}) = ${ba.toFixed(2)} mm`;
    }

    // 1. Flat pattern 2D canvas
    if (unfoldCanvas) {
      const u = unfoldCanvas.getContext("2d");
      const uw = (unfoldCanvas.width = unfoldCanvas.clientWidth || 300);
      const uh = (unfoldCanvas.height = 210);
      u.clearRect(0, 0, uw, uh);
      const pad = 22, drawW = uw - pad * 2, hRect = 76, y0 = (uh - hRect) * 0.56;
      const wA = drawW * (legA / flat), wBA = Math.max(14, drawW * (ba / flat)), wB = Math.max(10, drawW - wA - wBA);

      u.fillStyle = "rgba(255,30,56,0.22)"; u.strokeStyle = "#ff2e48"; u.lineWidth = 1.6;
      u.fillRect(pad, y0, wA, hRect); u.strokeRect(pad, y0, wA, hRect);
      u.fillStyle = "rgba(255,112,67,0.42)";
      u.fillRect(pad + wA, y0, wBA, hRect);
      u.fillStyle = "rgba(255,30,56,0.22)";
      u.fillRect(pad + wA + wBA, y0, wB, hRect); u.strokeRect(pad + wA + wBA, y0, wB, hRect);

      u.fillStyle = "rgba(255,255,255,0.88)"; u.font = "11px Consolas, monospace";
      u.fillText(`FLAT PATTERN · ${flat.toFixed(1)} mm`, pad, 24);
      u.fillStyle = "#ff9068";
      u.fillText(`BEND ZONE ${ba.toFixed(1)} mm`, pad, uh - 16);
    }

    // 2. Live Bent Profile Cross-Section Preview
    if (bendCanvas) {
      const bc = bendCanvas.getContext("2d");
      const bw = (bendCanvas.width = bendCanvas.clientWidth || 300);
      const bh = (bendCanvas.height = 210);
      bc.clearRect(0, 0, bw, bh);

      const scale = Math.min(1.5, 118 / Math.max(L1, L2));
      const ox = bw * 0.28;
      const oy = bh * 0.72;
      const l1s = L1 * scale;
      const l2s = L2 * scale;
      const th = Math.max(4, t * scale * 2.2);

      // Base leg
      bc.lineCap = "round";
      bc.lineJoin = "round";
      bc.strokeStyle = "rgba(255, 30, 56, 0.35)";
      bc.lineWidth = th + 10;
      bc.beginPath();
      bc.moveTo(ox, oy);
      bc.lineTo(ox + l1s, oy);
      bc.lineTo(ox + l1s - Math.cos(Math.PI - radAng) * l2s, oy - Math.sin(Math.PI - radAng) * l2s);
      bc.stroke();

      bc.strokeStyle = "#ff2e48";
      bc.lineWidth = th;
      bc.beginPath();
      bc.moveTo(ox, oy);
      bc.lineTo(ox + l1s, oy);
      bc.lineTo(ox + l1s - Math.cos(Math.PI - radAng) * l2s, oy - Math.sin(Math.PI - radAng) * l2s);
      bc.stroke();

      // Neutral axis highlight
      bc.strokeStyle = "#ffffff";
      bc.lineWidth = 1.2;
      bc.setLineDash([4, 4]);
      bc.beginPath();
      bc.moveTo(ox, oy);
      bc.lineTo(ox + l1s, oy);
      bc.lineTo(ox + l1s - Math.cos(Math.PI - radAng) * l2s, oy - Math.sin(Math.PI - radAng) * l2s);
      bc.stroke();
      bc.setLineDash([]);

      bc.fillStyle = "rgba(255,255,255,0.88)";
      bc.font = "11px Consolas, monospace";
      bc.fillText(`FORMED PROFILE · ${bendAngle}°`, 18, 24);
      bc.fillStyle = "#ff9068";
      bc.fillText(`t=${t.toFixed(1)}mm · R=${r.toFixed(1)}mm`, 18, bh - 16);
    }
  }
  [slLen, slLeg, slThk, slRad, slK].forEach((s) => s && s.addEventListener("input", recalc));
  recalc();

  // --- 5. Scroll Reveals & Parity Bars ---
  if ("IntersectionObserver" in window) {
    const revObs = new IntersectionObserver(
      (entries) => entries.forEach((e) => e.isIntersecting && e.target.classList.add("is-in")),
      { threshold: 0.14 }
    );
    document.querySelectorAll(".reveal").forEach((el) => revObs.observe(el));

    const barList = document.getElementById("parityBars");
    if (barList) {
      const bObs = new IntersectionObserver(
        (entries) => {
          if (entries.some((e) => e.isIntersecting)) {
            document.querySelectorAll(".bar-fill").forEach((el) => (el.style.width = el.dataset.pct || "0%"));
            bObs.disconnect();
          }
        },
        { threshold: 0.25 }
      );
      bObs.observe(barList);
    }
  } else {
    document.querySelectorAll(".reveal").forEach((el) => el.classList.add("is-in"));
    document.querySelectorAll(".bar-fill").forEach((el) => (el.style.width = el.dataset.pct || "0%"));
  }
})();
