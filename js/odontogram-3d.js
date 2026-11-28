/**
 * Rombines Dental Clinic — Interactive 360° 3D Adult Odontogram Viewer
 * Built with Three.js for clinical charting and patient record authoring.
 * Supports 360-degree orbit rotation, zoom, jaw-open inspection, view presets,
 * hover tooltips with Universal Numbering (#1-#32), and click-to-select teeth.
 */
(function (global) {
  'use strict';

  const TOOTH_NAMES = {
    1: 'Upper Right 3rd Molar (Wisdom)',
    2: 'Upper Right 2nd Molar',
    3: 'Upper Right 1st Molar',
    4: 'Upper Right 2nd Premolar',
    5: 'Upper Right 1st Premolar',
    6: 'Upper Right Canine',
    7: 'Upper Right Lateral Incisor',
    8: 'Upper Right Central Incisor',
    9: 'Upper Left Central Incisor',
    10: 'Upper Left Lateral Incisor',
    11: 'Upper Left Canine',
    12: 'Upper Left 1st Premolar',
    13: 'Upper Left 2nd Premolar',
    14: 'Upper Left 1st Molar',
    15: 'Upper Left 2nd Molar',
    16: 'Upper Left 3rd Molar (Wisdom)',
    17: 'Lower Left 3rd Molar (Wisdom)',
    18: 'Lower Left 2nd Molar',
    19: 'Lower Left 1st Molar',
    20: 'Lower Left 2nd Premolar',
    21: 'Lower Left 1st Premolar',
    22: 'Lower Left Canine',
    23: 'Lower Left Lateral Incisor',
    24: 'Lower Left Central Incisor',
    25: 'Lower Right Central Incisor',
    26: 'Lower Right Lateral Incisor',
    27: 'Lower Right Canine',
    28: 'Lower Right 1st Premolar',
    29: 'Lower Right 2nd Premolar',
    30: 'Lower Right 1st Molar',
    31: 'Lower Right 2nd Molar',
    32: 'Lower Right 3rd Molar (Wisdom)',
  };

  const DEFAULT_TREATED = new Set([1, 2, 3, 9, 24, 29]);
  const DEFAULT_ATTENTION = new Set([11, 12, 13, 18, 19, 21, 22]);

  const COLORS = {
    healthy: 0xf7f3e8,
    treated: 0x7cb0ac,
    attention: 0xd88b81,
    selected: 0xf59e0b,
    hoverEmissive: 0x2a5250,
    selectedEmissive: 0x7c3e00,
    gum: 0xe6959c,
  };

  function getToothKind(num) {
    // Distance from midline (1 = central incisor ... 8 = 3rd molar)
    let pos;
    if (num <= 8) pos = 9 - num;
    else if (num <= 16) pos = num - 8;
    else if (num <= 24) pos = 25 - num;
    else pos = num - 24;

    if (pos <= 2) return 'incisor';
    if (pos === 3) return 'canine';
    if (pos <= 5) return 'premolar';
    return 'molar';
  }

  function createToothGeometry(THREE, kind, isUpper) {
    // Build a smooth sculpted crown by modifying a high-segment sphere
    const geo = new THREE.SphereGeometry(0.5, 20, 16);
    const pos = geo.attributes.position;

    let sx = 0.56, sy = 0.72, sz = 0.44;
    if (kind === 'incisor') {
      sx = 0.52; sy = 0.78; sz = 0.34;
    } else if (kind === 'canine') {
      sx = 0.50; sy = 0.86; sz = 0.44;
    } else if (kind === 'premolar') {
      sx = 0.56; sy = 0.74; sz = 0.56;
    } else if (kind === 'molar') {
      sx = 0.72; sy = 0.68; sz = 0.70;
    }

    const crownDir = isUpper ? -1 : 1; // occlusal tip direction

    for (let i = 0; i < pos.count; i++) {
      let x = pos.getX(i);
      let y = pos.getY(i);
      let z = pos.getZ(i);

      // Slightly flatten occlusal surface & taper cervical neck
      const towardOcclusal = y * crownDir; // >0 near biting edge
      if (kind === 'incisor') {
        if (towardOcclusal > 0.15) {
          z *= 0.62;
          x *= 1.08;
        }
      } else if (kind === 'canine') {
        if (towardOcclusal > 0.15) {
          const factor = 1 - towardOcclusal * 0.42;
          x *= factor;
          z *= factor;
        }
      } else if (kind === 'premolar' || kind === 'molar') {
        if (towardOcclusal > 0.25) {
          // Subtle central occlusal fossa + cusps
          const r2 = x * x + z * z;
          y -= crownDir * (0.09 * Math.exp(-r2 * 10));
        }
        // Slightly squarer molar profile
        const sq = 1 + 0.16 * Math.abs(x * z) * 4;
        x *= sq;
        z *= sq;
      }

      // Taper root neck slightly
      if (towardOcclusal < -0.1) {
        x *= 0.84;
        z *= 0.84;
      }

      pos.setXYZ(i, x * sx, y * sy, z * sz);
    }

    geo.computeVertexNormals();
    return geo;
  }

  function createArchCurve(THREE, isUpper) {
    const pts = [];
    const steps = 32;
    const widthX = isUpper ? 3.05 : 2.88;
    const depthZ = isUpper ? 3.55 : 3.35;
    const yBase = isUpper ? 0.46 : -0.46;

    for (let i = 0; i <= steps; i++) {
      // u goes from -1 (patient right back) to +1 (patient left back)
      const u = (i / steps) * 2 - 1;
      const angle = u * Math.PI * 0.54;
      const x = Math.sin(angle) * widthX;
      const z = Math.cos(angle) * depthZ - 1.1;
      pts.push(new THREE.Vector3(x, yBase, z));
    }
    return new THREE.CatmullRomCurve3(pts);
  }

  class Odontogram3DViewer {
    constructor(container, options) {
      this.container = typeof container === 'string' ? document.querySelector(container) : container;
      if (!this.container) return;

      this.options = Object.assign(
        {
          multiSelect: true,
          height: 290,
          onChange: null,
          treatedTeeth: DEFAULT_TREATED,
          attentionTeeth: DEFAULT_ATTENTION,
        },
        options || {}
      );

      this.selected = new Set();
      this.toothMeshes = new Map();
      this.hoveredMesh = null;
      this.autoSpin = false;
      this.jawOpen = false;
      this.jawAngle = 0;
      this.targetJawAngle = 0;

      // Spherical camera orbit state
      this.theta = 0; // azimuth (360 deg)
      this.phi = Math.PI * 0.44; // polar angle
      this.radius = 9.2;
      this.targetTheta = 0;
      this.targetPhi = Math.PI * 0.44;
      this.targetRadius = 9.2;

      this.isDragging = false;
      this.dragMoved = false;
      this.lastX = 0;
      this.lastY = 0;
      this.pinchDist = 0;
      this._rafId = null;
      this._disposed = false;

      this._buildUI();
      this._initThree();
    }

    _buildUI() {
      this.container.innerHTML = '';
      this.container.classList.add('od3d-wrapper');

      // Toolbar with 360° camera presets
      const toolbar = document.createElement('div');
      toolbar.className = 'od3d-toolbar';
      toolbar.innerHTML = `
        <div class="od3d-preset-group" role="group" aria-label="3D Camera Views">
          <button type="button" class="od3d-btn" data-preset="front" title="Front View">Front</button>
          <button type="button" class="od3d-btn" data-preset="upper" title="Upper Arch (Maxillary)">Upper</button>
          <button type="button" class="od3d-btn" data-preset="lower" title="Lower Arch (Mandibular)">Lower</button>
          <button type="button" class="od3d-btn" data-preset="left" title="Left Lateral View">Left</button>
          <button type="button" class="od3d-btn" data-preset="right" title="Right Lateral View">Right</button>
        </div>
        <div class="od3d-preset-group">
          <button type="button" class="od3d-btn" data-action="jaw" title="Open/Close Jaw for Occlusal Inspection">Open Jaw</button>
          <button type="button" class="od3d-btn" data-action="spin" title="Toggle 360° Auto-Rotation">360° Spin</button>
        </div>
      `;
      this.container.appendChild(toolbar);

      // WebGL Stage
      this.stage = document.createElement('div');
      this.stage.className = 'od3d-stage';
      this.stage.style.height = (this.options.height || 290) + 'px';
      this.container.appendChild(this.stage);

      // Hover Tooltip
      this.tooltip = document.createElement('div');
      this.tooltip.className = 'od3d-tooltip';
      this.tooltip.textContent = 'Drag to rotate 360° • Scroll to zoom • Click a tooth';
      this.stage.appendChild(this.tooltip);

      // Hint badge
      const hint = document.createElement('div');
      hint.className = 'od3d-hint';
      hint.textContent = '360° 3D View';
      this.stage.appendChild(hint);

      // Legend
      const legend = document.createElement('div');
      legend.className = 'odontogram-legend';
      legend.style.marginTop = '0.55rem';
      legend.innerHTML = `
        <span><i class="odontogram-dot" style="background: #7cb0ac;"></i> Treated</span>
        <span><i class="odontogram-dot" style="background: #d88b81;"></i> Attention</span>
        <span><i class="odontogram-dot" style="background: #f7f3e8; border: 1px solid var(--color-navy);"></i> Healthy</span>
        <span><i class="odontogram-dot" style="background: #f59e0b;"></i> Selected</span>
      `;
      this.container.appendChild(legend);

      // Wire toolbar buttons
      toolbar.addEventListener('click', (e) => {
        const btn = e.target.closest('button');
        if (!btn) return;
        const preset = btn.getAttribute('data-preset');
        const action = btn.getAttribute('data-action');

        if (preset) {
          this.setViewPreset(preset);
          toolbar.querySelectorAll('[data-preset]').forEach((b) => b.classList.remove('is-active'));
          btn.classList.add('is-active');
        } else if (action === 'jaw') {
          this.jawOpen = !this.jawOpen;
          this.targetJawAngle = this.jawOpen ? 0.42 : 0;
          btn.classList.toggle('is-active', this.jawOpen);
          btn.textContent = this.jawOpen ? 'Close Jaw' : 'Open Jaw';
        } else if (action === 'spin') {
          this.autoSpin = !this.autoSpin;
          btn.classList.toggle('is-active', this.autoSpin);
        }
      });
    }

    _initThree() {
      const THREE = global.THREE;
      if (!THREE) {
        this.stage.innerHTML =
          '<div style="display:grid;place-items:center;height:100%;color:var(--muted);font-size:0.84rem;padding:1rem;text-align:center;">3D engine loading... Please ensure internet access for Three.js or refresh the page.</div>';
        return;
      }

      try {
        this.scene = new THREE.Scene();

        const w = this.stage.clientWidth || 360;
        const h = this.stage.clientHeight || this.options.height || 290;

        this.camera = new THREE.PerspectiveCamera(36, w / h, 0.1, 100);
        this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
        this.renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 2));
        this.renderer.setSize(w, h);
        this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
        this.renderer.toneMappingExposure = 1.08;
        this.stage.insertBefore(this.renderer.domElement, this.stage.firstChild);

        // Studio clinical lighting
        const hemi = new THREE.HemisphereLight(0xffffff, 0xc8d8dc, 0.85);
        this.scene.add(hemi);

        const keyLight = new THREE.DirectionalLight(0xfffaf0, 0.95);
        keyLight.position.set(5, 8, 9);
        this.scene.add(keyLight);

        const fillLight = new THREE.DirectionalLight(0xdbeafe, 0.55);
        fillLight.position.set(-7, 2, 5);
        this.scene.add(fillLight);

        const rimLight = new THREE.DirectionalLight(0xffffff, 0.45);
        rimLight.position.set(0, -5, -8);
        this.scene.add(rimLight);

        this.rootGroup = new THREE.Group();
        this.scene.add(this.rootGroup);

        this.upperGroup = new THREE.Group();
        this.lowerGroup = new THREE.Group();
        // Hinge pivot at the back of the jaw for realistic opening
        this.lowerPivot = new THREE.Group();
        this.lowerPivot.position.set(0, -0.15, -2.6);
        this.lowerGroup.position.set(0, 0.15, 2.6);
        this.lowerPivot.add(this.lowerGroup);

        this.rootGroup.add(this.upperGroup);
        this.rootGroup.add(this.lowerPivot);

        this._buildDentalArches(THREE);

        this.raycaster = new THREE.Raycaster();
        this.pointer = new THREE.Vector2();

        this._bindPointerEvents();
        this._bindResize();
        this._animate();
      } catch (err) {
        this.stage.innerHTML =
          '<div style="display:grid;place-items:center;height:100%;color:var(--muted);font-size:0.84rem;padding:1rem;text-align:center;">WebGL 3D view is unavailable in this browser.</div>';
      }
    }

    _buildDentalArches(THREE) {
      const gumMat = new THREE.MeshStandardMaterial({
        color: COLORS.gum,
        roughness: 0.45,
        metalness: 0.02,
      });

      // Upper & Lower Gum Arches
      const upperCurve = createArchCurve(THREE, true);
      const lowerCurve = createArchCurve(THREE, false);

      const upperGumGeo = new THREE.TubeGeometry(upperCurve, 44, 0.44, 14, false);
      const upperGum = new THREE.Mesh(upperGumGeo, gumMat);
      upperGum.position.y = 0.44;
      this.upperGroup.add(upperGum);

      const lowerGumGeo = new THREE.TubeGeometry(lowerCurve, 44, 0.42, 14, false);
      const lowerGum = new THREE.Mesh(lowerGumGeo, gumMat);
      lowerGum.position.y = -0.44;
      this.lowerGroup.add(lowerGum);

      // Build Upper Teeth #1 (patient right molar) -> #16 (patient left molar)
      // Viewer looking at patient front: patient right is on viewer's LEFT (negative X)
      for (let i = 0; i < 16; i++) {
        const toothNum = i + 1;
        const t = (i + 0.5) / 16;
        this._placeTooth(THREE, toothNum, upperCurve, t, true, this.upperGroup);
      }

      // Build Lower Teeth #32 (patient right molar) -> #17 (patient left molar)
      for (let i = 0; i < 16; i++) {
        const toothNum = 32 - i;
        const t = (i + 0.5) / 16;
        this._placeTooth(THREE, toothNum, lowerCurve, t, false, this.lowerGroup);
      }
    }

    _placeTooth(THREE, toothNum, curve, t, isUpper, parentGroup) {
      const kind = getToothKind(toothNum);
      const geo = createToothGeometry(THREE, kind, isUpper);

      let baseColor = COLORS.healthy;
      if (this.options.treatedTeeth.has(toothNum)) baseColor = COLORS.treated;
      if (this.options.attentionTeeth.has(toothNum)) baseColor = COLORS.attention;

      const mat = new THREE.MeshStandardMaterial({
        color: baseColor,
        roughness: 0.22,
        metalness: 0.04,
        emissive: 0x000000,
        emissiveIntensity: 0.35,
      });

      const mesh = new THREE.Mesh(geo, mat);
      const pt = curve.getPointAt(t);
      const tangent = curve.getTangentAt(t);

      mesh.position.copy(pt);
      mesh.position.y += isUpper ? 0.06 : -0.06;

      // Orient tooth face outward along the arch normal
      const yaw = Math.atan2(tangent.x, tangent.z) + Math.PI / 2;
      mesh.rotation.y = yaw;
      // Subtle natural labial tilt
      mesh.rotation.x = isUpper ? 0.06 : -0.06;

      mesh.userData = {
        toothNum: String(toothNum),
        baseColor,
        name: TOOTH_NAMES[toothNum] || ('Tooth #' + toothNum),
      };

      parentGroup.add(mesh);
      this.toothMeshes.set(String(toothNum), mesh);
    }

    _updateToothVisual(mesh) {
      if (!mesh) return;
      const num = mesh.userData.toothNum;
      const isSelected = this.selected.has(num);
      const isHovered = this.hoveredMesh === mesh;

      if (isSelected) {
        mesh.material.color.setHex(COLORS.selected);
        mesh.material.emissive.setHex(COLORS.selectedEmissive);
        mesh.scale.set(1.12, 1.12, 1.12);
      } else {
        mesh.material.color.setHex(mesh.userData.baseColor);
        mesh.material.emissive.setHex(isHovered ? COLORS.hoverEmissive : 0x000000);
        mesh.scale.set(isHovered ? 1.07 : 1, isHovered ? 1.07 : 1, isHovered ? 1.07 : 1);
      }
    }

    _raycastTooth(clientX, clientY) {
      if (!this.renderer || !this.camera) return null;
      const rect = this.renderer.domElement.getBoundingClientRect();
      this.pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      this.pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      this.raycaster.setFromCamera(this.pointer, this.camera);
      const hits = this.raycaster.intersectObjects(Array.from(this.toothMeshes.values()), false);
      return hits.length ? hits[0].object : null;
    }

    _bindPointerEvents() {
      const dom = this.renderer.domElement;
      dom.style.cursor = 'grab';

      dom.addEventListener('pointerdown', (e) => {
        this.isDragging = true;
        this.dragMoved = false;
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        dom.style.cursor = 'grabbing';
        if (dom.setPointerCapture) {
          try { dom.setPointerCapture(e.pointerId); } catch (_) {}
        }
      });

      dom.addEventListener('pointermove', (e) => {
        if (this.isDragging) {
          const dx = e.clientX - this.lastX;
          const dy = e.clientY - this.lastY;
          if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
            this.dragMoved = true;
            this.autoSpin = false;
            const spinBtn = this.container.querySelector('[data-action="spin"]');
            if (spinBtn) spinBtn.classList.remove('is-active');
          }
          this.targetTheta -= dx * 0.011;
          this.targetPhi = Math.max(0.18, Math.min(Math.PI - 0.18, this.targetPhi - dy * 0.009));
          this.lastX = e.clientX;
          this.lastY = e.clientY;
          return;
        }

        const hit = this._raycastTooth(e.clientX, e.clientY);
        if (hit !== this.hoveredMesh) {
          const prev = this.hoveredMesh;
          this.hoveredMesh = hit;
          if (prev) this._updateToothVisual(prev);
          if (hit) {
            this._updateToothVisual(hit);
            dom.style.cursor = 'pointer';
            this.tooltip.textContent = `Tooth #${hit.userData.toothNum} — ${hit.userData.name}`;
          } else {
            dom.style.cursor = 'grab';
            this._resetTooltipText();
          }
        }
      });

      dom.addEventListener('pointerup', (e) => {
        if (!this.isDragging) return;
        this.isDragging = false;
        dom.style.cursor = this.hoveredMesh ? 'pointer' : 'grab';

        if (!this.dragMoved) {
          const hit = this._raycastTooth(e.clientX, e.clientY);
          if (hit) {
            this.toggleTooth(hit.userData.toothNum);
          }
        }
      });

      dom.addEventListener('pointerleave', () => {
        this.isDragging = false;
        if (this.hoveredMesh) {
          const prev = this.hoveredMesh;
          this.hoveredMesh = null;
          this._updateToothVisual(prev);
        }
        this._resetTooltipText();
      });

      dom.addEventListener(
        'wheel',
        (e) => {
          e.preventDefault();
          this.targetRadius = Math.max(5.2, Math.min(14.5, this.targetRadius + e.deltaY * 0.006));
        },
        { passive: false }
      );
    }

    _resetTooltipText() {
      if (this.selected.size > 0) {
        const list = this.getSelected().map((t) => '#' + t).join(', ');
        this.tooltip.textContent = `Selected: ${list} • Drag to rotate 360°`;
      } else {
        this.tooltip.textContent = 'Drag to rotate 360° • Scroll to zoom • Click a tooth';
      }
    }

    _bindResize() {
      const resize = () => {
        if (!this.renderer || !this.camera || !this.stage) return;
        const w = this.stage.clientWidth;
        const h = this.stage.clientHeight;
        if (w > 10 && h > 10) {
          this.camera.aspect = w / h;
          this.camera.updateProjectionMatrix();
          this.renderer.setSize(w, h);
        }
      };

      if (global.ResizeObserver) {
        this._ro = new ResizeObserver(resize);
        this._ro.observe(this.stage);
      }
      global.addEventListener('resize', resize);
    }

    setViewPreset(preset) {
      this.autoSpin = false;
      const spinBtn = this.container.querySelector('[data-action="spin"]');
      if (spinBtn) spinBtn.classList.remove('is-active');

      if (preset === 'front') {
        this.targetTheta = 0;
        this.targetPhi = Math.PI * 0.46;
        this.targetRadius = 9.2;
      } else if (preset === 'upper') {
        this.targetTheta = 0;
        this.targetPhi = Math.PI * 0.82;
        this.targetRadius = 8.4;
        this.jawOpen = true;
        this.targetJawAngle = 0.52;
      } else if (preset === 'lower') {
        this.targetTheta = 0;
        this.targetPhi = Math.PI * 0.22;
        this.targetRadius = 8.4;
        this.jawOpen = true;
        this.targetJawAngle = 0.52;
      } else if (preset === 'left') {
        this.targetTheta = Math.PI * 0.48;
        this.targetPhi = Math.PI * 0.48;
        this.targetRadius = 9.4;
      } else if (preset === 'right') {
        this.targetTheta = -Math.PI * 0.48;
        this.targetPhi = Math.PI * 0.48;
        this.targetRadius = 9.4;
      }

      const jawBtn = this.container.querySelector('[data-action="jaw"]');
      if (jawBtn) {
        jawBtn.classList.toggle('is-active', this.jawOpen);
        jawBtn.textContent = this.jawOpen ? 'Close Jaw' : 'Open Jaw';
      }
    }

    toggleTooth(toothNum, silent) {
      const key = String(toothNum);
      if (!this.options.multiSelect) {
        const already = this.selected.has(key);
        this.selected.clear();
        this.toothMeshes.forEach((m) => this._updateToothVisual(m));
        if (!already) this.selected.add(key);
      } else {
        if (this.selected.has(key)) this.selected.delete(key);
        else this.selected.add(key);
      }

      const mesh = this.toothMeshes.get(key);
      if (mesh) this._updateToothVisual(mesh);
      this._resetTooltipText();

      if (!silent && typeof this.options.onChange === 'function') {
        this.options.onChange(this.getSelected());
      }
    }

    selectTeeth(list, silent) {
      this.selected.clear();
      (list || []).forEach((t) => {
        const key = String(t).replace(/[^0-9]/g, '');
        if (this.toothMeshes.has(key)) this.selected.add(key);
      });
      this.toothMeshes.forEach((m) => this._updateToothVisual(m));
      this._resetTooltipText();
      if (!silent && typeof this.options.onChange === 'function') {
        this.options.onChange(this.getSelected());
      }
    }

    clear(silent) {
      this.selectTeeth([], silent);
    }

    getSelected() {
      return Array.from(this.selected).sort((a, b) => parseInt(a, 10) - parseInt(b, 10));
    }

    _animate() {
      if (this._disposed) return;
      this._rafId = global.requestAnimationFrame(() => this._animate());

      if (this.autoSpin && !this.isDragging) {
        this.targetTheta += 0.009;
      }

      // Smooth damped interpolation
      this.theta += (this.targetTheta - this.theta) * 0.12;
      this.phi += (this.targetPhi - this.phi) * 0.12;
      this.radius += (this.targetRadius - this.radius) * 0.12;
      this.jawAngle += (this.targetJawAngle - this.jawAngle) * 0.12;

      if (this.lowerPivot) {
        this.lowerPivot.rotation.x = this.jawAngle;
      }

      const sinPhi = Math.sin(this.phi);
      this.camera.position.set(
        this.radius * sinPhi * Math.sin(this.theta),
        this.radius * Math.cos(this.phi),
        this.radius * sinPhi * Math.cos(this.theta)
      );
      this.camera.lookAt(0, 0, 0.35);

      this.renderer.render(this.scene, this.camera);
    }
  }

  global.Odontogram3DViewer = Odontogram3DViewer;
})(window);
