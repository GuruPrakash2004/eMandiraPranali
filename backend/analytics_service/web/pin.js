/* Port of softpay2030 js/AnalyticsPin.js (same design: the glass PIN cells and the vault box).
   The "Confidential details" box above a table with encrypted columns: the viewer's own PIN unlocks them. The server
   checks the PIN and sends the values only in that answer (<base>/api/confidential/reveal); this file shows them in
   the table for the allowed time and then puts the locked table back.
   Changed from softpay: there is no shared starting PIN (the first time, the user creates their own), changing a PIN
   needs the current PIN instead of the login password (the module has none), and the values go into the table. */
window.AnalyticsPin = (function () {
    "use strict";
    const LENGTH = 4;       // PinStore.Length on the server

    function create(kit) {
        const el = kit.el, add = kit.add, linkButton = kit.linkButton;
        let relock = null;      // locks the open box again
        function lockNow() { if (relock) relock(); }

        const BASE = document.body.dataset.base || "";
        const ROUTES = { GetStatus: "/api/pin/status", SetPin: "/api/pin/set", Reveal: "/api/confidential/reveal" };
        async function call(method, args) {
            const response = await fetch(BASE + ROUTES[method], {
                method: "POST", credentials: "same-origin", cache: "no-store",
                headers: { "Content-Type": "application/json; charset=utf-8", "X-MD-Request": "1" }, body: JSON.stringify(args || {})
            });
            if (response.status === 401) { window.location.reload(); throw new Error("Your session has ended."); }
            if (!response.ok) throw new Error("The server answered " + response.status + ".");
            return await response.json();
        }

        function icon(kind) {
            const node = document.createElementNS("http://www.w3.org/2000/svg", "svg");
            node.setAttribute("viewBox", "0 0 24 24");
            node.setAttribute("aria-hidden", "true");
            node.setAttribute("class", "an-lockicon");
            const shackle = kind === "open" ? "M7 11V7a5 5 0 0 1 9.9-1" : "M7 11V7a5 5 0 0 1 10 0v4";
            ["M5 11h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", shackle].forEach(d => {
                const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
                path.setAttribute("d", d);
                node.appendChild(path);
            });
            return node;
        }

        function glassButton(text, primary, onClick) {
            const b = el("button", "an-gbtn" + (primary ? " primary" : ""), text);
            b.type = "button";
            if (onClick) b.addEventListener("click", onClick);
            return b;
        }
        // Enter must press the box's button, never post the WebForms page back
        const onEnter = (inputs, action) => inputs.forEach(i => i.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); action(); } }));

        /**
         * One real password box lies invisibly over the glass cells, so typing, pasting, the phone's number pad and
         * screen readers work as usual. The cells show only dots; a lens glides to the cell being typed in.
         */
        function cells(label, autocomplete, onComplete) {
            const input = el("input", "an-otpinput no-lock");
            input.type = "password";
            input.inputMode = "numeric";
            input.autocomplete = autocomplete;
            input.maxLength = LENGTH;
            input.spellcheck = false;
            input.setAttribute("aria-label", label);

            const row = el("div", "an-otprow");
            row.setAttribute("aria-hidden", "true");
            const boxes = [];
            for (let i = 0; i < LENGTH; i++) boxes.push(add(row, el("span", "an-glass an-cell")).lastChild);
            const lens = el("span", "an-lens");
            lens.hidden = true;
            add(row, lens);
            const otp = add(el("div", "an-otp"), row, input);

            let shown = 0, focused = false;
            function paint() {
                const count = input.value.length;
                const active = focused && otp.dataset.status !== "success" ? Math.min(count, LENGTH - 1) : -1;
                boxes.forEach((box, i) => {
                    box.classList.toggle("active", i === active);
                    const wanted = i < count ? "dot" : i === active ? "caret" : "";
                    if (box.dataset.shows !== wanted) {
                        box.dataset.shows = wanted;
                        box.textContent = "";
                        if (wanted) add(box, el("i", wanted === "dot" ? "an-pindot" : "an-caret"));
                    }
                });
                lens.hidden = active < 0;
                if (active >= 0) lens.style.setProperty("--at", active);
                shown = count;
            }
            function status(value) {
                if (value) otp.dataset.status = value; else delete otp.dataset.status;
                if (value === "error") { otp.classList.remove("shake"); void otp.offsetWidth; otp.classList.add("shake"); }
                paint();
            }
            // the caret always sits at the end: the cells fill from left to right
            const toEnd = () => input.setSelectionRange(input.value.length, input.value.length);
            input.addEventListener("input", () => {
                const digits = input.value.replace(/[^0-9]/g, "").slice(0, LENGTH);
                if (digits !== input.value) input.value = digits;
                const filled = digits.length === LENGTH && shown !== LENGTH;
                if (otp.dataset.status) status(""); else paint();
                if (filled && onComplete) onComplete();
            });
            input.addEventListener("focus", () => { focused = true; toEnd(); paint(); });
            input.addEventListener("blur", () => { focused = false; paint(); });
            input.addEventListener("click", toEnd);
            input.addEventListener("keyup", toEnd);
            paint();
            return {
                node: otp, input: input, status: status, focus: () => input.focus(),
                clear: () => { input.value = ""; paint(); }
            };
        }

        function labelled(text, control) {
            return add(el("div", "an-otpfield"), el("span", "an-otplabel", text), control);
        }

        /** names: the locked columns. table: { key, query: () => the dashboard's query, show: grid or null }. */
        function box(names, table) {
            const panel = el("div", "an-panel an-vault");
            const badge = el("span", "an-glass an-badge");
            const state = el("span", "an-vaultstate");
            const content = el("div");
            add(panel, add(el("div", "an-vaulthead"), badge, add(el("div"), el("h3", "", "Confidential details"), state)), content);

            function head(open, text) {
                badge.textContent = "";
                add(badge, icon(open ? "open" : "shut"));
                state.textContent = text;
                panel.classList.toggle("open", open);
            }
            const tiles = items => add(el("dl", "an-vaultgrid"), ...items.map(([label, value, masked]) =>
                add(el("div", "an-glass an-vaulttile" + (String(value).length > 24 ? " long" : "")),
                    el("dt", "", label), el("dd", masked ? "an-masked" : "", value))));
            const note = text => el("div", "an-note", text);
            const status = () => { const n = el("div", "an-pinmsg"); n.setAttribute("role", "status"); return n; };

            function locked(text) {
                relock = null;
                content.textContent = "";
                head(false, "Locked · " + names.length + (names.length === 1 ? " field" : " fields"));
                const open = glassButton("Unlock with my PIN", true, async () => {
                    open.disabled = true;
                    try {
                        const s = await call("GetStatus");
                        if (!s.Ok) { locked(s.Message); return; }
                        if (s.LockedMinutes) { locked("Too many wrong attempts. Try again in " + s.LockedMinutes + " minutes."); return; }
                        if (s.HasPin) askPin(); else createPin(false);
                    } catch (e) { locked(e.message); }
                });
                add(content, tiles(names.map(n => [n, "••••", true])),
                    add(el("div", "an-vaultfoot"), open, note(text || "Only you can unlock these columns, with your own PIN.")));
            }

            function askPin() {
                content.textContent = "";
                head(false, "Enter your PIN");
                const message_ = status();
                let busy = false;
                const pin = cells("Your " + LENGTH + "-digit PIN", "off", () => submit());
                const ok = glassButton("Show details", true, () => submit());
                async function submit() {
                    if (busy) return;
                    const typed = pin.input.value;
                    if (typed.length < LENGTH) { message_.textContent = "Type all " + LENGTH + " digits."; pin.focus(); return; }
                    busy = true; ok.disabled = true; pin.input.readOnly = true; message_.textContent = "Checking...";
                    try {
                        const r = await call("Reveal", { query: table.query(), key: table.key, pin: typed });
                        if (r.Ok) {
                            pin.status("success");
                            message_.textContent = "";
                            // a moment to see the cells turn green; nothing is shown if the screen has changed meanwhile
                            await new Promise(done => setTimeout(done, 450));
                            pin.clear();
                            if (panel.isConnected) revealed(r);
                            return;
                        }
                        message_.textContent = r.Message;
                    } catch (e) { message_.textContent = e.message; }
                    pin.clear();
                    pin.status("error");
                    busy = false; ok.disabled = false; pin.input.readOnly = false;
                    pin.focus();
                }
                onEnter([pin.input], submit);
                add(content, add(el("div", "an-pinstage"), pin.node, message_,
                    add(el("div", "an-pinrow"), ok, linkButton("Change PIN", () => createPin(true)), linkButton("Cancel", () => locked())),
                    note("Forgot your PIN? Ask the administrator to reset it, then create a new one.")));
                pin.focus();
            }

            function createPin(changing) {
                content.textContent = "";
                head(false, changing ? "Change your PIN" : "Create your PIN");
                const second = cells("The new PIN again", "new-password");
                const first = cells("New " + LENGTH + "-digit PIN", "new-password", () => second.focus());
                const current = changing ? cells("Your current PIN", "current-password", () => first.focus()) : null;
                const message_ = status();
                const ok = glassButton(changing ? "Change PIN" : "Create PIN", true, () => submit());
                async function submit() {
                    if (ok.disabled) return;
                    ok.disabled = true; message_.textContent = "Saving...";
                    try {
                        const r = await call("SetPin", { current: current ? current.input.value : "", pin: first.input.value, confirm: second.input.value });
                        if (r.Ok) { askPin(); return; }
                        message_.textContent = r.Message;
                        [current, first, second].forEach(c => { if (c) { c.clear(); c.status("error"); } });
                        (current || first).focus();
                    } catch (e) { message_.textContent = e.message; }
                    ok.disabled = false;
                }
                onEnter([current, first, second].filter(Boolean).map(c => c.input), submit);
                add(content, add(el("div", "an-pinstage"),
                    note(changing ? "Enter your current PIN and choose a new one."
                        : "First time: create your own " + LENGTH + "-digit PIN. Nobody else can see or use it."),
                    current ? labelled("Your current PIN", current.node) : null,
                    labelled("New " + LENGTH + "-digit PIN", first.node),
                    labelled("The new PIN again", second.node),
                    message_, add(el("div", "an-pinrow"), ok, linkButton("Cancel", () => locked()))));
                (current || first).focus();
            }

            function revealed(r) {
                content.textContent = "";
                head(true, "Unlocked");
                const left = el("span", "an-note");
                const now = glassButton("Lock now", false);
                // a clock time, not a tick count: browsers slow timers down in background tabs
                const until = Date.now() + r.Seconds * 1000;
                let timer = 0;
                const tick = () => {
                    const s = Math.max(0, Math.round((until - Date.now()) / 1000));
                    if (!s) { stop(); locked("Locked again."); return; }
                    left.textContent = "Locks in " + Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2);
                };
                const stop = () => { clearInterval(timer); document.removeEventListener("visibilitychange", tick); content.textContent = ""; relock = null; table.show(null); };
                now.addEventListener("click", () => { stop(); locked(); });
                table.show(r.Grid);
                add(content, note("The table below shows " + names.join(", ") + " until it locks again."), add(el("div", "an-vaultfoot"), now, left));
                timer = setInterval(tick, 1000);
                document.addEventListener("visibilitychange", tick);
                relock = stop;
                tick();
            }

            locked();
            return panel;
        }

        return { box: box, lockNow: lockNow };
    }

    return { create: create };
})();
