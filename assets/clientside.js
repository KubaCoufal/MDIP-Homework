/*
 * Hodiny mise v prohlížeči (clientside callbacky Dash).
 *
 * Proč v JavaScriptu: při přehrávání se čas mění 20× za sekundu. Trajektorie
 * je už v prohlížeči (dcc.Store "trajectory-store"), takže stačí ji
 * interpolovat a posunout loď funkcí Plotly.restyle / Plotly.relayout.
 * Server se vůbec nevolá a grafy se nepřekreslují celé -> plynulá animace
 * bez blikání a 3D mapa si zachová natočení kamery.
 *
 * Dash načítá soubory ze složky assets/ automaticky.
 */
(function () {
    "use strict";

    var C_M_S = 299792458;
    var STEPS_PER_PLAYBACK = 400;   // kroků na jedno přehrání celé mise

    // Gravitační kompas
    var GM_SUN = 1.32712440018e20;          // gravitační parametr Slunce [m³/s²]
    var LY_M = 9460730472580800;            // světelný rok [m]
    var AU_LY = 1.495978707e11 / LY_M;      // nejmenší vzdálenost: 1 au (start z oběžné dráhy Země)
    var GRAVITY_MIN_SHARE = 0.01;           // šipka jen pro tah >= 1 % nejsilnějšího
    var GRAVITY_MAX_ARROWS = 8;
    var SPHERE_EYE_DISTANCE = 1.45;         // koule přebírá jen SMĚR pohledu, ne přiblížení

    // ---- formátování česky (stejná pravidla jako hailmary/formatting.py) ----
    function fmtNumber(value, decimals) {
        if (value === null || value === undefined || isNaN(value)) { return "–"; }
        if (!isFinite(value)) { return "∞"; }
        return new Intl.NumberFormat("cs-CZ", {
            minimumFractionDigits: decimals, maximumFractionDigits: decimals
        }).format(value);
    }

    function plural(n, one, few, many) {
        if (n === 1) { return one; }
        if (n >= 2 && n <= 4) { return few; }
        return many;
    }

    function fmtYears(years) {
        var total = Math.round(years * 12);
        var y = Math.floor(total / 12), m = total % 12, parts = [];
        if (y) { parts.push(y + " " + plural(y, "rok", "roky", "let")); }
        if (m || !y) { parts.push(m + " " + plural(m, "měsíc", "měsíce", "měsíců")); }
        return parts.join(" ");
    }

    function fmtMass(kg) {
        var t = kg / 1000;
        return fmtNumber(t, t >= 100 ? 0 : 1) + " t";
    }

    var SUPERSCRIPT = { "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵",
                        "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹", "-": "⁻" };

    /** Zrychlení v pm/s² česky; velmi velká/malá čísla jako 5,92·10⁹. */
    function fmtAccel(v) {
        if (v === 0) { return "0"; }
        if (v >= 1e4 || v < 0.01) {
            var exp = Math.floor(Math.log10(v));
            var sup = String(exp).split("").map(function (c) { return SUPERSCRIPT[c]; }).join("");
            return fmtNumber(v / Math.pow(10, exp), 2) + "·10" + sup;
        }
        return fmtNumber(v, v < 10 ? 2 : 1);
    }

    // ---- interpolace trajektorie ----
    function lowerIndex(xs, x) {
        // Binární vyhledávání: poslední index i, pro který xs[i] <= x.
        var lo = 0, hi = xs.length - 1;
        while (hi - lo > 1) {
            var mid = (lo + hi) >> 1;
            if (xs[mid] <= x) { lo = mid; } else { hi = mid; }
        }
        return lo;
    }

    function stateAt(cols, t) {
        var ts = cols.t, n = ts.length;
        t = Math.min(Math.max(t, ts[0]), ts[n - 1]);
        var i = lowerIndex(ts, t), j = Math.min(i + 1, n - 1);
        var w = ts[j] > ts[i] ? (t - ts[i]) / (ts[j] - ts[i]) : 0;
        var s = { t: t, index: i };
        ["tau", "x", "px", "py", "pz", "beta", "gamma", "mass_kg", "accel"].forEach(function (k) {
            s[k] = cols[k][i] + (cols[k][j] - cols[k][i]) * w;
        });
        s.phase = cols.phase[w < 0.5 ? i : j];
        s.leg = cols.leg[w < 0.5 ? i : j];
        return s;
    }

    // ---- přímá úprava grafů bez překreslení ----
    function plotDiv(id) {
        var el = document.getElementById(id);
        var gd = el ? el.querySelector(".js-plotly-plot") : null;
        return gd && gd._fullLayout ? gd : null;
    }

    function moveNowLine(id, x) {
        var gd = plotDiv(id);
        if (gd && gd.layout.shapes && gd.layout.shapes.length) {
            window.Plotly.relayout(gd, { "shapes[0].x0": x, "shapes[0].x1": x });
        }
    }

    // ---- gravitační kompas ----
    var starCache = { ref: null, stars: [] };

    function starsFrom(records) {
        // Katalog se převede jen jednou (dokud se nezmění odkaz na data ve Store).
        if (records !== starCache.ref) {
            starCache = { ref: records, stars: (records || []).map(function (r) {
                return { name: r.name, x: r.x_ly, y: r.y_ly, z: r.z_ly, m: r.mass_sun || 0,
                         cls: r.spectral_class };
            }) };
        }
        return starCache.stars;
    }

    /**
     * Newtonův gravitační tah všech hvězd na loď v poloze s (px, py, pz) [ly].
     * Vrací tahy seřazené od nejsilnějšího, vybrané šipky a výslednou sílu.
     */
    function gravityAt(stars, s) {
        var pulls = [], nx = 0, ny = 0, nz = 0;
        stars.forEach(function (st) {
            var dx = st.x - s.px, dy = st.y - s.py, dz = st.z - s.pz;
            var r = Math.sqrt(dx * dx + dy * dy + dz * dz);
            var rm = Math.max(r, AU_LY) * LY_M;
            var a = GM_SUN * st.m / (rm * rm) * 1e12;            // pm/s²
            var ux = r > 0 ? dx / r : 0, uy = r > 0 ? dy / r : 0, uz = r > 0 ? dz / r : 0;
            nx += a * ux; ny += a * uy; nz += a * uz;
            pulls.push({ name: st.name, a: a, ux: ux, uy: uy, uz: uz, cls: st.cls, r: r });
        });
        pulls.sort(function (p, q) { return q.a - p.a; });
        var amax = pulls.length ? pulls[0].a : 0;
        var shown = pulls.filter(function (p) { return p.a >= amax * GRAVITY_MIN_SHARE; })
                         .slice(0, GRAVITY_MAX_ARROWS);
        var net = Math.sqrt(nx * nx + ny * ny + nz * nz);
        return { shown: shown, amax: amax, net: net,
                 nu: net > 0 ? [nx / net, ny / net, nz / net] : [0, 0, 0] };
    }

    /** Délka šipky: logaritmicky, 1 % nejsilnějšího = 0,35, nejsilnější = 1. */
    function arrowLength(a, amax) {
        var share = Math.max(a / amax, GRAVITY_MIN_SHARE);
        return Math.min(0.35 + 0.65 * (Math.log10(share) + 2) / 2, 1.2);
    }

    function drawGravity(g) {
        var gd = plotDiv("gravity-sphere");
        if (!gd || !g) { return; }
        var colors = (gd.layout.meta || {}).spectral_colors || {};
        var lx = [], ly = [], lz = [], lc = [], cx = [], cy = [], cz = [], cu = [], cv = [], cw = [];
        var tx = [], ty = [], tz = [], tt = [];
        g.shown.forEach(function (p) {
            if (p.r === 0) { return; }   // loď přímo ve hvězdě: směr není definován
            var L = arrowLength(p.a, g.amax), col = colors[p.cls] || "#c3c2b7";
            lx.push(0, p.ux * L, null); ly.push(0, p.uy * L, null); lz.push(0, p.uz * L, null);
            lc.push(col, col, col);
            cx.push(p.ux * L); cy.push(p.uy * L); cz.push(p.uz * L);
            cu.push(p.ux); cv.push(p.uy); cw.push(p.uz);
            tx.push(p.ux * (L + 0.14)); ty.push(p.uy * (L + 0.14)); tz.push(p.uz * (L + 0.14));
            tt.push(p.name.split(" (")[0]);
        });
        var Ln = g.net > 0 ? arrowLength(g.net, g.amax) : 0, n = g.nu;
        // Stopy: 0 čáry, 1 hroty, 2 popisky, 3 čára výsledné síly, 4 hrot výsledné síly.
        window.Plotly.restyle(gd, { x: [lx, tx, [0, n[0] * Ln]], y: [ly, ty, [0, n[1] * Ln]],
                                    z: [lz, tz, [0, n[2] * Ln]] }, [0, 2, 3]);
        window.Plotly.restyle(gd, { "line.color": [lc] }, [0]);
        window.Plotly.restyle(gd, { text: [tt] }, [2]);
        window.Plotly.restyle(gd, { x: [cx, [n[0] * Ln]], y: [cy, [n[1] * Ln]], z: [cz, [n[2] * Ln]],
                                    u: [cu, [n[0]]], v: [cv, [n[1]]], w: [cw, [n[2]]] }, [1, 4]);
    }

    function gravityMarkdown(g) {
        if (!g || !g.shown.length) { return ""; }
        var rows = g.shown.map(function (p) {
            var where = p.r < AU_LY ? " (loď u hvězdy – směr nedefinován, mimo výslednici)" :
                        p.r < 0.01 ? " (loď u hvězdy)" : "";
            return "| " + p.name + where + " | " + fmtAccel(p.a) + " | " +
                   fmtNumber(100 * p.a / g.amax, 0) + " % |";
        });
        return "**Výsledná síla:** " + fmtAccel(g.net) + " pm/s²\n\n" +
               "| Hvězda | Tah (pm/s²) | Vůči nejsilnější |\n|---|---:|---:|\n" + rows.join("\n");
    }

    // ---- natočení koule podle hvězdné mapy ----
    function sphereCamera(cam) {
        var e = (cam && cam.eye) || { x: 1.2, y: 1.2, z: 0.7 };
        var k = SPHERE_EYE_DISTANCE / (Math.sqrt(e.x * e.x + e.y * e.y + e.z * e.z) || 1);
        return { eye: { x: e.x * k, y: e.y * k, z: e.z * k }, up: (cam && cam.up) || { x: 0, y: 0, z: 1 },
                 center: { x: 0, y: 0, z: 0 } };
    }

    /**
     * Propojí kameru hvězdné mapy s koulí: při každém otočení mapy (i během
     * tažení myší – událost plotly_relayouting) se koule natočí stejně.
     * Po přepnutí záložky vzniknou nové prvky grafů, proto se propojení obnoví.
     */
    function linkCameras() {
        var map = plotDiv("star-map"), sphere = plotDiv("gravity-sphere");
        if (!map || !sphere || map._hmSphere === sphere) { return; }
        if (!map._fullLayout.scene || !sphere._fullLayout.scene) { return; }  // 3D scéna ještě nevznikla
        map._hmSphere = sphere;
        if (!map._hmLinked) {
            map._hmLinked = true;
            var follow = function (ev) {
                var cam = ev && ev["scene.camera"], target = map._hmSphere;
                if (cam && target && target._fullLayout) {
                    window.Plotly.relayout(target, { "scene.camera": sphereCamera(cam) });
                }
            };
            map.on("plotly_relayouting", follow);
            map.on("plotly_relayout", follow);
        }
        window.Plotly.relayout(sphere, { "scene.camera": sphereCamera(map._fullLayout.scene.camera) });
    }

    function applyToGraphs(data, s, gravity) {
        if (!window.Plotly) { return; }
        linkCameras();
        drawGravity(gravity);
        var map = plotDiv("star-map");
        if (map && map.data.length > 1) {
            // Stopa 0 = loď, stopa 1 = uražená dráha (průchozí body + aktuální poloha).
            var tx = [], ty = [], tz = [];
            data.waypoints.forEach(function (p, k) {
                if (data.waypoint_x[k] < s.x) { tx.push(p[0]); ty.push(p[1]); tz.push(p[2]); }
            });
            tx.push(s.px); ty.push(s.py); tz.push(s.pz);
            window.Plotly.restyle(map, { x: [[s.px], tx], y: [[s.py], ty], z: [[s.pz], tz] }, [0, 1]);
        }
        moveNowLine("clocks", s.t);
        moveNowLine("velocity", s.t);
        moveNowLine("mass", s.tau);
    }

    // Vždy se kreslí jen NEJNOVĚJŠÍ stav, nejvýš jednou za snímek obrazovky.
    // (Dřívější verze plánovala opožděná překreslení se starým stavem – loď
    // pak při přehrávání poskakovala dopředu a dozadu.)
    var latest = null, framePending = false;

    function drawLatest() {
        framePending = false;
        if (latest) { applyToGraphs(latest.data, latest.state, latest.gravity); }
    }

    function requestDraw() {
        if (!framePending) {
            framePending = true;
            window.requestAnimationFrame(drawLatest);
        }
    }

    window.dash_clientside = Object.assign({}, window.dash_clientside, {
        hailmary: {
            /**
             * Synchronizuje vše, co závisí na hodinách mise: polohu lodi na mapě,
             * svislé čáry „teď“, ukazatele a gravitační kompas. Spouští se posuvníkem, novou
             * trajektorií i přepnutím záložky (grafy v nové záložce se teprve
             * vykreslují, proto se úprava zopakuje s malým zpožděním).
             */
            syncClock: function (clock, data, tab, catalog) {
                var nu = window.dash_clientside.no_update;
                if (!data) { return Array(14).fill(nu); }
                var s = stateAt(data.columns, clock || 0);
                var gravity = gravityAt(starsFrom(catalog), s);
                latest = { data: data, state: s, gravity: gravity };
                requestDraw();
                var trig = (window.dash_clientside.callback_context.triggered[0] || {}).prop_id || "";
                if (trig.indexOf("clock.") !== 0) {
                    // Nová záložka nebo trajektorie: grafy se teprve vykreslují,
                    // proto se poloha dorovná ještě jednou později (vždy s nejnovějším stavem).
                    setTimeout(requestDraw, 200);
                    setTimeout(requestDraw, 800);
                }

                var legs = data.legs, cols = data.columns;
                var last = cols.t.length - 1;
                var leg = legs[s.leg];
                var flow = s.accel > 0 ? s.mass_kg * s.accel / C_M_S * 1000 : 0;
                return [
                    fmtYears(s.t), "z " + fmtYears(cols.t[last]),
                    fmtYears(s.tau), "z " + fmtYears(cols.tau[last]),
                    fmtNumber(s.beta, 4) + " c", "Etapa " + (s.leg + 1) + " · " + s.phase,
                    fmtNumber(s.gamma, 2), "1 den na lodi = " + fmtNumber(s.gamma, 1) + " dne na Zemi",
                    fmtNumber(s.x, 2) + " ly", "z " + fmtNumber(data.total_distance_ly, 2) + " ly",
                    fmtMass(s.mass_kg), "spotřeba " + fmtNumber(flow, 1) + " g/s",
                    leg.label + " · Země +" + fmtNumber(s.t, 2) + " r. · loď +" + fmtNumber(s.tau, 2) + " r.",
                    gravityMarkdown(gravity)
                ];
            },

            /** Tlačítko přehrávání a posun posuvníku při každém tiknutí časovače. */
            togglePlay: function (nPlay, nTick, value, max, disabled) {
                var trig = (window.dash_clientside.callback_context.triggered[0] || {}).prop_id || "";
                if (trig.indexOf("play") === 0) {
                    if (disabled) {
                        return [(value >= max) ? 0 : value, false, "⏸ Pozastavit"];
                    }
                    return [value, true, "▶ Přehrát"];
                }
                var next = Math.min((value || 0) + max / STEPS_PER_PLAYBACK, max);
                if (next >= max) { return [max, true, "▶ Přehrát"]; }
                return [next, false, window.dash_clientside.no_update];
            }
        }
    });
})();
