/* Analytical Dashboard: a port of softpay2030 js/AnalyticsDashboard.js (same design and drawings).
   The module's server (<base>/api/dashboard/screen) builds every figure from the Google Sheet and config/dashboard.json
   and decides what may be seen; this only draws it. Changed from softpay: the filters, breadcrumbs and drill-down are
   generic (dashboard.json filters instead of branch/department/month), there is no person view, and the
   confidential-details box sits above a table with locked (encrypted) columns instead of on a person's record.
   Server text only ever goes in as text. */
(function () {
    "use strict";
    const byId = id => document.getElementById(id);
    const BASE = document.body.dataset.base || "";
    const query = { View: "", Filters: {} };
    let screen = null, sequence = 0;

    function el(tag, cls, text) {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined && text !== null) node.textContent = text;
        return node;
    }
    function add(parent, ...children) { children.forEach(c => { if (c) parent.appendChild(c); }); return parent; }
    function linkButton(text, onClick) {
        const b = el("button", "an-link", text);
        b.type = "button";
        b.addEventListener("click", onClick);
        return b;
    }
    function options(select, list, value) {
        select.textContent = "";
        list.forEach(([v, t]) => { const o = el("option", "", t); o.value = v; add(select, o); });
        select.value = String(value);
    }
    function message(kind, text) { add(byId("anMessages"), el("div", "an-msg " + kind, text)); }

    // ------------------------------------------------------------ loading
    async function load(refresh) {
        const mine = ++sequence;
        byId("anBody").setAttribute("aria-busy", "true");
        byId("anBody").style.opacity = ".55";
        try {
            const response = await fetch(BASE + "/api/dashboard/screen", {
                method: "POST", credentials: "same-origin",
                headers: { "Content-Type": "application/json; charset=utf-8", "X-MD-Request": "1" }, body: JSON.stringify({ query: query, refresh: !!refresh })
            });
            if (response.status === 401) { window.location.reload(); return; }
            if (!response.ok) throw new Error("The server answered " + response.status + ".");
            const result = await response.json();
            if (mine !== sequence) return;      // an older answer
            draw(result);
        } catch (e) {
            if (mine !== sequence) return;
            byId("anMessages").textContent = "";
            message("bad", "The dashboard could not be loaded. " + e.message);
        } finally {
            if (mine === sequence) { byId("anBody").style.opacity = ""; byId("anBody").removeAttribute("aria-busy"); }
        }
    }

    function go(changes) { Object.assign(query, changes); load(false); }
    function openPerson() { }      // softpay's person view is not part of the generic dashboard

    // ------------------------------------------------------------ frame: views, filters, breadcrumbs
    function draw(result) {
        screen = result;
        hideTip();
        lockNow();
        byId("anMessages").textContent = "";
        const body = byId("anBody");
        body.textContent = "";
        (result.Warnings || []).forEach(w => message("warn", w));
        byId("anAsOf").textContent = result.AsOf ? "Data as of " + result.AsOf : "";
        requests().approvals(byId("anApprovals"), !!result.CanApprove);
        if (result.Error_) {
            message("bad", result.Error_);
            byId("anTitle").textContent = "Analytical Dashboard";
            byId("anSub").textContent = "";
            byId("anCrumbs").textContent = "";
            byId("anFilters").hidden = true;
            // keep a way back when only this selection was refused
            if (query.View || Object.keys(query.Filters).length) add(byId("anCrumbs"), linkButton("Back to the start", () => go({ View: "", Filters: {} })));
            return;
        }
        numberStyle = result.NumberStyle || "indian";
        query.View = result.View;
        query.Filters = {};
        result.Filters.forEach(f => { query.Filters[f.Id] = f.Value; });
        byId("anTitle").textContent = result.Title;
        byId("anSub").textContent = result.Subtitle;
        drawViews(result);
        drawFilters(result);
        drawCrumbs(result);
        if (result.Winners && result.Winners.length) add(body, winners(result.Winners));
        if (result.Summary && result.Summary.length) add(body, summary(result.Summary));
        drawTop(body, result);
        drawCharts(body, result.Charts.filter(c => !c.InHero));
        result.Grids.forEach(g => add(body, grid(g)));
        result.Notes.forEach(n => add(body, el("div", "an-note", n)));
        if (result.Requestable && result.Requestable.length) add(body, requests().askPanel(result.Requestable));
        if (!result.Cards.length && !result.Charts.length && !result.Grids.length) add(body, el("div", "an-none", "Nothing to show for this selection."));
    }

    function drawViews(r) {
        const bar = byId("anViews");
        bar.textContent = "";
        r.Views.forEach(v => {
            const b = el("button", "an-tab", v.Name);
            b.type = "button";
            b.setAttribute("role", "tab");
            b.setAttribute("aria-selected", String(v.Key === r.View));
            b.addEventListener("click", () => go({ View: v.Key }));
            add(bar, b);
        });
        bar.hidden = r.Views.length < 2;
    }

    /** One select per filter in dashboard.json ("All ..." first; a month filter lists its months newest first). */
    function drawFilters(r) {
        const holder = byId("anFilterList");
        holder.textContent = "";
        r.Filters.forEach(f => {
            if (!f.Options.length) return;
            const select = el("select", "an-input");
            select.dataset.filter = f.Id;
            const all = f.Type === "month" ? "All months" : "All";
            options(select, [["", all]].concat(f.Options.map(o => [o[0], f.Type === "month" ? monthName(o[0]) : o[1]])), f.Value);
            add(holder, add(el("label"), document.createTextNode(f.Label), select));
        });
        byId("anRefresh").hidden = !r.CanRefresh;
        byId("anFilters").hidden = !holder.childElementCount && !r.CanRefresh;
    }

    function monthName(m) {
        const d = new Date(m + "-01T00:00:00");
        return isNaN(d) ? m : d.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
    }

    // All > each chosen value filter, in the order of dashboard.json; a crumb clears the filters after it
    function drawCrumbs(r) {
        const nav = byId("anCrumbs");
        nav.textContent = "";
        const chosen = r.Filters.filter(f => f.Type === "value" && f.Value);
        if (!chosen.length) return;
        const keepUpTo = n => {
            const filters = Object.assign({}, query.Filters);
            chosen.slice(n).forEach(f => { filters[f.Id] = ""; });
            go({ Filters: filters });
        };
        const parts = [["All", () => keepUpTo(0)]].concat(chosen.map((f, i) => [f.Label + ": " + f.Value, () => keepUpTo(i + 1)]));
        parts.forEach(([text, action], i) => {
            if (i) add(nav, el("span", "", "›"));
            add(nav, i < parts.length - 1 ? linkButton(text, action) : el("span", "", text));
        });
    }

    // ------------------------------------------------------------ avatar tiles
    function hueOf(text) {
        let h = 0;
        for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) % 360;
        return h;
    }
    // A photo, when the screen supplies its address (a point's or card's Photo), sits over the initials; without one the initials stay.
    const noPhoto = new Set();
    function avatar(name, cls, photo) {
        const words = name.replace(/[^\p{L}\p{N} ]/gu, " ").trim().split(/\s+/);
        const node = el("span", "an-avatar" + (cls ? " " + cls : ""), ((words[0] || "?")[0] + (words.length > 1 ? words[words.length - 1][0] : "")).toUpperCase());
        node.style.setProperty("--h", hueOf(name));
        node.setAttribute("aria-hidden", "true");
        if (photo && !noPhoto.has(photo)) {
            const img = el("img");
            img.alt = "";
            img.loading = "lazy";
            img.addEventListener("error", () => { noPhoto.add(photo); img.remove(); });
            img.src = photo;
            node.appendChild(img);
        }
        return node;
    }
    // ------------------------------------------------------------ summary cards, trend panel and wheel
    let chosenCard = "", months = 12, numberStyle = "indian";
    const still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function svg(tag, attrs, parent) {
        const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
        Object.keys(attrs || {}).forEach(k => node.setAttribute(k, attrs[k]));
        if (parent) parent.appendChild(node);
        return node;
    }

    /** A smooth line through [x, y] pairs. The control points are level with their ends, so it never overshoots. */
    function smooth(points) {
        let d = "M" + points[0][0] + "," + points[0][1];
        for (let i = 1; i < points.length; i++) {
            const [x0, y0] = points[i - 1], [x1, y1] = points[i], mid = (x0 + x1) / 2;
            d += " C" + mid + "," + y0 + " " + mid + "," + y1 + " " + x1 + "," + y1;
        }
        return d;
    }
    /** Unbroken runs of shown points: the line stops at a hidden month instead of guessing across it. */
    function runs(points, X, Y) {
        const all = [[]];
        points.forEach((p, i) => { if (p.Hidden) all.push([]); else all[all.length - 1].push([X(i), Y(p.Value)]); });
        return all.filter(r => r.length);
    }

    function gradientFill(root, id) {
        const g = svg("linearGradient", { id: id, x1: 0, y1: 0, x2: 0, y2: 1 }, svg("defs", {}, root));
        svg("stop", { offset: 0, class: "an-fill0" }, g);
        svg("stop", { offset: 1, class: "an-fill1" }, g);
    }

    function sparkline(points, id) {
        const w = 96, h = 34, max = Math.max(0, ...points.map(p => p.Value));
        if (points.length < 2 || !max) return null;
        const root = svg("svg", { width: w, height: h, viewBox: "0 0 " + w + " " + h, class: "an-spark", "aria-hidden": "true" });
        gradientFill(root, id);
        runs(points, i => i / (points.length - 1) * w, v => h - 3 - v / max * (h - 7)).forEach(run => {
            if (run.length < 2) { svg("circle", { cx: run[0][0], cy: run[0][1], r: 1.6, class: "an-dot" }, root); return; }
            const line = smooth(run);
            svg("path", { d: line + " L" + run[run.length - 1][0] + "," + h + " L" + run[0][0] + "," + h + " Z", fill: "url(#" + id + ")" }, root);
            svg("path", { d: line, class: "an-line" }, root);
        });
        return root;
    }

    /** Counts a plain number up from zero. The final text is already in place, so it is right even if no frame runs. */
    function countUp(node, text) {
        const m = /^(\d[\d,]*)(\.\d+)?(%?)$/.exec(text);
        if (!m || still()) return;
        const target = parseFloat((m[1] + (m[2] || "")).replace(/,/g, "")), digits = m[2] ? m[2].length - 1 : 0;
        let start = 0;
        const frame = now => {
            start = start || now;
            const t = Math.min(1, (now - start) / 650), v = target * (1 - Math.pow(1 - t, 3));
            node.textContent = t === 1 ? text : v.toLocaleString(numberStyle === "indian" ? "en-IN" : "en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: m[1].indexOf(",") >= 0 }) + m[3];
            if (t < 1 && node.isConnected) requestAnimationFrame(frame);
        };
        requestAnimationFrame(frame);
    }

    /** Change on the month before, only when the card shows the latest month of its trend and its note does not say. */
    function changeChip(c) {
        const t = c.Trend;
        if (!t || t.length < 2 || /(up|down|no change|same as) /.test(c.Note || "")) return null;
        const last = t[t.length - 1], before = t[t.length - 2];
        if (last.Hidden || before.Hidden || !before.Value || last.Text !== c.Value) return null;
        const percent = (last.Value - before.Value) / Math.abs(before.Value) * 100;
        const arrow = Math.abs(percent) < 0.05 ? "▬" : percent > 0 ? "▲" : "▼";
        return el("div", "chip", arrow + " " + Math.abs(percent).toFixed(1) + "% on " + before.Label);
    }

    function drawTop(body, r) {
        const trends = r.Cards.filter(c => c.Trend && c.Trend.length > 1);
        const first = trends.find(c => c.Label === chosenCard) || trends[0] || null;
        const heroHolder = el("div", "an-heroholder");
        const buttons = [];
        const select = card => {
            buttons.forEach(([b, c]) => b.setAttribute("aria-pressed", String(c === card)));
            heroHolder.textContent = "";
            add(heroHolder, hero(card, r));
        };

        if (r.Cards.length) {
            const row = el("div", "an-cards");
            r.Cards.forEach((c, i) => {
                const linked = trends.indexOf(c) >= 0;
                const card = el(linked ? "button" : "div", "an-card an-in");
                card.style.animationDelay = (i * 40) + "ms";
                const value = el("div", "v", c.Value);
                add(card, el("div", "l", c.Label), value, changeChip(c), el("div", "s", c.Note || " "), linked ? sparkline(c.Trend, "anSpark" + i) : null);
                if (linked) {
                    card.type = "button";
                    card.title = "Show the trend: " + c.TrendTitle;
                    card.addEventListener("click", () => { chosenCard = c.Label; select(c); });
                    buttons.push([card, c]);
                }
                countUp(value, c.Value);
                add(row, card);
            });
            add(body, row);
        }

        const wheel = r.Wheel ? wheelPanel(r) : null;
        if (!first && !wheel) return;
        add(body, add(el("div", "an-top" + (first && wheel ? " two" : "")), first ? heroHolder : null, wheel));
        if (first) select(first);
    }

    function hero(card, r) {
        const panel = el("div", "an-panel an-hero an-in");
        const holder = el("div");
        let asTable = false;
        const toggle = linkButton("Show as table", () => { asTable = !asTable; fill(); });
        const range = el("div", "an-seg");
        range.setAttribute("role", "group");
        range.setAttribute("aria-label", "Months shown");
        const choices = [3, 6, 12];
        const buttons = choices.map(n => {
            const b = el("button", "", n + "M");
            b.type = "button";
            b.addEventListener("click", () => { months = n; fill(); });
            add(range, b);
            return b;
        });
        range.hidden = card.Trend.length <= 3;
        function fill() {
            const points = card.Trend.slice(-months);
            buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(choices[i] === months)));
            toggle.textContent = asTable ? "Show as chart" : "Show as table";
            holder.textContent = "";
            hideTip();
            if (asTable) add(holder, tableOf(["Period", "Value"], [1], points.map(p => [p.Label, p.Text])));
            else add(holder, areaChart(points, card.TrendTitle));
        }
        add(panel, add(el("div", "an-herohead"),
            add(el("div"), el("h3", "", card.TrendTitle), el("div", "an-note", r.Subtitle)),
            add(el("div", "an-herotools"), toggle, range)), holder);
        if (card.Trend.some(p => p.Hidden)) add(panel, el("div", "an-note", "× marks a month hidden to protect individuals."));
        fill();
        return panel;
    }

    /** One series over time: smooth line, soft fill, and a crosshair that follows the pointer or the arrow keys. */
    function areaChart(points, title) {
        const wrap = el("div", "an-areawrap");
        const H = 340, left = 46, right = 14, top = 14, bottom = 26, n = points.length;
        // counts get whole-number gridlines (there is no such thing as 2.5 people)
        const top_ = niceMax(Math.max(0, ...points.map(p => p.High !== undefined ? p.High : p.Value)));
        const max = points.every(p => Number.isInteger(p.Value)) ? Math.ceil(top_ / 4) * 4 : top_;
        let width = 0, at = -1;

        function paint() {
            wrap.textContent = "";
            const inner = Math.max(10, width - left - right), tall = H - top - bottom;
            const X = i => left + (n === 1 ? inner / 2 : i / (n - 1) * inner);
            const Y = v => top + tall - v / max * tall;
            const root = svg("svg", { width: width, height: H, tabindex: 0, role: "img",
                "aria-label": title + ". " + points.map(p => p.Label + " " + p.Text).join(", ") }, wrap);
            gradientFill(root, "anHeroFill");
            [0, 0.25, 0.5, 0.75, 1].forEach((t, i) => {
                svg("line", { x1: left, x2: width - right, y1: Y(t * max), y2: Y(t * max), class: i ? "an-gridline" : "an-baseline" }, root);
                svg("text", { x: left - 8, y: Y(t * max) + 3.5, "text-anchor": "end", class: "an-tick" }, root).textContent = compact(t * max);
            });
            const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(inner / 54))));
            points.forEach((p, i) => {
                if ((n - 1 - i) % every) return;
                svg("text", { x: X(i), y: H - 7, "text-anchor": i === 0 && n > 1 ? "start" : i === n - 1 && n > 1 ? "end" : "middle", class: "an-tick" }, root).textContent = p.Label;
            });
            // forecast points (Forecast: true, with Low and High) are drawn apart: a shaded range and a dashed line
            const firstForecast = points.findIndex(p => p.Forecast);
            const real = firstForecast < 0 ? n - 1 : firstForecast - 1;
            if (firstForecast > 0) {
                const fut = points.slice(real);                       // the last real point, then the forecast
                const xs = fut.map((_, k) => X(real + k));
                const hi = fut.map((p, k) => [xs[k], Y(k ? p.High : p.Value)]);
                const lo = fut.map((p, k) => [xs[k], Y(k ? p.Low : p.Value)]).reverse();
                svg("path", { d: "M" + hi.map(q => q.join(",")).join(" L") + " L" + lo.map(q => q.join(",")).join(" L") + " Z", class: "an-band" }, root);
                svg("path", { d: smooth(fut.map((p, k) => [xs[k], Y(p.Value)])), class: "an-line heavy an-forecast" }, root);
            }
            runs(points.map(p => p.Forecast ? Object.assign({}, p, { Hidden: true }) : p), X, Y).forEach(run => {
                if (run.length < 2) { svg("circle", { cx: run[0][0], cy: run[0][1], r: 3.5, class: "an-dot" }, root); return; }
                const line = smooth(run);
                svg("path", { d: line + " L" + run[run.length - 1][0] + "," + Y(0) + " L" + run[0][0] + "," + Y(0) + " Z", fill: "url(#anHeroFill)", class: "an-fadein" }, root);
                svg("path", { d: line, class: "an-line heavy an-drawn", pathLength: 1 }, root);
            });
            points.forEach((p, i) => { if (p.Hidden) svg("text", { x: X(i), y: Y(0) - 4, "text-anchor": "middle", class: "an-tick" }, root).textContent = "×"; });
            const end = points[real];
            if (!end.Hidden) {
                svg("circle", { cx: X(real), cy: Y(end.Value), r: 4, class: "an-dot an-ping" }, root);
                svg("circle", { cx: X(real), cy: Y(end.Value), r: 4, class: "an-dot" }, root);
            }
            const rule = svg("line", { y1: top, y2: top + tall, class: "an-cross", visibility: "hidden" }, root);
            const mark = svg("circle", { r: 5, class: "an-mark", visibility: "hidden" }, root);

            function point(i) {
                at = Math.max(0, Math.min(n - 1, i));
                const p = points[at];
                rule.setAttribute("x1", X(at)); rule.setAttribute("x2", X(at)); rule.setAttribute("visibility", "visible");
                mark.setAttribute("cx", X(at)); mark.setAttribute("cy", Y(p.Hidden ? 0 : p.Value));
                mark.setAttribute("visibility", p.Hidden ? "hidden" : "visible");
                const box = root.getBoundingClientRect();
                tipAt(p.Label, p.Hidden ? "Hidden to protect individuals" : p.Text, box.left + X(at), box.top + Y(p.Hidden ? 0 : p.Value));
            }
            const clear = () => { at = -1; rule.setAttribute("visibility", "hidden"); mark.setAttribute("visibility", "hidden"); hideTip(); };
            root.addEventListener("pointermove", e => point(Math.round((e.clientX - root.getBoundingClientRect().left - left) / inner * (n - 1))));
            root.addEventListener("pointerleave", clear);
            root.addEventListener("blur", clear);
            root.addEventListener("focus", () => point(n - 1));
            root.addEventListener("keydown", e => {
                if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
                e.preventDefault();
                point(at + (e.key === "ArrowLeft" ? -1 : 1));
            });
        }

        // drawn at its real width, and again when that changes
        const watcher = new ResizeObserver(() => {
            if (!wrap.isConnected) { watcher.disconnect(); return; }
            const w = Math.floor(wrap.clientWidth);
            if (w > 0 && w !== width) { width = w; paint(); }
        });
        watcher.observe(wrap);
        return wrap;
    }

    function wheelPanel(r) {
        const w = r.Wheel;
        const selected = w.Selected ? w.Points.findIndex(p => p.Label === w.Selected) : -1;
        const wheel = window.AnalyticsWheel.create(w.Points, {
            selected: selected,
            canPick: i => !!w.Points[i].Drill,
            pick: i => {
                const d = w.Points[i].Drill;
                if (i === selected) { const f = Object.assign({}, query.Filters); Object.keys(d).forEach(k => { f[k] = ""; }); go({ Filters: f }); }
                else drill(d);
            }
        });
        return add(el("div", "an-panel an-wheelpanel an-in"), el("h3", "", w.Title), el("div", "an-note", w.Note), wheel, wheel.caption,
            el("div", "an-note", selected >= 0 ? "Select the lit wedge again to show them all." : "Select a wedge to show only that one."));
    }

    // ------------------------------------------------------------ content

    // ------------------------------------------------------------ access requests: requests.js
    let requests_ = null;
    function requests() {
        return requests_ || (requests_ = window.AnalyticsRequests.create({ el: el, add: add, linkButton: linkButton, reload: () => load(false) }));
    }

    // ------------------------------------------------------------ confidential details: pin.js
    let pin_ = null;
    function confidential() {
        return pin_ || (pin_ = window.AnalyticsPin.create({ el: el, add: add, linkButton: linkButton }));
    }
    function lockNow() { confidential().lockNow(); }
    /** Charts under their section headings, in the order the headings first appear. */
    function drawCharts(body, charts) {
        const sections = new Map();
        charts.forEach(c => {
            const key = c.Heading || "";
            if (!sections.has(key)) sections.set(key, []);
            sections.get(key).push(c);
        });
        sections.forEach((list, heading) => {
            if (heading) add(body, el("h2", "an-section", heading));
            add(body, add(el("div", "an-charts"), ...list.map(chart)));
        });
    }

    // ------------------------------------------------------------ charts
    function niceMax(v) {
        if (v <= 4) return 4;
        const p = Math.pow(10, Math.floor(Math.log10(v))), m = v / p;
        return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 4 ? 4 : m <= 5 ? 5 : 10) * p;
    }
    function compact(v) {
        const trim = n => String(Math.round(n * 10) / 10);
        if (numberStyle === "international") {
            if (Math.abs(v) >= 1e9) return trim(v / 1e9) + " B";
            if (Math.abs(v) >= 1e6) return trim(v / 1e6) + " M";
            if (Math.abs(v) >= 1e3) return trim(v / 1e3) + " K";
            return trim(v);
        }
        if (v >= 1e7) return trim(v / 1e7) + " Cr";
        if (v >= 1e5) return trim(v / 1e5) + " L";
        if (v >= 1e3) return trim(v / 1e3) + " K";
        return trim(v);
    }
    function number(v) { return Number(v).toLocaleString(numberStyle === "indian" ? "en-IN" : "en-US"); }

    function hover(node, label, value) {
        node.tabIndex = 0;
        node.setAttribute("aria-label", label + ": " + value);
        const show = e => {
            const box = node.getBoundingClientRect();
            tipAt(label, value, e.clientX !== undefined ? e.clientX : box.left + box.width / 2, e.clientY !== undefined ? e.clientY : box.top);
        };
        node.addEventListener("mousemove", show);
        node.addEventListener("focus", () => show({}));
        node.addEventListener("mouseleave", hideTip);
        node.addEventListener("blur", hideTip);
    }
    function hideTip() { byId("anTip").hidden = true; }
    function tipAt(label, value, x, y) {
        const tip = byId("anTip");
        tip.textContent = "";
        add(tip, el("b", "", value), el("span", "", label));
        tip.hidden = false;
        tip.style.left = Math.max(8, Math.min(x + 12, window.innerWidth - tip.offsetWidth - 8)) + "px";
        tip.style.top = Math.max(8, y - tip.offsetHeight - 10) + "px";
    }

    function columns(c) {
        const max = niceMax(Math.max(0, ...c.Points.map(p => p.Value)));
        const area = el("div", "an-area");
        c.Points.forEach(p => {
            const col = el("div", "an-col" + (p.Hidden ? " hid" : ""));
            if (!p.Hidden && p.Value > 0) { const bar = el("i"); bar.style.height = Math.max(1, p.Value / max * 100) + "%"; add(col, bar); }
            hover(col, p.Label, p.Hidden ? "Hidden to protect individuals" : p.Text);
            add(area, col);
        });
        const axis = add(el("div", "an-yaxis"), el("span", "", compact(max)), el("span", "", compact(max / 2)), el("span", "", "0"));
        const labels = add(el("div", "an-xaxis"), ...c.Points.map((p, i) => el("span", "", c.Points.length > 8 && i % 2 !== (c.Points.length - 1) % 2 ? "" : p.Label)));
        return add(el("div", "an-plot"), axis, area, labels);
    }

    /** What a cell sorts by: dates as dates, "12,345" or "4 of 5" as numbers, anything else as text; blanks last. */
    function sortKey(text) {
        const t = text.trim();
        if (!t || t === "-" || /^hidden$/i.test(t)) return null;
        let m = /^(\d{2})-(\d{2})-(\d{4})$/.exec(t);
        if (m) return Date.UTC(+m[3], m[2] - 1, +m[1]);
        if (/^\d{4}-\d{2}-\d{2}$/.test(t)) return Date.parse(t);
        m = /^([A-Z][a-z]{2}) (\d{2})$/.exec(t);
        if (m) { const month = "JanFebMarAprMayJunJulAugSepOctNovDec".indexOf(m[1]); if (month >= 0) return Date.UTC(2000 + +m[2], month / 3, 1); }
        // a leading currency sign (₹, $, € ...) does not make a money figure text
        m = /^[+-]?\d[\d,]*(\.\d+)?(?=$|%| of )/.exec(t.replace(/^([+-]?)[^\d\s+-]{1,3}(?=\d)/, "$1"));
        return m ? parseFloat(m[0].replace(/,/g, "")) : t;
    }
    function compareKeys(a, b, direction) {
        if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1;
        if (typeof a === "number" && typeof b === "number") return (a - b) * direction;
        return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" }) * direction;
    }

    function tableOf(headings, numeric, rows) {
        const head = el("tr");
        const body = el("tbody");
        const items = rows.map(cells => {
            const keys = [];
            const tr = add(el("tr"), ...cells.map((c, i) => {
                const td = el("td", numeric.indexOf(i) >= 0 ? "num" : "");
                if (c instanceof Node) add(td, c); else td.textContent = c;
                keys.push(sortKey(c instanceof Node ? (c.dataset.sort || c.textContent) : String(c)));
                return td;
            }));
            return { tr: tr, keys: keys };
        });
        items.forEach(item => add(body, item.tr));
        let sorted = -1, direction = 1;
        const columns_ = headings.map((h, i) => {
            const th = el("th", numeric.indexOf(i) >= 0 ? "num" : "");
            const button = el("button", "an-sort", h);
            button.type = "button";
            button.addEventListener("click", () => {
                direction = sorted === i ? -direction : (numeric.indexOf(i) >= 0 ? -1 : 1);
                sorted = i;
                items.slice().sort((a, b) => compareKeys(a.keys[i], b.keys[i], direction)).forEach(item => add(body, item.tr));
                columns_.forEach((other, n) => { if (n === i) other.setAttribute("aria-sort", direction > 0 ? "ascending" : "descending"); else other.removeAttribute("aria-sort"); });
            });
            add(th, button);
            add(head, th);
            return th;
        });
        return add(el("div", "an-tablewrap"), add(el("table", "an-table"), add(el("thead"), head), body));
    }

    /** A point can filter the dashboard when it carries a Drill (the filters it sets) that is not already chosen. */
    function canDrill(p) {
        if (!p || !p.Drill || !screen) return false;
        return Object.keys(p.Drill).some(k => (query.Filters[k] || "") !== p.Drill[k]);
    }
    function drill(d) {
        if (!d) return;
        go({ Filters: Object.assign({}, query.Filters, d) });
        window.scrollTo({ top: 0 });
    }

    function legend(names, classes) {
        return add(el("div", "an-legend"), ...names.map((n, i) => add(el("span"), el("i", classes[i]), el("span", "", n))));
    }
    function axisFor(max, min) {
        return add(el("div", "an-yaxis"), el("span", "", compact(max)), el("span", "", compact((max + (min || 0)) / 2)), el("span", "", compact(min || 0)));
    }
    function monthLabels(points) {
        return add(el("div", "an-xaxis"), ...points.map((p, i) => el("span", "", points.length > 8 && i % 2 !== (points.length - 1) % 2 ? "" : p.Label)));
    }

    /** Which series have an amount in any month: the others are left out but keep their colour slot. */
    function usedSeries(c) {
        return c.Series.map((_, i) => i).filter(i => c.Points.some(p => p.Parts && Math.abs(p.Parts[i]) > 0.005));
    }

    /** A tighter top than niceMax, so the small steps of a waterfall are as tall as an axis from zero allows. */
    function closeMax(v) {
        const p = Math.pow(10, Math.floor(Math.log10(v))), m = v / p;
        return ([1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(step => m <= step) || 10) * p;
    }

    function waterfall(c) {
        // each step starts where the one before ended; totals start from zero
        let level = 0;
        const bars_ = c.Points.map(p => {
            const from = p.Move === "total" ? 0 : level;
            const to = p.Move === "total" ? p.Value : level + p.Value;
            level = to;
            return { p: p, low: Math.min(from, to), high: Math.max(from, to) };
        });
        const max = closeMax(Math.max(1, ...bars_.map(x => x.high)));
        const area = el("div", "an-area an-water");
        bars_.forEach(x => {
            const col = el("div", "an-col an-float");
            const piece = el("i", x.p.Move === "up" ? "an-up" : x.p.Move === "down" ? "an-down" : "an-total");
            piece.style.bottom = (x.low / max * 100) + "%";
            piece.style.height = Math.max(0.6, (x.high - x.low) / max * 100) + "%";
            hover(col, x.p.Label, x.p.Text);
            add(col, piece);
            add(area, col);
        });
        const labels = add(el("div", "an-xaxis an-wrapx"), ...c.Points.map(p => add(el("span"), el("b", "", p.Text), el("em", "", p.Label))));
        return add(el("div"), legend(["Total", "Added", "Taken away"], ["an-total", "an-up", "an-down"]),
            add(el("div", "an-plot"), axisFor(max), area, labels));
    }

    function asRows(c) {
        if (c.Kind === "stacked") {
            const used = usedSeries(c);
            return tableOf(["Period"].concat(used.map(i => c.Series[i]), ["Total"]), used.map((_, n) => n + 1).concat([used.length + 1]),
                c.Points.map(p => [p.Label].concat(used.map(i => p.Hidden ? "hidden" : p.PartTexts ? p.PartTexts[i] : "0"), [p.Hidden ? "hidden" : p.Text])));
        }
        if (c.Style === "checks") return tableOf(["Group", "To check", "Payslips"], [1, 2], c.Points.map(p => [p.Label, p.Text, String(p.Of_)]));
        const first = c.Style === "bands" ? "Band" : c.Style === "quality" ? "Detail" : c.Kind === "columns" || c.Kind === "line" ? "Period" : c.Kind === "waterfall" ? "Step" : "Group";
        return tableOf([first, "Value"], [1], c.Points.map(p => [p.Label, p.Text]));
    }

    // most drawings live in js/AnalyticsLooks.js
    let looks_ = null;
    function looks() {
        return looks_ || (looks_ = window.AnalyticsLooks.create({
            el: el, add: add, svg: svg, hover: hover, hideTip: hideTip, linkButton: linkButton, canDrill: canDrill, drill: drill,
            compact: compact, number: number, tableOf: tableOf, avatar: avatar, usedSeries: usedSeries
        }));
    }

    // every chart has a table of the same numbers (the department board already names and counts every tile)
    function chart(c) {
        const holder = el("div");
        let asTable = false;
        const toggle = linkButton("Show as table", () => { asTable = !asTable; fill(); });
        function fill() {
            holder.textContent = "";
            hideTip();
            toggle.textContent = asTable ? "Show as chart" : "Show as table";
            if (c.Kind === "heat") add(holder, looks().draw(c));
            else if (!c.Points.length) add(holder, el("div", "an-none", "No data for this selection."));
            else if (asTable) add(holder, asRows(c));
            else if (c.Kind === "line") add(holder, areaChart(c.Points, c.Title));
            else add(holder, looks().draw(c) || { columns: columns, waterfall: waterfall }[c.Kind](c));
        }
        fill();
        const wide = c.Wide || c.Kind === "heat" || c.Kind === "waterfall" || c.Kind === "line" || c.Style === "checks" || c.Style === "quality";
        return add(el("div", "an-panel an-in" + (wide ? " an-wide" : "")),
            add(el("h3"), el("span", "", c.Title), c.Kind === "heat" ? null : toggle), holder,
            c.Note ? el("div", "an-note", c.Note) : null);
    }

    /** A short list of plain sentences at the top of a screen (Summary), "What stands out". */
    function summary(sentences) {
        const list = el("ul", "an-summarylist");
        sentences.forEach(s => add(list, el("li", "", s)));
        return add(el("div", "an-panel an-summary an-in"), el("h3", "", "What stands out"), list);
    }

    /**
     * Top three of anything (Winners: Kind, Period, Rank 1-3, Name, Code, Designation, Department, Score, Achievements, Note, Photo):
     * a frosted folder that opens onto three printed cards, each with a photo, medal, score ring and ticked reasons.
     */
    const ORDINAL = ["", "1st", "2nd", "3rd"];
    function winners(list) {
        const kinds = [];
        list.forEach(w => { let g = kinds.find(k => k.kind === w.Kind); if (!g) kinds.push(g = { kind: w.Kind, period: w.Period, items: [] }); g.items.push(w); });
        const wrap = el("div", "an-folders");
        kinds.forEach(g => add(wrap, folder(g)));
        return wrap;
    }
    function folder(g) {
        let open = true;
        const prints = g.items.map(w => {
            const pct = Math.max(0, Math.min(100, parseFloat(w.Score) || 0));
            const medal = el("span", "an-medal", String(w.Rank));
            medal.title = (ORDINAL[w.Rank] || "") + " place";
            const ring = el("div", "an-pring");
            ring.style.setProperty("--pct", pct);
            add(ring, el("b", "", String(Math.round(pct))), el("small", "", "/ 100"));
            const photo = add(el("div", "an-pphotowrap"), add(el("div", "an-pphoto"), avatar(w.Name, "print", w.Photo), el("span", "an-pshade"), medal), ring);
            const cap = add(el("div", "an-pcap"), el("span", "an-pname", w.Name), el("span", "an-pcode", ORDINAL[w.Rank] || ("No. " + w.Rank)),
                el("span", "an-pdet", [w.Designation, w.Department].filter(Boolean).join(" \u00b7 ")));
            const facts = el("ul", "an-pfacts");
            (w.Achievements || []).slice(0, 3).forEach(t => add(facts, el("li", "", t)));
            const card = add(el("div", "an-print"), add(el("div", "an-pin"), photo, cap, add(el("div", "an-pscore"), el("b", "", String(w.Kind || "").replace("Employee of the ", "")), el("span", "", w.Code || "")), facts));
            card.classList.add("rk" + Math.min(3, w.Rank));
            return card;
        });
        const row = add(el("div", "an-prints"), ...prints);
        const cover = add(el("div", "an-fcover"), el("div", "an-fsheen"),
            add(el("div", "an-fhead"), el("h3", "", g.kind), el("p", "", g.period), el("p", "", "Top " + g.items.length)),
            el("div", "an-fclip"));
        const back = add(el("div", "an-fback"), add(el("div", "an-fbacklabel"), el("b", "", g.kind), document.createTextNode(g.period || "")));
        const fold = add(el("div", "an-fshell"), back, cover, el("div", "an-fspine"));
        const hint = el("button", "an-fhint");
        hint.type = "button";
        const stage = add(el("div", "an-folder open"), el("div", "an-fglow"), fold, row);
        const note = g.items[0] && g.items[0].Note ? el("div", "an-fnote", g.items[0].Note) : null;
        function place() {
            // closed: every print shrinks to fit inside the folder, under the cover, centred on it
            const f = fold.getBoundingClientRect();
            prints.forEach((c, i) => {
                c.style.setProperty("--dx", "0px"); c.style.setProperty("--dy", "0px"); c.style.setProperty("--s", "1");
                const r = c.getBoundingClientRect();
                if (!r.width || !r.height || !f.width) return;
                const k = Math.min((f.width * 0.78) / r.width, (f.height * 0.82) / r.height);
                c.style.setProperty("--s", k.toFixed(3));
                c.style.setProperty("--dx", (f.left + f.width * 0.535 - (r.left + r.width / 2) + (i - 1) * 3).toFixed(1) + "px");
                c.style.setProperty("--dy", (f.top + f.height / 2 - (r.top + r.height / 2) + (i - 1) * 4).toFixed(1) + "px");
                c.style.setProperty("--r", [-2.2, 1.4, -0.8][i % 3] + "deg");
            });
        }
        function sync() {
            stage.classList.toggle("open", open);
            hint.textContent = "";
            add(hint, el("i"), document.createTextNode(open ? "Close file" : "Open file"));
            hint.setAttribute("aria-expanded", String(open));
        }
        function toggle() { open = !open; sync(); }
        hint.addEventListener("click", toggle);
        fold.addEventListener("click", toggle);
        sync();
        const box = add(el("section", "an-ffile"), stage, hint);
        if (note) add(box, note);
        requestAnimationFrame(() => { place(); requestAnimationFrame(place); });
        let t = 0;
        window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(place, 120); });
        return box;
    }

    /** A table; when it has locked (encrypted) columns, the confidential-details box above it unlocks them with a PIN. */
    function grid(g) {
        const holder = el("div");
        const show = shown => {
            hideTip();
            holder.textContent = "";
            const data = shown || g;
            add(holder, data.Rows.length ? looks().table(data, openPerson) : el("div", "an-none", "No records."));
        };
        show(null);
        const SHOWN = 5;
        const more = g.Rows.length > SHOWN ? linkButton("Show all " + g.Rows.length, () => {
            // hiding is done in CSS, so sorting a column and unlocking columns keep working
            const open = holder.classList.toggle("an-collapsed") === false;
            more.textContent = open ? "Show fewer" : "Show all " + g.Rows.length;
        }) : null;
        if (more) { holder.classList.add("an-collapsed"); more.classList.add("an-showall"); }
        const locked = g.Confidential && g.Confidential.length;
        const vault = locked && g.CanUnlock
            ? confidential().box(g.Confidential, { key: g.Key, query: () => ({ View: query.View, Filters: query.Filters }), show: show })
            : null;
        return add(el("div", "an-block"), vault,
            add(el("div", "an-panel an-block"), el("h3", "", g.Title), holder, more,
                locked && !g.CanUnlock ? el("div", "an-note", g.Confidential.join(", ") + " stay locked: confidential details need extra access.") : null,
                g.Note ? el("div", "an-note", g.Note) : null));
    }

    // ------------------------------------------------------------ filters
    byId("anFilterList").addEventListener("change", e => {
        const id = e.target.dataset.filter;
        if (!id) return;
        go({ Filters: Object.assign({}, query.Filters, { [id]: e.target.value }) });
    });
    byId("anRefresh").addEventListener("click", () => load(true));
    window.addEventListener("scroll", hideTip, true);

    load(false);
})();
