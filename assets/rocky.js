/*
 * Rocky v rohu obrazovky – 3D postavička, která se natáčí za kurzorem myši.
 *
 * Vlastní stylizovaná kresba z primitiv knihovny three.js (vendor/three.min.js,
 * licence MIT, přiložená lokálně – funguje i bez internetu): kamenný
 * pětiboký krunýř a pět nohou se třemi prsty. Nohy stojí na místě a za
 * kurzorem se natáčí a naklání jen krunýř (Rocky v knize nemá oči – vnímá zvukem).
 *
 * Plátno nepřijímá kliknutí (pointer-events: none), takže nikdy neblokuje
 * ovládání dashboardu. Při „omezit pohyb“ v systému Rocky nedýchá a otáčí
 * se bez plynulého dobíhání. Na úzkých obrazovkách je skrytý (CSS).
 */
(function () {
    "use strict";

    var SIZE = 150;                 // velikost plátna v CSS px
    var LEGS = 5;
    var MAX_YAW = 0.95, MAX_TILT_UP = 0.35, MAX_TILT_DOWN = 0.2, MAX_ROLL = 0.12;   // rad
    var HEAD_PIVOT_Y = -0.27;       // krunýř se otáčí kolem své spodní hrany
    var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    /** Deterministický „šum“ podle polohy – stejné vrcholy se posunou stejně (bez trhlin). */
    function bump(x, y, z) {
        var s = Math.sin(x * 12.9898 + y * 78.233 + z * 37.719) * 43758.5453;
        return s - Math.floor(s) - 0.5;
    }

    /** Hrbolatý kámen: každý vrchol posuneme podle šumu ve směru od středu. */
    function roughen(geometry, amount) {
        var pos = geometry.attributes.position, v = new THREE.Vector3();
        for (var i = 0; i < pos.count; i++) {
            v.fromBufferAttribute(pos, i);
            var k = 1 + amount * bump(Math.round(v.x * 50), Math.round(v.y * 50), Math.round(v.z * 50));
            pos.setXYZ(i, v.x * k, v.y * (1 + (k - 1) * 0.5), v.z * k);
        }
        geometry.computeVertexNormals();
        return geometry;
    }

    /** Válec mezi dvěma body (článek nohy). */
    function limb(a, b, r0, r1, material) {
        var dir = new THREE.Vector3().subVectors(b, a), len = dir.length();
        var mesh = new THREE.Mesh(roughen(new THREE.CylinderGeometry(r1, r0, len, 6, 2), 0.12), material);
        mesh.position.copy(a).addScaledVector(dir, 0.5);
        mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
        return mesh;
    }

    function joint(p, r, material) {
        var m = new THREE.Mesh(roughen(new THREE.IcosahedronGeometry(r, 0), 0.15), material);
        m.position.copy(p);
        return m;
    }

    /**
     * Sestaví Rockyho ze dvou částí:
     *   base – pevně stojící nohy a spodní kruh, na který jsou nohy připojené,
     *   head – krunýř, který se jako věžička natáčí a naklání za kurzorem.
     * Rocky v knize obličej nemá; „hlasový otvor“ (štěrbiny vpředu na krunýři)
     * je náš vymyšlený detail, aby bylo vidět, kam se krunýř natočil
     * (Eridiané mluví hudebními tóny).
     */
    function buildRocky() {
        var rock = new THREE.MeshStandardMaterial({ color: 0x6f5f4e, roughness: 0.95, metalness: 0.05, flatShading: true });
        var dark = new THREE.MeshStandardMaterial({ color: 0x3e342b, roughness: 1, flatShading: true });
        var slot = new THREE.MeshStandardMaterial({ color: 0x120d09, roughness: 1 });

        // --- Pevná část: spodní kruh a nohy (chodidla se nehýbou) ---
        var base = new THREE.Group();
        var belly = new THREE.Mesh(new THREE.CylinderGeometry(0.62, 0.5, 0.16, LEGS), dark);
        belly.rotation.y = Math.PI / LEGS;
        belly.position.y = -0.3;
        base.add(belly);
        for (var i = 0; i < LEGS; i++) {
            var leg = new THREE.Group();
            var hip = new THREE.Vector3(0.5, -0.22, 0), knee = new THREE.Vector3(1.1, 0.5, 0),
                foot = new THREE.Vector3(1.38, -0.62, 0);
            leg.add(limb(hip, knee, 0.17, 0.13, rock));
            leg.add(joint(knee, 0.15, rock));
            leg.add(limb(knee, foot, 0.13, 0.09, rock));
            // Ruka: tři krátké prsty rozevřené dopředu a do stran.
            [-0.45, 0, 0.45].forEach(function (spread) {
                var tip = new THREE.Vector3(foot.x + 0.2 * Math.cos(spread), foot.y - 0.08, 0.2 * Math.sin(spread));
                leg.add(limb(foot, tip, 0.07, 0.03, dark));
            });
            // Nohy pod úhly 18° + i·72°: dvě přední (234° a 306°) stojí symetricky po stranách
            // diváka, takže hlasový otvor mezi nimi není zakrytý.
            leg.rotation.y = i * Math.PI * 2 / LEGS + Math.PI / 10;
            base.add(leg);
        }

        // --- Otočná část: krunýř (osa otáčení u jeho spodní hrany) ---
        var head = new THREE.Group();
        head.position.y = HEAD_PIVOT_Y;
        var inner = new THREE.Group();
        inner.position.y = -HEAD_PIVOT_Y;           // geometrie dál v souřadnicích těla
        head.add(inner);
        var shell = new THREE.Mesh(roughen(new THREE.CylinderGeometry(0.55, 0.75, 0.55, LEGS, 3), 0.22), rock);
        shell.rotation.y = Math.PI / LEGS;          // přední plocha krunýře míří k divákovi (+z)
        inner.add(shell);
        var dome = new THREE.Mesh(roughen(new THREE.SphereGeometry(0.5, 10, 6, 0, Math.PI * 2, 0, Math.PI / 2), 0.14), rock);
        dome.scale.set(1, 0.42, 1);
        dome.position.y = 0.25;
        inner.add(dome);
        // Hlasový otvor na přední ploše (plocha je skloněná o ~16° dozadu).
        var vent = new THREE.Group();
        vent.position.set(0, 0.02, 0.6);
        vent.rotation.x = -0.29;
        var plate = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.34, 0.06), dark);
        vent.add(plate);
        [-0.09, 0, 0.09].forEach(function (y) {
            var bar = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.045, 0.04), slot);
            bar.position.set(0, y, 0.025);
            vent.add(bar);
        });
        inner.add(vent);
        return { base: base, head: head };
    }

    function start() {
        if (!window.THREE) { setTimeout(start, 200); return; }   // three.min.js se načítá po tomto souboru
        if (document.getElementById("rocky")) { return; }
        var canvas = document.createElement("canvas");
        canvas.id = "rocky";
        canvas.className = "rocky";
        canvas.setAttribute("aria-hidden", "true");
        document.body.appendChild(canvas);

        var renderer;
        try {
            renderer = new THREE.WebGLRenderer({ canvas: canvas, alpha: true, antialias: true });
        } catch (e) {
            canvas.remove();      // bez WebGL Rocky prostě nebude – dashboard funguje dál
            return;
        }
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.setSize(SIZE, SIZE, false);

        var scene = new THREE.Scene();
        var camera = new THREE.PerspectiveCamera(30, 1, 0.1, 50);
        camera.position.set(0, 2.4, 6.2);
        camera.lookAt(0, -0.15, 0);

        scene.add(new THREE.HemisphereLight(0xb8c8e8, 0x2a1e14, 0.7));
        var key = new THREE.DirectionalLight(0xffe6c4, 0.8);
        key.position.set(2.5, 4, 3);
        scene.add(key);
        var rim = new THREE.DirectionalLight(0x3987e5, 1.0);     // modrý obrys (barva lodi Hail Mary)
        rim.position.set(-3, 1.5, -3);
        scene.add(rim);

        var shadow = new THREE.Mesh(new THREE.CircleGeometry(1.35, 32),
                                    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.22 }));
        shadow.rotation.x = -Math.PI / 2;
        shadow.position.y = -0.74;
        scene.add(shadow);

        var rocky = buildRocky();
        var body = new THREE.Group();
        body.add(rocky.base);
        body.add(rocky.head);
        scene.add(body);

        // Cíl natočení podle polohy kurzoru vůči Rockymu na obrazovce.
        var target = { yaw: 0, roll: 0, tilt: 0 }, cur = { yaw: 0, roll: 0, tilt: 0 };
        function clamp(v, lo, hi) { return Math.min(Math.max(v, lo), hi); }
        window.addEventListener("pointermove", function (ev) {
            var r = canvas.getBoundingClientRect();
            var dx = (ev.clientX - (r.left + r.width / 2)) / Math.max(window.innerWidth, 1);
            var dy = (ev.clientY - (r.top + r.height / 2)) / Math.max(window.innerHeight, 1);
            // tanh: plynulé přiblížení k maximu – i pro vzdálený kurzor zůstane otvor vidět (max ~55°).
            target.yaw = MAX_YAW * Math.tanh(dx * 2.5);                    // otvor se otočí ke kurzoru
            target.tilt = clamp(dy * 1.2, -MAX_TILT_UP, MAX_TILT_DOWN);   // kurzor výš = krunýř se zvedne
            target.roll = -MAX_ROLL * Math.tanh(dx * 2.5);                // lehké naklonění do strany
            wake();
        }, { passive: true });

        var last = performance.now(), running = false;
        function wake() { if (!running) { running = true; last = performance.now(); requestAnimationFrame(frame); } }

        function frame(now) {
            var dt = Math.min((now - last) / 1000, 0.1);
            last = now;
            var k = reduceMotion ? 1 : 1 - Math.exp(-dt * 5);
            var settled = true;
            ["yaw", "roll", "tilt"].forEach(function (a) {
                cur[a] += (target[a] - cur[a]) * k;
                if (Math.abs(target[a] - cur[a]) > 1e-3) { settled = false; }
            });
            // Nohy stojí; otáčí se jen krunýř (nejdřív kolem svislé osy, pak náklon).
            rocky.head.rotation.set(cur.tilt, cur.yaw, cur.roll, "YXZ");
            if (!reduceMotion) {
                rocky.head.position.y = HEAD_PIVOT_Y + Math.sin(now / 1000 * 1.7) * 0.02;   // „dýchání“
            }
            renderer.render(scene, camera);
            // Při omezení pohybu se smyčka po dotočení zastaví (probudí ji až další pohyb myši);
            // ve skryté záložce prohlížeče se zastaví vždy.
            if (reduceMotion && settled) { running = false; return; }
            if (document.hidden) { running = false; return; }
            requestAnimationFrame(frame);
        }
        document.addEventListener("visibilitychange", function () { if (!document.hidden) { wake(); } });
        wake();
    }

    if (document.readyState === "complete") { start(); } else { window.addEventListener("load", start); }
})();
