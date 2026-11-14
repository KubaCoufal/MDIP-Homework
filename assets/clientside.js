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

    // Pohled z lodi
    var PARSEC_LY = 3.261563777;
    var ERID_ID = 19799;                    // 40 Eridani A – domov Rockyho
    // Teplota podle spektrální třídy, když chybí barevný index B−V.
    var CLASS_TEMPERATURE = { O: 30000, B: 15000, A: 9000, F: 6800, G: 5600, K: 4400, M: 3200,
                              D: 10000, "?": 5000 };
    var SKY_LABELS = { 0: "Slunce", 8087: "Tau Ceti", 19799: "Erid", 71456: "α Centauri",
                       32263: "Sírius", 16496: "ε Eridani" };
    var SKY_TICKS = { 180: [[30, 60, 90, 120, 150, 180], ["30°", "60°", "90° (bok)", "120°", "150°", "180° (za lodí)"]],
                      45: [[10, 20, 30, 40], ["10°", "20°", "30°", "40°"]],
                      10: [[2, 4, 6, 8, 10], ["2°", "4°", "6°", "8°", "10°"]] };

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
                return { id: r.hyg_id, name: r.name, x: r.x_ly, y: r.y_ly, z: r.z_ly,
                         m: r.mass_sun || 0, cls: r.spectral_class, ci: r.color_index, M: r.abs_mag };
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
        if (!g) { return ""; }
        var rows = g.shown.map(function (p) {
            var where = p.r < AU_LY ? " (u hvězdy, mimo výslednici)" : p.r < 0.01 ? " (u hvězdy)" : "";
            return "| " + p.name + where + " | " + fmtAccel(p.a) + " | " +
                   fmtNumber(100 * p.a / g.amax, 0) + " % |";
        });
        // Vždy stejný počet řádků (prázdné doplníme nezlomitelnou mezerou),
        // aby panel při přehrávání neměnil výšku.
        while (rows.length < GRAVITY_MAX_ARROWS) { rows.push("|   |   |   |"); }
        return "**Výsledná síla:** " + fmtAccel(g.net) + " pm/s²\n\n" +
               "| Hvězda | Tah (pm/s²) | Vůči nejsilnější |\n|---|---:|---:|\n" + rows.join("\n");
    }

    // ---- pohled z lodi: relativistická aberace a Dopplerův jev ----
    function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
    function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
    function unit(a) { var n = Math.sqrt(dot(a, a)) || 1; return [a[0] / n, a[1] / n, a[2] / n]; }
    function clamp(v, lo, hi) { return Math.min(Math.max(v, lo), hi); }

    /** Povrchová teplota z barevného indexu B−V (Ballesteros 2012), jinak podle třídy. */
    function temperature(st) {
        if (st.ci === null || st.ci === undefined || isNaN(st.ci)) { return CLASS_TEMPERATURE[st.cls] || 5000; }
        var bv = clamp(st.ci, -0.4, 2.0);
        return 4600 * (1 / (0.92 * bv + 1.7) + 1 / (0.92 * bv + 0.62));
    }

    /** Barva černého tělesa dané teploty (aproximace T. Hellanda, 1 000–40 000 K). */
    function blackbodyColor(T) {
        var t = clamp(T, 1000, 40000) / 100, r, g, b;
        if (t <= 66) {
            r = 255;
            g = 99.4708025861 * Math.log(t) - 161.1195681661;
            b = t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
        } else {
            r = 329.698727446 * Math.pow(t - 60, -0.1332047592);
            g = 288.1221695283 * Math.pow(t - 60, -0.0755148492);
            b = 255;
        }
        var fade = T < 1500 ? Math.max(0.35, T / 1500) : 1;   // pod 1 500 K hvězda tmavne do červena
        return "rgb(" + [r, g, b].map(function (c) { return Math.round(clamp(c, 0, 255) * fade); }).join(",") + ")";
    }

    /** Úhel (ve stupních), pod kterým posádka vidí bod, který je skutečně pod úhlem theta od směru letu. */
    function aberrated(thetaDeg, beta) {
        var c = Math.cos(thetaDeg * Math.PI / 180);
        return Math.acos(clamp((c + beta) / (1 + beta * c), -1, 1)) * 180 / Math.PI;
    }

    /**
     * Obloha z lodi v okamžiku s: pro každou hvězdu skutečný a viditelný úhel od směru
     * letu, azimut, Dopplerův faktor, posunutou teplotu (barvu) a jasnost.
     */
    function skyAt(stars, s, dir) {
        var beta = s.beta, gamma = s.gamma, v = unit(dir);
        var e1 = cross([0, 0, 1], v);
        e1 = Math.sqrt(dot(e1, e1)) > 1e-6 ? unit(e1) : [1, 0, 0];
        var e2 = cross(v, e1);
        var out = { stars: [], omitted: [], beta: beta, gamma: gamma };
        stars.forEach(function (st) {
            var d = [st.x - s.px, st.y - s.py, st.z - s.pz], r = Math.sqrt(dot(d, d));
            if (r < 1e-9) { out.omitted.push(st.name); return; }   // loď stojí přímo u hvězdy
            var n = [d[0] / r, d[1] / r, d[2] / r], c = clamp(dot(n, v), -1, 1);
            var D = 1 / (gamma * (1 - beta * c));
            var T = temperature(st), mAbs = (st.M === null || isNaN(st.M)) ? 10 : st.M;
            var mApp = mAbs + 5 * Math.log10(Math.max(r, AU_LY) / PARSEC_LY) - 5;
            out.stars.push({
                id: st.id, name: st.name,
                theta: Math.acos(c) * 180 / Math.PI,
                thetaSeen: Math.acos(clamp((c + beta) / (1 + beta * c), -1, 1)) * 180 / Math.PI,
                phi: Math.atan2(dot(n, e2), dot(n, e1)) * 180 / Math.PI,
                D: D, T: T, Tseen: T * D, mSeen: mApp - 10 * Math.log10(D)
            });
        });
        return out;
    }

    function drawSky(sky, range, rest) {
        var gd = plotDiv("sky");
        if (!gd || !sky) { return; }
        var restVisible = rest ? true : "legendonly";
        if (gd.data[1] && gd.data[1].visible !== restVisible) {
            window.Plotly.restyle(gd, { visible: [restVisible] }, [1]);
        }
        var r0 = [], th0 = [], size = [], color = [], hover = [], rRest = [], thRest = [];
        var rLab = [], thLab = [], lab = [];
        sky.stars.forEach(function (p) {
            r0.push(p.thetaSeen); th0.push(p.phi);
            rRest.push(p.theta); thRest.push(p.phi);
            size.push(clamp(13 - 1.5 * p.mSeen, 2.5, 20));
            color.push(blackbodyColor(p.Tseen));
            hover.push("<b>" + p.name + "</b><br>skutečně " + fmtNumber(p.theta, 1) + "° od směru letu" +
                       " → posádka vidí " + fmtNumber(p.thetaSeen, 1) + "°<br>Dopplerův faktor × " +
                       fmtNumber(p.D, 2) + "<br>teplota " + fmtNumber(p.T, 0) + " K → " +
                       fmtNumber(p.Tseen, 0) + " K<br>jasnost " + fmtNumber(p.mSeen, 1) + " mag");
            if (SKY_LABELS[p.id]) { rLab.push(p.thetaSeen); thLab.push(p.phi); lab.push(SKY_LABELS[p.id]); }
        });
        window.Plotly.restyle(gd, { r: [r0, rRest, rLab], theta: [th0, thRest, thLab] }, [0, 1, 2]);
        window.Plotly.restyle(gd, { "marker.size": [size], "marker.color": [color], text: [hover] }, [0]);
        window.Plotly.restyle(gd, { text: [lab] }, [2]);
        var axis = gd.layout.polar.radialaxis;
        if (range && axis.range[1] !== range) {
            var ticks = SKY_TICKS[range] || SKY_TICKS[180];
            window.Plotly.relayout(gd, { "polar.radialaxis.range": [0, range],
                                         "polar.radialaxis.tickvals": ticks[0],
                                         "polar.radialaxis.ticktext": ticks[1] });
        }
        var curve = plotDiv("aberration");
        if (curve) {
            var xs = [], ys = [];
            for (var a = 0; a <= 180; a += 2) { xs.push(a); ys.push(aberrated(a, sky.beta)); }
            window.Plotly.restyle(curve, { x: [xs], y: [ys] }, [0]);
        }
    }

    function skyMarkdown(sky) {
        if (!sky) { return ""; }
        var beta = sky.beta, front = Math.sqrt((1 + beta) / (1 - beta));
        var brightest = sky.stars.reduce(function (b, p) { return (!b || p.mSeen < b.mSeen) ? p : b; }, null);
        var lines = [
            "**Rychlost:** " + fmtNumber(beta, 4) + " c · γ = " + fmtNumber(sky.gamma, 2),
            "**Polovina oblohy** (vše do 90° od směru letu) se jeví v kuželu **" +
                fmtNumber(aberrated(90, beta), 1) + "°** před lodí.",
            "**Dopplerův jev:** světlo zepředu × " + fmtNumber(front, 2) + " (modřejší), zezadu × " +
                fmtNumber(1 / front, 2) + " (červenější).",
        ];
        if (brightest) {
            lines.push("**Nejjasnější hvězda:** " + brightest.name + " (" + fmtNumber(brightest.mSeen, 1) + " mag)");
        }
        if (sky.omitted.length) {
            lines.push("*Loď stojí u hvězdy " + sky.omitted.join(", ") + " – na obloze vynechána.*");
        }
        return lines.join("\n\n");
    }

    // ---- kokpit: rám okna kolem oblohy a palubní deska ----
    var SUNLIKE_K = 5800;   // Dopplerův ukazatel: barva hvězdy jako Slunce vpředu a vzadu

    /** Bod na kružnici; úhel ve stupních, 0° = nahoru, po směru hodinových ručiček. */
    function onCircle(cx, cy, r, deg) {
        var a = (deg - 90) * Math.PI / 180;
        return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
    }

    function f1(v) { return Math.round(v * 10) / 10; }

    /**
     * SVG kokpitu pro plochu W × H: pohled z pilotního křesla ven čelním sklem.
     *
     * Čelní sklo je šestiúhelník (střední tabule + dvě boční, oddělené sloupky)
     * spočítaný tak, aby celý kruh oblohy (střed cx, cy, poloměr r) ležel ve
     * střední tabuli – výzdoba nikdy nezakryje hvězdy. Kolem je trup: strop
     * s přepínači, boční konzole s obrazovkami a horní hrana palubní desky
     * s projektorem HUD. Na skle je HUD (značka směru letu, živé údaje).
     */
    function cockpitFrameSvg(W, H, cx, cy, r) {
        var pad = 14;
        var ty = Math.max(cy - r - pad, 6), by = Math.min(cy + r + pad + 2, H - 6);
        var sx = Math.min(1.65 * r, W / 2 - 8), sy = cy + 0.2 * r;
        var tx = Math.min(1.0 * r, sx), bx = Math.min(1.2 * r, sx);
        var TL = [cx - tx, ty], TR = [cx + tx, ty], SR = [cx + sx, sy], BR = [cx + bx, by],
            BL = [cx - bx, by], SL = [cx - sx, sy];
        function P(p) { return f1(p[0]) + " " + f1(p[1]); }
        function poly(pts) { return "M" + pts.map(P).join("L") + "Z"; }
        function lerp(a, b, t) { return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]; }
        var opening = poly([TL, TR, SR, BR, BL, SL]);
        var out = [];
        out.push('<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '">');
        out.push("<defs>" +
            '<linearGradient id="ck-hull" x1="0" y1="0" x2="0" y2="1">' +
            '<stop offset="0" style="stop-color:var(--ck-hull-2)"/><stop offset="0.45" style="stop-color:var(--ck-hull-1)"/>' +
            '<stop offset="1" style="stop-color:var(--ck-hull-2)"/></linearGradient>' +
            '<linearGradient id="ck-dash" x1="0" y1="0" x2="0" y2="1">' +
            '<stop offset="0" style="stop-color:var(--ck-rim-1)"/><stop offset="1" style="stop-color:var(--ck-hull-2)"/></linearGradient>' +
            '<radialGradient id="ck-vig" gradientUnits="userSpaceOnUse" cx="' + f1(cx) + '" cy="' + f1(cy) + '" r="' + f1(1.7 * r) + '">' +
            '<stop offset="0.55" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity="0.55"/></radialGradient>' +
            '<clipPath id="ck-glass"><path d="' + opening + '"/></clipPath>' +
            "</defs>");

        // Sklo: nádech, ztmavení k okrajům a dva šikmé odlesky (jen uvnitř skla).
        out.push('<g clip-path="url(#ck-glass)">' +
            '<path d="' + opening + '" fill="rgba(110,160,255,0.035)"/>' +
            '<path d="' + opening + '" fill="url(#ck-vig)"/>' +
            '<path d="' + poly([[cx - 1.5 * r, ty], [cx - 1.15 * r, ty], [cx - 0.35 * r, by], [cx - 0.7 * r, by]]) + '" fill="#fff" fill-opacity="0.035"/>' +
            '<path d="' + poly([[cx - 1.02 * r, ty], [cx - 0.94 * r, ty], [cx - 0.16 * r, by], [cx - 0.24 * r, by]]) + '" fill="#fff" fill-opacity="0.03"/>' +
            '<path d="' + poly([[cx + 1.25 * r, ty], [cx + 1.4 * r, ty], [cx + 1.75 * r, by], [cx + 1.6 * r, by]]) + '" fill="#fff" fill-opacity="0.025"/>' +
            "</g>");

        // Trup kolem skla.
        out.push('<path fill-rule="evenodd" fill="url(#ck-hull)" d="M0 0H' + W + "V" + H + "H0Z" + opening + '"/>');

        // Strop: panel s přepínači a kontrolkami.
        var roofH = ty - 12;
        if (roofH >= 22) {
            var rw = Math.min(1.5 * r, W - 40), rx = cx - rw / 2, n = Math.max(4, Math.floor(rw / 28));
            out.push('<rect x="' + f1(rx) + '" y="5" width="' + f1(rw) + '" height="' + f1(roofH) + '" rx="6" class="ck-panel"/>');
            for (var i = 0; i < n; i++) {
                var x = rx + (i + 0.5) * rw / n, led = ["ck-led-g", "ck-led-a", "ck-led-off", "ck-led-g", "ck-led-off", "ck-led-r"][i % 6];
                out.push('<rect x="' + f1(x - 4) + '" y="' + f1(5 + roofH * 0.42) + '" width="8" height="' + f1(roofH * 0.42) + '" rx="2" class="ck-switch-key"/>');
                out.push('<circle cx="' + f1(x) + '" cy="' + f1(5 + roofH * 0.24) + '" r="2.4" class="' + led + '"/>');
            }
        }

        // Boční konzole: šikmé obrazovky (perspektiva – užší směrem k okraji).
        var side = SL[0];
        if (side > 80) {
            [-1, 1].forEach(function (dir) {
                function X(v) { return dir < 0 ? v : W - v; }
                var a = side * 0.14, b = side * 0.8, y0 = cy - 0.55 * r, h = 0.5 * r;
                var scr = [[X(a), y0 + 18], [X(b), y0], [X(b), y0 + h], [X(a), y0 + h - 14]];
                out.push('<path d="' + poly(scr) + '" class="ck-screen"/>');
                for (var k = 0; k < 5; k++) {
                    var yy = y0 + 22 + k * (h - 40) / 4, len = [0.9, 0.55, 0.75, 0.4, 0.65][k];
                    out.push('<line x1="' + f1(X(a + 8)) + '" y1="' + f1(yy + 6) + '" x2="' + f1(X(a + 8 + (b - a - 16) * len)) +
                             '" y2="' + f1(yy) + '" class="ck-screen-line"/>');
                }
                var y1 = cy + 0.15 * r;
                for (var v = 0; v < 5; v++) {
                    out.push('<rect x="' + f1(dir < 0 ? a : W - b) + '" y="' + f1(y1 + v * 16) + '" width="' + f1(b - a) +
                             '" height="6" rx="3" style="fill:var(--ck-seam)"/>');
                }
            });
        }

        // Palubní deska pod sklem: horní hrana (stínítko) a projektor HUD.
        out.push('<path d="' + poly([SL, BL, BR, SR, [W, sy + 30], [W, H], [0, H], [0, sy + 30]]) + '" fill="url(#ck-dash)" fill-opacity="0.9"/>');
        [[SL, BL], [BR, SR]].forEach(function (e) {
            var a = lerp(e[0], e[1], 0.2), b = lerp(e[0], e[1], 0.8), d = 16, h = Math.min(30, H - by - 4);
            if (h > 12) {
                out.push('<path d="' + poly([[a[0], a[1] + d], [b[0], b[1] + d], [b[0], b[1] + d + h], [a[0], a[1] + d + h]]) + '" class="ck-screen"/>');
                out.push('<line x1="' + f1(a[0] + 8) + '" y1="' + f1(a[1] + d + h / 2) + '" x2="' + f1(b[0] - 8) + '" y2="' +
                         f1(b[1] + d + h / 2) + '" class="ck-screen-line ck-amber-line"/>');
            }
        });
        var pw = Math.min(0.55 * r, 160), ph = Math.min(22, H - by - 8);
        if (ph > 10) {
            out.push('<rect x="' + f1(cx - pw / 2) + '" y="' + f1(by + 6) + '" width="' + f1(pw) + '" height="' + f1(ph) + '" rx="5" class="ck-panel"/>');
            out.push('<rect x="' + f1(cx - pw / 2 + 10) + '" y="' + f1(by + 9) + '" width="' + f1(pw - 20) + '" height="3" rx="1.5" class="ck-lens"/>');
        }

        // Rám skla a dva sloupky mezi tabulemi.
        out.push('<path d="' + opening + '" fill="none" style="stroke:var(--ck-rim-2)" stroke-width="12" stroke-linejoin="round"/>');
        out.push('<path d="' + opening + '" fill="none" style="stroke:var(--ck-hi)" stroke-width="1.2" stroke-linejoin="round"/>');
        [[TL, BL], [TR, BR]].forEach(function (m) {
            out.push('<line x1="' + P(m[0]).replace(" ", '" y1="') + '" x2="' + P(m[1]).replace(" ", '" y2="') +
                     '" style="stroke:var(--ck-rim-2)" stroke-width="10" stroke-linecap="round"/>');
            out.push('<line x1="' + f1(m[0][0] - 3) + '" y1="' + f1(m[0][1]) + '" x2="' + f1(m[1][0] - 3) + '" y2="' + f1(m[1][1]) +
                     '" style="stroke:var(--ck-hi)" stroke-width="1"/>');
        });
        [[TL, TR], [SL, BL], [BR, SR]].forEach(function (e) {
            for (var t = 0.1; t < 0.95; t += 0.16) {
                var p = lerp(e[0], e[1], t);
                out.push('<circle cx="' + f1(p[0]) + '" cy="' + f1(p[1]) + '" r="1.8" style="fill:var(--ck-bolt)"/>');
            }
        });

        // HUD na skle: značka směru letu, rohové závorky a živé údaje (vyplňuje drawCockpit).
        var hud = '<g class="ck-hud" clip-path="url(#ck-glass)">';
        hud += '<g transform="translate(' + f1(cx) + "," + f1(cy) + ')"><circle r="9"/>' +
               '<line x1="-30" y1="0" x2="-9" y2="0"/><line x1="9" y1="0" x2="30" y2="0"/><line x1="0" y1="-9" x2="0" y2="-18"/></g>';
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (c) {
            var x = cx + c[0] * 0.98 * r, y = cy + c[1] * 0.98 * r;
            hud += '<path d="M' + f1(x) + " " + f1(y - c[1] * 22) + "V" + f1(y) + "H" + f1(x - c[0] * 22) + '"/>';
        });
        hud += "</g>";
        out.push(hud);
        var lx = cx - 0.94 * r, rxx = cx + 0.94 * r, ly = cy - 0.9 * r;
        out.push('<g class="ck-hud-text">' +
            '<text x="' + f1(lx) + '" y="' + f1(ly) + '" id="ck-hud-beta"></text>' +
            '<text x="' + f1(lx) + '" y="' + f1(ly + 16) + '" id="ck-hud-gamma"></text>' +
            '<text x="' + f1(rxx) + '" y="' + f1(ly) + '" text-anchor="end" id="ck-hud-phase"></text>' +
            '<text x="' + f1(rxx) + '" y="' + f1(ly + 16) + '" text-anchor="end" id="ck-hud-time"></text>' +
            '<text x="' + f1(lx) + '" y="' + f1(cy + 0.94 * r) + '" class="ck-hud-dim">HAIL MARY · PŘÍMÝ POHLED</text>' +
            '<text x="' + f1(rxx) + '" y="' + f1(cy + 0.94 * r) + '" text-anchor="end" class="ck-hud-dim" id="ck-hud-leg"></text>' +
            "</g>");
        out.push("</svg>");
        return out.join("");
    }

    // Poslední hodnoty HUD – po překreslení rámu (změna velikosti) se hned doplní.
    var hudLast = {};
    function setHud(id, text) { hudLast[id] = text; setText(id, text); }

    /** Překreslí rám okna, jen když se změnila velikost nebo poloha kruhu oblohy. */
    function drawCockpitFrame() {
        var gd = plotDiv("sky"), frame = document.getElementById("cockpit-frame");
        if (!gd || !frame || !gd._fullLayout.polar || !gd._fullLayout.polar._subplot) { return; }
        if (!gd._hmFrameHook && gd.on) {
            gd._hmFrameHook = true;
            gd.on("plotly_afterplot", drawCockpitFrame);   // změna šířky okna prohlížeče
        }
        var sp = gd._fullLayout.polar._subplot, fr = frame.getBoundingClientRect(), gr = gd.getBoundingClientRect();
        var W = Math.round(fr.width), H = Math.round(fr.height);
        var cx = sp.cx + gr.left - fr.left, cy = sp.cy + gr.top - fr.top;
        if (!W || !H || !sp.radius) { return; }
        var key = [W, H, f1(cx), f1(cy), f1(sp.radius)].join("|");
        if (frame._hmKey === key) { return; }
        frame._hmKey = key;
        frame.innerHTML = cockpitFrameSvg(W, H, cx, cy, sp.radius);
        Object.keys(hudLast).forEach(function (id) { setText(id, hudLast[id]); });
    }

    /** Ručkový ukazatel rychlosti: oblouk 240°, 0 – 1 c. */
    var DIAL_SWEEP = 240;
    function dialArc(r, a0, a1) {
        var p0 = onCircle(60, 58, r, a0), p1 = onCircle(60, 58, r, a1);
        return "M" + f1(p0[0]) + " " + f1(p0[1]) + "A" + r + " " + r + " 0 " + ((a1 - a0) > 180 ? 1 : 0) +
               " 1 " + f1(p1[0]) + " " + f1(p1[1]);
    }

    function buildGauges(el) {
        var ticks = "";
        for (var i = 0; i <= 10; i++) {
            var a = -DIAL_SWEEP / 2 + DIAL_SWEEP * i / 10, p0 = onCircle(60, 58, 44, a),
                p1 = onCircle(60, 58, i % 5 === 0 ? 36 : 40, a);
            ticks += '<line x1="' + f1(p0[0]) + '" y1="' + f1(p0[1]) + '" x2="' + f1(p1[0]) + '" y2="' + f1(p1[1]) + '"/>';
        }
        var lab = [[0, "0"], [0.5, "0,5"], [1, "1 c"]].map(function (t) {
            var p = onCircle(60, 58, 27, -DIAL_SWEEP / 2 + DIAL_SWEEP * t[0]);
            return '<text x="' + f1(p[0]) + '" y="' + f1(p[1] + 3) + '" text-anchor="middle">' + t[1] + "</text>";
        }).join("");
        el.innerHTML =
            '<div class="ck-instr ck-dial"><div class="ck-label">Rychlost</div>' +
            '<svg viewBox="0 0 120 96" aria-hidden="true">' +
            '<path class="ck-dial-track" d="' + dialArc(44, -DIAL_SWEEP / 2, DIAL_SWEEP / 2) + '"/>' +
            '<path class="ck-dial-fill" id="ck-beta-arc" d=""/>' +
            '<g class="ck-dial-ticks">' + ticks + "</g><g class=\"ck-dial-labels\">" + lab + "</g>" +
            '<g id="ck-needle"><line x1="60" y1="58" x2="60" y2="20"/></g><circle cx="60" cy="58" r="4" class="ck-hub"/>' +
            '</svg><div class="ck-value" id="ck-beta">–</div></div>' +

            '<div class="ck-instr"><div class="ck-label">Faktor γ</div>' +
            '<div class="ck-digits" id="ck-gamma">–</div>' +
            '<div class="ck-bar"><span id="ck-gamma-bar"></span></div>' +
            '<div class="ck-sub" id="ck-gamma-sub"></div></div>' +

            '<div class="ck-instr"><div class="ck-label">Doppler</div>' +
            '<div class="ck-row"><span class="ck-chip" id="ck-front-chip"></span><span>vpředu</span><b id="ck-front">–</b></div>' +
            '<div class="ck-row"><span class="ck-chip" id="ck-back-chip"></span><span>vzadu</span><b id="ck-back">–</b></div>' +
            '<div class="ck-sub">hvězda jako Slunce, frekvence světla ×</div></div>' +

            '<div class="ck-instr"><div class="ck-label">Palubní hodiny</div>' +
            '<div class="ck-row"><span>Země</span><b id="ck-earth">–</b></div>' +
            '<div class="ck-row"><span>Loď</span><b id="ck-ship">–</b></div>' +
            '<div class="ck-sub" id="ck-leg"></div></div>' +

            '<div class="ck-instr"><div class="ck-label">Režim letu</div>' +
            '<div class="ck-phase" id="ck-phase">–</div>' +
            '<div class="ck-sub" id="ck-accel"></div></div>';
        el._hmBuilt = true;
    }

    function setText(id, text) {
        var el = document.getElementById(id);
        if (el && el.textContent !== text) { el.textContent = text; }
    }

    /** Plynová páka: poloha podle tahu motorů (0 – 2 g; vyšší tah = páka na dorazu). */
    var THROTTLE_MAX_G = 2;
    function drawThrottle(g) {
        var el = document.getElementById("cockpit-throttle");
        if (!el) { return; }
        if (!el._hmBuilt) {
            var ticks = "";
            for (var i = 0; i <= 4; i++) {
                var y = 82 - i * 17;
                ticks += '<line x1="12" y1="' + y + '" x2="' + (i % 2 ? 18 : 22) + '" y2="' + y + '"/>';
            }
            el.innerHTML = '<svg viewBox="0 0 64 96" aria-hidden="true">' +
                '<rect x="27" y="10" width="10" height="76" rx="5" class="ck-thr-slot"/>' +
                '<g class="ck-thr-ticks">' + ticks + "</g>" +
                '<text x="44" y="16" class="ck-thr-lab">' + THROTTLE_MAX_G + " g</text>" +
                '<text x="44" y="86" class="ck-thr-lab">0</text>' +
                '<g id="ck-thr-handle"><rect x="18" y="-7" width="28" height="14" rx="4" class="ck-thr-grip"/>' +
                '<line x1="22" y1="0" x2="42" y2="0" class="ck-thr-mark"/></g></svg>' +
                '<div class="ck-label">Tah</div><div class="ck-value" id="ck-thr-val">–</div>';
            el._hmBuilt = true;
        }
        var y = 82 - 68 * clamp(g / THROTTLE_MAX_G, 0, 1), h = document.getElementById("ck-thr-handle");
        if (h) { h.setAttribute("transform", "translate(0," + f1(y) + ")"); }
        setText("ck-thr-val", g > 0 ? fmtNumber(g, 2) + " g" : "0 g");
    }

    /** Údaje palubní desky podle aktuálního stavu lodi. */
    function drawCockpit(data, s, sky, rest) {
        var gauges = document.getElementById("cockpit-gauges");
        if (!gauges || !sky) { return; }
        if (!gauges._hmBuilt) { buildGauges(gauges); }
        drawCockpitFrame();

        var beta = clamp(sky.beta, 0, 1), angle = -DIAL_SWEEP / 2 + DIAL_SWEEP * beta;
        var needle = document.getElementById("ck-needle"), arc = document.getElementById("ck-beta-arc");
        if (needle) { needle.setAttribute("transform", "rotate(" + f1(angle) + " 60 58)"); }
        if (arc) { arc.setAttribute("d", beta > 0.001 ? dialArc(44, -DIAL_SWEEP / 2, angle) : ""); }
        setText("ck-beta", fmtNumber(beta, 4) + " c");

        setText("ck-gamma", fmtNumber(sky.gamma, 2));
        var bar = document.getElementById("ck-gamma-bar");
        if (bar) { bar.style.width = (100 * clamp(Math.log10(sky.gamma) / 2, 0, 1)).toFixed(1) + "%"; }
        setText("ck-gamma-sub", "1 den na lodi = " + fmtNumber(sky.gamma, 1) + " dne na Zemi");

        var front = Math.sqrt((1 + beta) / (1 - beta || 1e-9));
        setText("ck-front", "× " + fmtNumber(front, 2));
        setText("ck-back", "× " + fmtNumber(1 / front, 2));
        var fc = document.getElementById("ck-front-chip"), bc = document.getElementById("ck-back-chip");
        if (fc) { fc.style.background = blackbodyColor(SUNLIKE_K * front); }
        if (bc) { bc.style.background = blackbodyColor(SUNLIKE_K / front); }

        setHud("ck-hud-beta", "β " + fmtNumber(beta, 4) + " c");
        setHud("ck-hud-gamma", "γ " + fmtNumber(sky.gamma, 2));
        setHud("ck-hud-phase", (s.phase || "").toUpperCase());
        setHud("ck-hud-time", "T+" + fmtNumber(s.t, 2) + " r · τ+" + fmtNumber(s.tau, 2) + " r");
        setHud("ck-hud-leg", data.legs[s.leg] ? data.legs[s.leg].label.toUpperCase() : "");
        setText("ck-earth", fmtYears(s.t));
        setText("ck-ship", fmtYears(s.tau));
        var leg = data.legs[s.leg];
        setText("ck-leg", leg ? leg.label : "");
        setText("ck-phase", s.phase || "–");
        setText("ck-accel", s.accel > 0 ? "tah " + fmtNumber(s.accel / 9.80665, 2) + " g" : "motory vypnuty");

        drawThrottle(s.accel / 9.80665);

        var sw = document.getElementById("sky-rest");
        if (sw && sw.getAttribute("aria-pressed") !== String(!!rest)) { sw.setAttribute("aria-pressed", String(!!rest)); }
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

    /**
     * Uloží aktuální natočení kamery 3D mapy do gd.layout.
     *
     * Plotly.restyle u 3D scény volá scene.plot() -> setViewport(), které kameru
     * nastaví podle gd.layout.scene.camera. Plotly ale živou kameru ukládá jen
     * při puštění myši, a to do objektu layoutu z doby vzniku scény – po
     * překreslení figury z Dashe (téma, trasa, výběr hvězdy) je to už jiný objekt.
     * Bez této synchronizace by každé tiknutí přehrávání vrátilo pohled zpět
     * a mapu by nešlo za běhu otáčet.
     */
    function keepCamera(gd) {
        var scene = gd._fullLayout && gd._fullLayout.scene && gd._fullLayout.scene._scene;
        if (!scene || !scene.getCamera || !gd.layout) { return; }
        gd.layout.scene = gd.layout.scene || {};
        gd.layout.scene.camera = scene.getCamera();
    }

    function applyToGraphs(data, s, gravity, sky, skyRange, rest) {
        if (!window.Plotly) { return; }
        linkCameras();
        drawGravity(gravity);
        drawSky(sky, skyRange, rest);
        drawCockpit(data, s, sky, rest);
        var map = plotDiv("star-map");
        if (map && map.on && !map._hmKeepCamera) {
            // I po otočení bez přehrávání: nová figura ze serveru (uirevision) převezme tento pohled.
            map._hmKeepCamera = true;
            map.on("plotly_relayout", function () { keepCamera(map); });
        }
        if (map && map.data.length > 1) {
            // Stopa 0 = loď, stopa 1 = uražená dráha (průchozí body + aktuální poloha).
            var tx = [], ty = [], tz = [];
            data.waypoints.forEach(function (p, k) {
                if (data.waypoint_x[k] < s.x) { tx.push(p[0]); ty.push(p[1]); tz.push(p[2]); }
            });
            tx.push(s.px); ty.push(s.py); tz.push(s.pz);
            keepCamera(map);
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
        if (latest) { applyToGraphs(latest.data, latest.state, latest.gravity, latest.sky, latest.skyRange, latest.rest); }
    }

    function requestDraw() {
        if (!framePending) {
            framePending = true;
            window.requestAnimationFrame(drawLatest);
        }
    }

    // ---- průvodce (prohlídka) ----
    /** Zvýrazní část stránky průvodce: obrys + ztmavení okolí, posune ji do zorného pole. */
    function tourHighlight(selector) {
        document.querySelectorAll(".tour-target").forEach(function (el) { el.classList.remove("tour-target"); });
        if (!selector) { return; }
        var el = document.querySelector(selector);
        if (!el) { return; }
        var target = el.closest(".card") || el;
        target.classList.add("tour-target");
        var tall = target.getBoundingClientRect().height > window.innerHeight * 0.7;
        target.scrollIntoView({ behavior: "smooth", block: tall ? "start" : "center" });
    }

    var tourKeysBound = false;

    /** Klávesy během prohlídky: → nebo Enter = další, ← = zpět, Esc = přeskočit. */
    function bindTourKeys() {
        if (tourKeysBound) { return; }
        tourKeysBound = true;
        document.addEventListener("keydown", function (ev) {
            var card = document.getElementById("tour");
            if (!card || !card.classList.contains("tour--show")) { return; }
            var id = { ArrowRight: "tour-next", Enter: "tour-next", ArrowLeft: "tour-back", Escape: "tour-skip" }[ev.key];
            if (id) {
                ev.preventDefault();
                var button = document.getElementById(id);
                if (button && !button.disabled) { button.click(); }
            }
        });
    }

    /** Loď právě dorazila k Eridu (konec letové etapy s cílem 40 Eridani A)? */
    function arrivedAtErid(data, s) {
        var leg = data.legs[s.leg];
        return !!leg && leg.kind === "travel" && leg.destination_id === ERID_ID && s.t >= leg.end_t - 1e-6;
    }

    window.dash_clientside = Object.assign({}, window.dash_clientside, {
        hailmary: {
            /**
             * Synchronizuje vše, co závisí na hodinách mise: polohu lodi na mapě,
             * svislé čáry „teď“, ukazatele a gravitační kompas. Spouští se posuvníkem, novou
             * trajektorií i přepnutím záložky (grafy v nové záložce se teprve
             * vykreslují, proto se úprava zopakuje s malým zpožděním).
             */
            syncClock: function (clock, data, tab, catalog, skyRange, themeMode, restClicks) {
                var nu = window.dash_clientside.no_update;
                if (!data) { return Array(16).fill(nu); }
                var s = stateAt(data.columns, clock || 0);
                var stars = starsFrom(catalog);
                var gravity = gravityAt(stars, s);
                var sky = skyAt(stars, s, data.leg_dirs[s.leg]);
                latest = { data: data, state: s, gravity: gravity, sky: sky, skyRange: skyRange,
                           rest: (restClicks || 0) % 2 === 1 };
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
                    gravityMarkdown(gravity),
                    skyMarkdown(sky),
                    arrivedAtErid(data, s) ? "amaze amaze--show" : "amaze"
                ];
            },

            /** Přepne světlý/tmavý režim (hodnota se uloží do localStorage). */
            toggleTheme: function (nClicks, mode) {
                return mode === "light" ? "dark" : "light";
            },

            /** Nastaví atribut data-theme na <html> (CSS proměnné) a popisek tlačítka. */
            applyTheme: function (mode) {
                document.documentElement.setAttribute("data-theme", mode === "light" ? "light" : "dark");
                return mode === "light" ? "☾ Tmavý režim" : "☀ Světlý režim";
            },

            /** Při první návštěvě (prohlídka ještě neproběhla) se průvodce spustí sám. */
            tourAutoStart: function (seen) {
                return seen ? window.dash_clientside.no_update : 0;
            },

            /** Tlačítka průvodce: Spustit / Další / Zpět / Přeskočit. Vrací [krok, prohlídka hotová]. */
            tourNavigate: function (nStart, nNext, nBack, nSkip, step, steps) {
                var nu = window.dash_clientside.no_update;
                var trig = (window.dash_clientside.callback_context.triggered[0] || {}).prop_id || "";
                if (trig.indexOf("tour-start") === 0) { return [0, nu]; }
                if (step === null || step === undefined) { return [nu, nu]; }
                if (trig.indexOf("tour-skip") === 0) { return [null, true]; }
                if (trig.indexOf("tour-back") === 0) { return [Math.max(step - 1, 0), nu]; }
                if (trig.indexOf("tour-next") === 0) {
                    return step >= steps.length - 1 ? [null, true] : [step + 1, nu];
                }
                return [nu, nu];
            },

            /** Zobrazí krok průvodce: text, postup, přepnutí záložky a zvýraznění části stránky. */
            tourShow: function (step, steps) {
                var nu = window.dash_clientside.no_update;
                bindTourKeys();
                if (step === null || step === undefined || !steps[step]) {
                    tourHighlight(null);
                    return ["tour", "", "", "", "Další ›", true, nu];
                }
                var s = steps[step], last = step === steps.length - 1;
                // Nová záložka se teprve vykreslí – zvýraznění proto s malým zpožděním.
                setTimeout(function () { tourHighlight(s.target); }, s.tab ? 350 : 50);
                return ["tour tour--show", s.title, s.text, "Krok " + (step + 1) + " / " + steps.length,
                        last ? "Fist my bump" : "Další ›", step === 0, s.tab || nu];  // Rockyho pozdrav z knihy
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
