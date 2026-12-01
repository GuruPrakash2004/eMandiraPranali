/* Copied from softpay2030 js/AnalyticsWheel.js (same design); only the caption "All departments shown" is now "All shown". */
/* The wedge wheel of the Analytical Dashboard (headcount by department). A plain JavaScript version of the
   "emotion wheel" React component: each wedge's fill, in the theme colour, reaches as far as its value, springs open on load and
   grows a little under the pointer. Server text only ever goes in as text. */
window.AnalyticsWheel = (function () {
    "use strict";
    const NS = "http://www.w3.org/2000/svg";
    const SIZE = 360, C = SIZE / 2, R_IN = 34, R_OUT = 162, R_FILL = 150, GAP = 2.2, R_LABEL = 112;
    let serial = 0;

    function svg(tag, attrs, parent) {
        const node = document.createElementNS(NS, tag);
        Object.keys(attrs || {}).forEach(k => node.setAttribute(k, attrs[k]));
        if (parent) parent.appendChild(node);
        return node;
    }

    /** A ring sector with rounded corners and an even gap to its neighbours (needs spans under 180 degrees). */
    function sector(rIn, rOut, startDeg, endDeg, halfGap, crIn, crOut) {
        const outer = Math.max(rIn + 2, rOut);
        const a1 = (startDeg - 90) * Math.PI / 180, a2 = (endDeg - 90) * Math.PI / 180, span = a2 - a1;
        const at = (r, a) => [C + r * Math.cos(a), C + r * Math.sin(a)];
        const lean = (v, r) => Math.asin(Math.min(0.99, v / Math.max(r, 0.001)));

        let co = Math.min(crOut, (outer - rIn) * 0.45, outer * span * 0.38);
        let ci = Math.min(crIn, (outer - rIn) * 0.45, rIn * span * 0.35);
        let rco = outer - co, offO = lean(halfGap + co, rco);
        if (offO * 2 >= span) {
            co = Math.max(0.5, (outer * Math.sin(span / 2) - halfGap) / (1 + Math.sin(span / 2)));
            rco = outer - co; offO = lean(halfGap + co, rco);
        }
        let rci = rIn + ci, offI = lean(halfGap + ci, rci);
        if (offI * 2 >= span) {
            ci = Math.max(0.5, (rIn * Math.sin(span / 2) - halfGap) / (1 - Math.sin(span / 2)));
            rci = rIn + ci; offI = lean(halfGap + ci, rci);
        }

        const cO1 = at(rco, a1 + offO), cO2 = at(rco, a2 - offO), cI1 = at(rci, a1 + offI), cI2 = at(rci, a2 - offI);
        const side = (c, r, a, s) => [c[0] + r * Math.sin(a) * s, c[1] - r * Math.cos(a) * s];
        const p = q => q[0].toFixed(2) + " " + q[1].toFixed(2);
        const arc = (r, sweep, to) => "A " + r.toFixed(2) + " " + r.toFixed(2) + " 0 0 " + sweep + " " + p(to);
        return ["M " + p(side(cO1, co, a1, 1)),
            arc(co, 1, at(outer, a1 + offO)),
            arc(outer, 1, at(outer, a2 - offO)),
            arc(co, 1, side(cO2, co, a2, -1)),
            "L " + p(side(cI2, ci, a2, -1)),
            arc(ci, 1, at(rIn, a2 - offI)),
            arc(rIn, 0, at(rIn, a1 + offI)),
            arc(ci, 1, side(cI1, ci, a1, 1)),
            "Z"].join(" ");
    }

    function short(text) { return text.length > 12 ? text.slice(0, 11) + "…" : text; }

    /**
     * points: [{Label, Value, Text}]. options.selected: index of the filtered wedge (or -1);
     * options.canPick(i) and options.pick(i): what a click does.
     */
    function create(points, options) {
        const uid = "anw" + (++serial);
        const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        const max = Math.max(1, ...points.map(p => p.Value));
        const total = points.reduce((t, p) => t + p.Value, 0);
        const step = 360 / points.length;

        const box = document.createElement("div");
        box.className = "an-wheel";
        const root = svg("svg", { viewBox: "0 0 " + SIZE + " " + SIZE, role: "group", "aria-label": "Headcount by department" }, box);
        const defs = svg("defs", {}, root);
        const track = svg("radialGradient", { id: uid + "t", gradientUnits: "userSpaceOnUse", cx: C, cy: C, r: R_OUT }, defs);
        [["0", "an-w-t0"], ["0.6", "an-w-t0"], ["0.86", "an-w-t1"], ["1", "an-w-t2"]].forEach(([o, cls]) => svg("stop", { offset: o, class: cls }, track));
        const blur = svg("filter", { id: uid + "b", x: "-25%", y: "-25%", width: "150%", height: "150%" }, defs);
        svg("feGaussianBlur", { stdDeviation: "3.5" }, blur);

        const readoutValue = document.createElement("b"), readoutName = document.createElement("span");
        const caption = document.createElement("div");
        caption.className = "an-wheel-caption";
        caption.setAttribute("aria-live", "polite");
        caption.append(readoutName);

        let focus = -1;
        const wedges = points.map((point, i) => {
            const start = i * step, end = start + step, mid = (start + step / 2 - 90) * Math.PI / 180;
            const target = R_IN + (point.Value / max) * (R_FILL - R_IN);
            const along = r => [C + r * Math.cos(mid), C + r * Math.sin(mid)];

            const gradient = (suffix, stops) => {
                const g = svg("linearGradient", { id: uid + suffix + i, gradientUnits: "userSpaceOnUse" }, defs);
                stops.forEach(([o, cls]) => svg("stop", { offset: o, class: cls }, g));
                return g;
            };
            const fillGradient = gradient("f", [["0", "an-w-f0"], ["0.4", "an-w-f1"], ["0.72", "an-w-f2"], ["0.9", "an-w-f3"], ["1", "an-w-f4"]]);
            const rimGradient = gradient("r", [["0", "an-w-r0"], ["0.6", "an-w-r1"], ["0.9", "an-w-r2"], ["1", "an-w-r3"]]);
            const clip = svg("clipPath", { id: uid + "c" + i }, defs);
            const clipPath = svg("path", {}, clip);

            const group = svg("g", { class: "an-w", tabindex: "0", role: "button", "aria-label": point.Label + ": " + point.Text }, root);
            svg("title", {}, group).textContent = point.Label + ": " + point.Text;
            const outer = svg("path", { class: "an-w-track", fill: "url(#" + uid + "t)" }, group);
            const inner = svg("g", { "clip-path": "url(#" + uid + "c" + i + ")" }, group);
            const body = svg("path", { fill: "url(#" + uid + "f" + i + ")" }, inner);
            const glow = svg("path", { fill: "none", stroke: "url(#" + uid + "r" + i + ")", "stroke-width": "11", filter: "url(#" + uid + "b)" }, inner);
            const rim = svg("path", { fill: "none", stroke: "url(#" + uid + "r" + i + ")", "stroke-width": "2" }, inner);

            const at = along(R_LABEL);
            const value = svg("text", { x: at[0], y: at[1] - 3, class: "an-w-value" }, group);
            value.textContent = point.Text;
            const name = svg("text", { x: at[0], y: at[1] + 11, class: "an-w-name" }, group);
            name.textContent = short(point.Label);

            const wedge = {
                group: group, radius: still ? target : R_IN + 8, lift: 0, target: target,
                paint() {
                    const reach = Math.min(R_OUT - 3, this.radius + this.lift);
                    const d = sector(R_IN, reach, start, end, GAP / 2, 7, 12);
                    [clipPath, body, glow, rim].forEach(n => n.setAttribute("d", d));
                    outer.setAttribute("d", sector(R_IN, R_OUT + this.lift * 0.8, start, end, GAP / 2, 7, 14));
                    const a = along(R_IN), b = along(Math.max(R_IN + 9, reach));
                    [fillGradient, rimGradient].forEach(g => { g.setAttribute("x1", a[0]); g.setAttribute("y1", a[1]); g.setAttribute("x2", b[0]); g.setAttribute("y2", b[1]); });
                }
            };

            const pickable = options.canPick(i);
            group.classList.toggle("pick", pickable);
            group.setAttribute("aria-pressed", String(options.selected === i));
            const over = on => { focus = on ? i : -1; refresh(); };
            group.addEventListener("mouseenter", () => over(true));
            group.addEventListener("mouseleave", () => over(false));
            group.addEventListener("focus", () => over(true));
            group.addEventListener("blur", () => over(false));
            if (pickable) {
                group.addEventListener("click", () => options.pick(i));
                group.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); options.pick(i); } });
            }
            return wedge;
        });

        const hub = document.createElement("div");
        hub.className = "an-wheel-hub";
        hub.append(readoutValue);
        box.append(hub);

        // a damped spring per wedge for its length and its hover lift
        let frame = 0;
        const born = performance.now();
        const springs = wedges.map(() => ({ v: 0, lv: 0 }));
        function animate() {
            cancelAnimationFrame(frame);
            let last = performance.now();
            const tick = now => {
                const dt = Math.min(0.032, Math.max(0.001, (now - last) / 1000));
                last = now;
                let moving = false;
                wedges.forEach((w, i) => {
                    if (now - born < i * 30) { moving = true; return; }
                    const s = springs[i];
                    const lift = focus === i ? 6 : 0;
                    s.v += ((w.target - w.radius) * 320 - s.v * 25) / 0.75 * dt;
                    w.radius += s.v * dt;
                    s.lv += ((lift - w.lift) * 320 - s.lv * 25) / 0.75 * dt;
                    w.lift += s.lv * dt;
                    if (Math.abs(w.target - w.radius) > 0.05 || Math.abs(s.v) > 0.05 || Math.abs(lift - w.lift) > 0.05 || Math.abs(s.lv) > 0.05) moving = true;
                    else { w.radius = w.target; w.lift = lift; }
                    w.paint();
                });
                if (moving && box.isConnected) frame = requestAnimationFrame(tick);
            };
            frame = requestAnimationFrame(tick);
        }

        function refresh() {
            const shown = focus >= 0 ? focus : options.selected;
            wedges.forEach((w, i) => {
                w.group.classList.toggle("dim", shown >= 0 && shown !== i);
                w.group.classList.toggle("on", shown === i);
            });
            const p = shown >= 0 ? points[shown] : null;
            readoutValue.textContent = p ? p.Text : String(total);
            readoutName.textContent = p ? p.Label + ": " + p.Text + " of " + total : "All shown: " + total;
            if (!still) animate();
        }

        wedges.forEach(w => w.paint());
        refresh();
        box.caption = caption;
        return box;
    }

    return { create: create };
})();
