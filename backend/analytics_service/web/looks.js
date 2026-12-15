/* Port of softpay2030 js/AnalyticsLooks.js (same design). Only change: a click filters through the point's "Drill"
   (the filters it sets, from dashboard.json) instead of softpay's branch and department ids.

   Chart and table drawings of the Analytical Dashboard in the style of the "creator dashboard" component: a ring with
   its legend, gradient tracks, a make-up ring with month history, a status card for payslip checks, progress rings for
   record completeness and a tile board for branch by department. It draws only what the server sent. Server text only
   ever goes in as text. Helpers come in as "kit" from AnalyticsDashboard.js. */
window.AnalyticsLooks = (function () {
    "use strict";
    const MAX_SLICES = 6;

    function create(kit) {
        const el = kit.el, add = kit.add, svg = kit.svg;
        const HIDDEN = "Hidden to protect individuals";

        const percent = share => share <= 0 ? "0%" : share < 0.01 ? "<1%" : Math.round(share * 100) + "%";

        function tiles(list) {
            if (!list || !list.length) return null;
            const row = el("div", "an-tiles");
            row.style.setProperty("--n", list.length);
            list.forEach(t => add(row, add(el("div", "an-tile"), el("span", "l", t.Label), el("b", "", t.Value), el("span", "s", t.Note))));
            return row;
        }

        /** A name that filters the dashboard when clicked, or plain text. */
        function groupName(label, point) {
            if (!point || !kit.canDrill(point)) {
                const plain = el("span", "name", label);
                plain.title = label;
                return plain;
            }
            const button = kit.linkButton(label, () => kit.drill(point.Drill));
            button.className = "an-link name";
            button.title = "Show only " + label;
            return button;
        }

        /**
         * A ring with a legend. slices: [{label, value, text, cls, extra, point}]. Hovering a slice or its legend row
         * lights it and puts its share in the middle.
         */
        function ring(slices, total, middle, middleSmall) {
            const R = 52, around = 2 * Math.PI * R;
            const box = el("div", "an-ring");
            const art = el("div", "an-ringart");
            const root = svg("svg", { viewBox: "0 0 140 140", "aria-hidden": "true" }, art);
            svg("circle", { cx: 70, cy: 70, r: R, class: "an-ringtrack" }, root);
            const big = el("b", "", middle), small = el("span", "", middleSmall);
            add(art, add(el("div", "an-ringmid"), add(el("div"), big, small)));
            const list = el("div", "an-ringlist");
            const arcs = [], rows = [];

            function light(i) {
                arcs.forEach((a, n) => { if (a) { a.classList.toggle("on", n === i); a.classList.toggle("off", i >= 0 && n !== i); } });
                rows.forEach((r, n) => r.classList.toggle("on", n === i));
                big.textContent = i < 0 ? middle : percent(slices[i].value / total);
                small.textContent = i < 0 ? middleSmall : slices[i].label;
            }

            let before = 0;
            slices.forEach((s, i) => {
                const share = total > 0 ? s.value / total : 0;
                let arc = null;
                if (share > 0) {
                    // the 2px gap between slices is the card showing through
                    const length = Math.max(1, share * around - (share < 0.999 ? 2 : 0));
                    arc = svg("circle", { cx: 70, cy: 70, r: R, class: "an-arc " + s.cls, "stroke-dasharray": length + " " + around, "stroke-dashoffset": -before * around, transform: "rotate(-90 70 70)" }, root);
                    arc.addEventListener("pointerenter", () => light(i));
                    arc.addEventListener("pointerleave", () => light(-1));
                    if (s.point && kit.canDrill(s.point)) { arc.classList.add("pick"); arc.addEventListener("click", () => kit.drill(s.point.Drill)); }
                }
                arcs.push(arc);
                before += share;

                const row = el("div", "an-ringrow");
                row.tabIndex = 0;
                row.setAttribute("aria-label", s.label + ": " + s.text + ", " + percent(share));
                add(row, el("i", s.cls), groupName(s.label, s.point), el("span", "amount", s.text), el("span", "share", percent(share)), s.extra ? el("span", "extra", s.extra) : null);
                row.addEventListener("pointerenter", () => light(i));
                row.addEventListener("pointerleave", () => light(-1));
                row.addEventListener("focusin", () => light(i));
                row.addEventListener("focusout", () => light(-1));
                rows.push(row);
                add(list, row);
            });
            return add(box, art, list);
        }

        /** A total split between branches or departments, as a ring. Only when every slice may be shown. */
        function share(c) {
            if (c.Points.length < 2 || c.Points.some(p => p.Hidden || p.Value < 0)) return tracks(c);
            const total = c.Points.reduce((t, p) => t + p.Value, 0);
            if (total <= 0) return tracks(c);
            const own = c.Points.length > MAX_SLICES ? MAX_SLICES - 1 : c.Points.length;
            const slices = c.Points.slice(0, own).map((p, i) => ({
                label: p.Label, value: p.Value, text: p.Text, point: p,
                cls: "an-s" + i
            }));
            if (c.Points.length > own) {
                const rest = c.Points.slice(own).reduce((t, p) => t + p.Value, 0);
                slices.push({ label: "Other (" + (c.Points.length - own) + ")", value: rest, text: kit.number(Math.round(rest)), cls: "an-sx" });
            }
            return ring(slices, total, c.Unit ? kit.number(total) : kit.compact(total), c.Unit || "total");
        }

        /** One gradient track per group: name and figure above it. */
        function tracks(c) {
            const max = Math.max(1, ...c.Points.map(p => p.Value));
            const wrap = el("div", "an-tracks");
            c.Points.forEach((p, i) => {
                const track = el("div", "an-track" + (p.Hidden ? " hid" : ""));
                if (!p.Hidden) {
                    const fill = el("i");
                    fill.style.width = Math.max(p.Value > 0 ? 2 : 0, p.Value / max * 100) + "%";
                    fill.style.opacity = String(Math.max(0.55, 1 - i * 0.09));
                    fill.style.animationDelay = (i * 60) + "ms";
                    add(track, fill);
                }
                kit.hover(track, p.Label, p.Hidden ? HIDDEN : p.Text);
                if (!p.Hidden && kit.canDrill(p)) {
                    track.classList.add("drill");
                    track.addEventListener("click", () => kit.drill(p.Drill));
                }
                add(wrap, add(el("div"),
                    add(el("div", "an-trackhead"), groupName(p.Label, p.Hidden ? null : p), el("b", p.Hidden ? "hid" : "", p.Text)),
                    track));
            });
            return wrap;
        }

        /** People in each pay band: rounded columns with their count, then three small figures. */
        function bands(c) {
            const max = Math.max(1, ...c.Points.map(p => p.Value));
            const all = c.Points.reduce((t, p) => t + p.Value, 0);
            const row = el("div", "an-bands");
            c.Points.forEach((p, i) => {
                const column = el("div", "an-band" + (p.Value === max ? " top" : ""));
                const stem = el("i");
                stem.style.height = (p.Value / max * 100) + "%";
                stem.style.animationDelay = (i * 60) + "ms";
                kit.hover(column, p.Label, p.Text + " (" + percent(all ? p.Value / all : 0) + ")");
                add(row, add(column, el("b", "", p.Text), add(el("div", "stem"), stem), el("span", "", p.Label)));
            });
            return add(el("div"), row, tiles(c.Tiles));
        }

        /** Earnings or deductions: a ring for one month, with each part's change, and a split bar for every month. */
        function makeUp(c) {
            const months = c.Points.map((p, i) => ({ p: p, at: i })).filter(m => m.p.Hidden || (m.p.Parts && m.p.Value > 0.005));
            const open = months.filter(m => !m.p.Hidden);
            const holder = el("div");
            if (!open.length) return add(holder, el("div", "an-none", months.length ? "Every month is hidden to protect individuals." : "No data for this selection."));
            const used = kit.usedSeries(c);
            let chosen = open[open.length - 1];

            function paint() {
                holder.textContent = "";
                kit.hideTip();
                const now = chosen.p;
                // the month just before; no comparison across a gap or a hidden month
                const earlier = chosen.at > 0 ? c.Points[chosen.at - 1] : null;
                const comparable = earlier && !earlier.Hidden && earlier.Parts && earlier.Value > 0.005;
                const slices = used.filter(i => now.Parts[i] > 0.005 || (comparable && earlier.Parts[i] > 0.005)).map(i => {
                    let change = "";
                    if (comparable) {
                        const was = earlier.Parts[i];
                        const moved = was > 0.005 ? (now.Parts[i] - was) / was * 100 : null;
                        change = moved === null ? "new in " + now.Label : Math.abs(moved) < 0.05 ? "same as " + earlier.Label
                            : (moved > 0 ? "▲ " : "▼ ") + Math.abs(moved).toFixed(1) + "% on " + earlier.Label;
                    }
                    return { label: c.Series[i], value: Math.max(0, now.Parts[i]), text: now.PartTexts[i], cls: "an-s" + i, extra: change };
                });

                const picker = el("div", "an-seg");
                picker.setAttribute("role", "group");
                picker.setAttribute("aria-label", "Month shown in the ring");
                open.slice(-4).forEach(m => {
                    const b = el("button", "", m.p.Label);
                    b.type = "button";
                    b.setAttribute("aria-pressed", String(m === chosen));
                    b.addEventListener("click", () => { chosen = m; paint(); });
                    add(picker, b);
                });
                if (open.length > 1) add(holder, add(el("div", "an-pickrow"), picker));
                add(holder, ring(slices, now.Value, kit.compact(now.Value), now.Label));

                const biggest = Math.max(1, ...open.map(m => m.p.Value));
                add(holder, el("div", "an-caps", "Month by month"));
                const history = el("div", "an-history");
                months.slice().reverse().forEach(m => {
                    const line = el(m.p.Hidden ? "div" : "button", "an-past" + (m === chosen ? " on" : ""));
                    const bar = el("span", "an-split");
                    if (!m.p.Hidden) {
                        line.type = "button";
                        line.addEventListener("click", () => { chosen = m; paint(); });
                        bar.style.width = (m.p.Value / biggest * 100) + "%";
                        used.forEach(i => {
                            if (m.p.Parts[i] <= 0.005) return;
                            const piece = el("i", "an-s" + i);
                            piece.style.flexGrow = m.p.Parts[i];
                            kit.hover(piece, m.p.Label + ", " + c.Series[i], m.p.PartTexts[i] + " of " + m.p.Text);
                            piece.removeAttribute("tabindex");          // the row is the keyboard stop
                            add(bar, piece);
                        });
                    }
                    add(history, add(line, el("span", "when", m.p.Label), add(el("span", "an-splitbox"), m.p.Hidden ? null : bar), el("b", "", m.p.Hidden ? "hidden" : m.p.Text)));
                });
                add(holder, history);
            }
            paint();
            return holder;
        }

        /** Payslips that do not add up, as a status card: the headline, how many are right, and each group. */
        function checks(c) {
            const wrong = c.Points.reduce((t, p) => t + p.Value, 0);
            const right = Math.max(0, c.Total - wrong);
            const rightShare = c.Total ? right / c.Total : 0;

            const summary = el("div", "an-checksum");
            const meter = el("div", "an-meter");
            const fill = el("i");
            fill.style.width = (rightShare * 100) + "%";
            add(meter, fill);
            meter.setAttribute("role", "img");
            meter.setAttribute("aria-label", right + " of " + c.Total + " payslips add up");
            add(summary,
                add(el("div", "an-figure"), el("b", "", String(wrong)), el("span", "", "of " + c.Total + " payslips need checking")),
                meter,
                add(el("div", "an-meterfoot"), el("span", "", right + " add up"), el("span", "", percent(rightShare))),
                tiles(c.Tiles));

            const groups = el("div", "an-checkgroups");
            add(groups, el("div", "an-caps", "Where they are"));
            c.Points.forEach((p, i) => {
                const bar = el("span", "an-checkbar");
                const part = el("i");
                part.style.width = (p.Of_ ? p.Value / p.Of_ * 100 : 0) + "%";
                part.style.animationDelay = (i * 60) + "ms";
                add(bar, part);
                kit.hover(bar, p.Label, p.Text + " of " + p.Of_ + " payslips need checking");
                add(groups, add(el("div", "an-checkrow"), groupName(p.Label, p), bar, add(el("span", "count"), el("b", "", p.Text), el("em", "", " of " + p.Of_))));
            });
            return add(el("div", "an-checks"), summary, groups);
        }

        /** A ring that is filled to a share, with the figure in its middle. */
        function gauge(share_, size, text) {
            const box = el("span", "an-gauge" + (size > 60 ? " big" : ""));
            const r = 17, around = 2 * Math.PI * r;
            const root = svg("svg", { viewBox: "0 0 42 42", width: size, height: size, "aria-hidden": "true" }, box);
            svg("circle", { cx: 21, cy: 21, r: r, class: "an-gaugetrack" }, root);
            if (share_ > 0) {
                const arc = svg("circle", { cx: 21, cy: 21, r: r, class: "an-gaugefill", "stroke-dasharray": around, "stroke-dashoffset": around * (1 - Math.min(1, share_)), transform: "rotate(-90 21 21)" }, root);
                arc.style.setProperty("--around", around);
            }
            return add(box, el("b", "", text));
        }

        /** How complete employee records are: one overall ring, then a ring for every detail, the weakest first. */
        function quality(c) {
            const people = c.Points.length ? c.Points[0].Of_ : 0;
            const filled = p => Math.round(p.Value / 100 * people);
            const done = c.Points.reduce((t, p) => t + filled(p), 0), wanted = people * c.Points.length;
            const state = v => v >= 80 ? ["good", "✓ Good"] : v >= 50 ? ["part", "◐ Partly filled"] : ["poor", "! Mostly missing"];
            const weakest = c.Points.reduce((m, p) => p.Value < m.Value ? p : m, c.Points[0]);

            const summary = el("div", "an-qsummary");
            add(summary,
                gauge(wanted ? done / wanted : 0, 112, percent(wanted ? done / wanted : 0)),
                add(el("div", "an-qwords"), el("b", "", "Records filled in"),
                    el("span", "", kit.number(done) + " of " + kit.number(wanted) + " details, in " + kit.number(people) + " records")),
                tiles([
                    { Label: "Good", Value: String(c.Points.filter(p => p.Value >= 80).length), Note: "80% or more" },
                    { Label: "Mostly missing", Value: String(c.Points.filter(p => p.Value < 50).length), Note: "under 50%" },
                    { Label: "Weakest", Value: weakest.Label, Note: weakest.Text + " filled in" }]));

            const grid_ = el("div", "an-qgrid");
            c.Points.forEach((p, i) => {
                const have = filled(p), missing = people - have, kind = state(p.Value);
                const card = el("div", "an-qcard an-in");
                card.style.animationDelay = (i * 40) + "ms";
                add(grid_, add(card,
                    gauge(p.Value / 100, 56, p.Text),
                    add(el("div", "an-qtext"), el("b", "", p.Label),
                        el("span", "", missing ? missing + " missing · " + have + " filled" : "all " + have + " filled"),
                        el("em", "an-state " + kind[0], kind[1]))));
            });
            return add(el("div"), summary, grid_);
        }

        /** Branch by department: a block per branch, a tile per department with people, stronger colour for more. */
        function board(c) {
            const most = Math.max(1, ...c.HeatRows.flatMap(r => r.Cells.map(x => x.Value)));
            const wrap = el("div", "an-board");
            c.HeatRows.forEach(row => {
                const there = row.Cells.map((cell, i) => ({ cell: cell, name: c.HeatColumns[i] })).filter(x => x.cell.Value > 0).sort((a, b) => b.cell.Value - a.cell.Value);
                const total = there.reduce((t, x) => t + x.cell.Value, 0);
                const grid_ = el("div", "an-boardgrid");
                there.forEach((x, i) => {
                    const share_ = x.cell.Value / total;
                    const tile = el("button", "an-dtile an-in");
                    tile.type = "button";
                    tile.style.setProperty("--heat", Math.round(6 + 30 * x.cell.Value / most) + "%");
                    tile.style.animationDelay = (i * 35) + "ms";
                    tile.title = "Show only " + x.name + " in " + row.Label;
                    if (!x.cell.Drill) tile.disabled = true;
                    const bar = el("i");
                    bar.style.width = Math.max(3, share_ * 100) + "%";
                    add(tile, el("span", "name", x.name), add(el("span", "figures"), el("b", "", String(x.cell.Value)), el("em", "", percent(share_))), add(el("span", "bar"), bar));
                    tile.addEventListener("click", () => kit.drill(x.cell.Drill));
                    add(grid_, tile);
                });
                add(wrap, add(el("section"),
                    add(el("div", "an-boardhead"), el("b", "", row.Label), el("span", "", kit.number(total) + " · " + there.length + " " + (there.length === 1 ? c.AcrossOne : c.AcrossMany))),
                    grid_));
            });
            return wrap;
        }

        /** The drawing for a chart, or null to leave it to the standard one (columns and the waterfall). */
        function draw(c) {
            if (c.Kind === "heat") return board(c);
            if (c.Style === "quality") return quality(c);
            if (c.Style === "checks") return checks(c);
            if (c.Style === "bands") return bands(c);
            if (c.Style === "share") return share(c);
            if (c.Kind === "stacked") return makeUp(c);
            if (c.Kind === "bars") return tracks(c);
            return null;
        }

        /** The tables: code under the name, a bar beside net pay, pills for "authorised" and for gaps. */
        function table(g, openPerson) {
            const nameAt = g.Columns.indexOf("Name"), codeAt = g.Columns.indexOf("Code");
            const netAt = g.Columns.indexOf("Net pay"), signedAt = g.Columns.indexOf("Difference"), flagAt = g.Columns.indexOf("Authorised");
            const number = text => parseFloat(String(text).replace(/,/g, "")) || 0;
            const most = netAt < 0 ? 0 : Math.max(1, ...g.Rows.map(r => number(r[netAt])));
            const merge = nameAt >= 0 && codeAt >= 0;
            const keep = g.Columns.map((_, i) => i).filter(i => !(merge && i === codeAt));

            const rows = g.Rows.map((r, n) => keep.map(i => {
                const text = r[i];
                if (i === nameAt && merge) {
                    const person = g.EmpIds[n] ? kit.linkButton(text, () => openPerson(g.EmpIds[n])) : el("b", "", text);
                    const cell = add(el("span", "an-who"), kit.avatar(text), add(el("span", "two"), person, el("small", "", r[codeAt])));
                    cell.dataset.sort = text;
                    return cell;
                }
                if (i === netAt) {
                    const bar = el("i");
                    bar.style.width = Math.max(0, number(text) / most * 100) + "%";
                    return add(el("span", "an-netcell"), add(el("span", "an-mini"), bar), el("span", "", text));
                }
                if (i === flagAt) return el("span", "an-pill " + (text === "Yes" ? "yes" : "no"), text === "Yes" ? "✓ Yes" : "○ No");
                if (i === signedAt) return el("span", "an-pill gap", (number(text) > 0 ? "+" : "") + text);
                return text;
            }));
            const headings = keep.map(i => merge && i === nameAt ? "Employee" : g.Columns[i]);
            const numeric = keep.map((i, n) => g.Numeric.indexOf(i) >= 0 ? n : -1).filter(n => n >= 0);
            return kit.tableOf(headings, numeric, rows);
        }

        return { draw: draw, table: table };
    }

    return { create: create };
})();
