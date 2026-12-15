/* The module's Settings page: a port of softpay2030 js/RestrictionSettings.js (same design), with its Connection and
   Access log tabs (<base>/api/settings/..., <base>/api/audit). Who may see what is set in config/dashboard.json
   ("access"), so softpay's Roles, Users, Permissions, Sensitive and Preview tabs are not here.
   Server text only ever goes in as text. */
(function () {
    "use strict";
    const TABS = [["connection", "Connection"], ["log", "Access log"]];
    const byId = id => document.getElementById(id);
    let data = null, current = "connection";

    const BASE = document.body.dataset.base || "";
    // softpay's method names, so the rest of the script stays as it was
    const ROUTES = { GetAll: "/api/settings/get", SaveConnection: "/api/settings/save", TestConnection: "/api/settings/test",
                     CreateEncryptionKey: "/api/settings/create-key", GetLog: "/api/audit" };
    async function call(method, args) {
        const response = await fetch(BASE + ROUTES[method], {
            method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/json; charset=utf-8", "X-MD-Request": "1" }, body: JSON.stringify(args || {})
        });
        if (response.status === 401) { window.location.reload(); throw new Error("Your session has ended."); }
        if (!response.ok) throw new Error("The server answered " + response.status + ".");
        return await response.json();
    }

    // ------------------------------------------------------------ helpers
    function el(tag, cls, text) {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined && text !== null) node.textContent = text;
        return node;
    }
    function add(parent, ...children) { children.forEach(c => { if (c) parent.appendChild(c); }); return parent; }
    function button(text, cls, onClick) {
        const b = el("button", "rs-btn " + (cls || ""), text);
        b.type = "button";
        b.addEventListener("click", onClick);
        return b;
    }
    // text that copies itself to the clipboard when clicked, with a short "Copied" note
    function copyable(text) {
        const wrap = el("div", "rs-copy-row");
        const b = el("button", "rs-email rs-copy no-lock", text);
        b.type = "button";
        b.title = "Click to copy";
        const note = el("span", "rs-copied");
        note.setAttribute("aria-live", "polite");
        let timer;
        b.addEventListener("click", async () => {
            let ok = false;
            try {
                if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); ok = true; }
            } catch (e) { /* fall back below */ }
            if (!ok) {
                // older browsers and plain http pages
                const t = el("textarea");
                t.value = text;
                t.setAttribute("readonly", "");
                t.style.position = "fixed"; t.style.opacity = "0";
                document.body.appendChild(t);
                t.select();
                try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
                t.remove();
            }
            note.textContent = ok ? "Copied" : "Couldn't copy. Select the text and press Ctrl+C.";
            note.classList.toggle("bad", !ok);
            clearTimeout(timer);
            timer = setTimeout(() => { note.textContent = ""; }, 2000);
        });
        return add(wrap, b, note);
    }
    // "no-lock": softpay.Master locks inputs on view-only pages; this page does its own check on the server
    function input(type, cls, value) {
        const i = el("input", "no-lock " + (cls || ""));
        i.type = type;
        if (value !== undefined) i.value = value;
        return i;
    }
    function select(options, value) {
        const s = el("select", "rs-input no-lock");
        options.forEach(([v, t]) => { const o = el("option", "", t); o.value = v; add(s, o); });
        s.value = String(value);
        return s;
    }
    function check(text, checked) {
        const box = input("checkbox");
        box.checked = !!checked;
        const label = add(el("label", "rs-check"), box, el("span", "", text));
        return { label, box };
    }
    function table(headings, rows) {
        const head = el("tr");
        headings.forEach(h => add(head, el("th", "nw", h)));
        const body = el("tbody");
        rows.forEach(cells => add(body, add(el("tr"), ...cells.map(c => add(el("td"), c instanceof Node ? c : el("span", "", c))))));
        return add(el("div", "rs-tablewrap"), add(el("table", "rs-table"), add(el("thead"), head), body));
    }
    function say(kind, text) {
        const m = byId("rsMsg");
        m.className = "rs-msg " + kind;
        m.textContent = text;
        m.hidden = !text;
        if (text && kind) m.scrollIntoView({ block: "nearest" });
    }

    /** Runs a change, shows the answer and reloads the settings when it worked. */
    async function change(method, args, buttonNode) {
        if (buttonNode) buttonNode.disabled = true;
        say("", "Working...");
        try {
            const r = await call(method, args);
            if (r.Ok) await load();
            say(r.Ok ? "ok" : "bad", r.Message);
        } catch (e) { say("bad", e.message); }
        if (buttonNode) buttonNode.disabled = false;
    }

    // ------------------------------------------------------------ Connection
    const sheetUrl = id => "https://docs.google.com/spreadsheets/d/" + id + "/edit";

    /** The same reading of a pasted link as SheetSettings.ParseSheet on the server, which has the last word. */
    function parseSheet(pasted) {
        const text = String(pasted || "").trim().replace(/^[<"']+|[>"']+$/g, "").trim();
        if (!text) return { id: "" };
        if (/\/spreadsheets\/d\/e\//i.test(text)) return { error: "That is a \"Publish to web\" link. Use the link from the sheet's address bar or its Share button." };
        let id = text;
        if (text.indexOf("/") >= 0) {
            const link = /(?:^|\/\/)docs\.google\.com\/(?:a\/[^/]+\/)?spreadsheets\/(?:u\/\d+\/)?d\/([A-Za-z0-9_-]+)/i.exec(text)
                || /(?:^|\/\/)drive\.google\.com\/(?:u\/\d+\/)?open\?(?:[^#]*&)?id=([A-Za-z0-9_-]+)/i.exec(text);
            if (!link) return { error: "That is not a Google Sheet link. It should start with https://docs.google.com/spreadsheets/d/" };
            id = link[1];
        }
        return /^[A-Za-z0-9_-]{20,200}$/.test(id) ? { id: id } : { error: "That is not a Google Sheet link or ID." };
    }

    function connection(panel) {
        const s = data.Sheet;
        const sheet = input("text", "rs-input wide", s.SpreadsheetId ? sheetUrl(s.SpreadsheetId) : "");
        sheet.id = "rsSheet"; sheet.autocomplete = "off"; sheet.spellcheck = false;
        sheet.placeholder = "Paste the sheet's link, or its ID";
        const sheetLabel = el("label", "rs-label", "Google Sheet link or ID"); sheetLabel.htmlFor = "rsSheet";
        const found = el("div", "rs-sheetinfo"); found.setAttribute("aria-live", "polite");
        function describe() {
            const read = parseSheet(sheet.value);
            found.textContent = "";
            found.className = "rs-sheetinfo" + (read.error ? " bad" : "");
            sheet.setAttribute("aria-invalid", String(!!read.error));
            if (read.error) { found.textContent = read.error; return read; }
            if (!read.id) { found.textContent = s.SpreadsheetId ? "Saving an empty box disconnects the sheet." : ""; return read; }
            const open = el("a", "", "Open sheet");
            open.href = sheetUrl(read.id); open.target = "_blank"; open.rel = "noopener noreferrer";
            add(found, el("span", "", "Sheet ID:"), el("code", "", read.id), open);
            if (read.id !== s.SpreadsheetId) {
                add(found, el("div", "changed", "New sheet, not saved yet. Share it with the account below as Editor and keep General access " +
                    "\"Restricted\". Press Test connection, then Save. After saving, run Transfer Data to Google Sheets to fill it."));
            }
            return read;
        }
        sheet.addEventListener("input", describe);
        sheet.addEventListener("keydown", e => { if (e.key === "Enter") e.preventDefault(); });
        const encrypt = check("Encrypt the sensitive columns in the sheet (recommended)", s.Encrypt);
        const warn = el("div", "rs-warn", "Off: bank and identity numbers are readable by anyone who can open the sheet.");
        warn.hidden = s.Encrypt;
        encrypt.box.addEventListener("change", () => warn.hidden = encrypt.box.checked);
        const cache = input("number", "rs-input num", data.CacheMinutes);
        cache.min = 1; cache.max = 1440; cache.id = "rsCache";
        const cacheLabel = el("label", "rs-label", "Minutes the dashboard keeps data before reading the sheet again"); cacheLabel.htmlFor = "rsCache";

        // the header row colour of every tab in the sheet (a module setting; softpay's is fixed)
        const colour = input("color", "rs-input num", data.HeaderColor);
        colour.id = "rsColour";
        const colourLabel = el("label", "rs-label", "Header row colour in the sheet"); colourLabel.htmlFor = "rsColour";

        // the daily automatic transfer (the dashboard and its recommendations stay current without anyone pressing a button)
        const daily = input("time", "rs-input num", data.DailyAt || "");
        daily.id = "rsDaily";
        const dailyLabel = el("label", "rs-label", "Transfer to the sheet automatically every day at (empty = off)"); dailyLabel.htmlFor = "rsDaily";
        const m = data.Model || {};
        const learned = el("p", "rs-note", m.trained_at
            ? "Forecast and recommendations were last learned on " + m.trained_at.replace("T", " ") + " from " + m.rows + " rows (" + m.first_month + " to " + m.last_month + ")." +
              (m.backtest ? " Back-test: about " + m.backtest.mape + "% off on the last " + m.backtest.months + " months." : "")
            : "Forecast and recommendations are learned when the dashboard is opened after a transfer. Press Refresh on the dashboard to learn again.");

        add(panel, el("h3", "", "Google Sheet of " + data.Database),
            el("p", "rs-note", "Used by Transfer Data to Google Sheets. Use a separate sheet for each application or company, and keep its sharing \"Restricted\"."),
            sheetLabel, sheet, found, el("div", "rs-row"), encrypt.label, warn, cacheLabel, cache, colourLabel, colour, dailyLabel, daily, learned);
        describe();
        if (s.ServiceAccountEmail) {
            add(panel, el("div", "rs-label", "Share the sheet with this account as Editor"), copyable(s.ServiceAccountEmail));
        }
        if (s.Problems.length) add(panel, add(el("ul", "rs-problems"), ...s.Problems.map(p => el("li", "", p))));
        const save = button("Save", "primary", () => change("SaveConnection", { sheet: sheet.value, encrypt: encrypt.box.checked, cacheMinutes: parseInt(cache.value, 10) || 0, headerColor: colour.value, dailyAt: daily.value }, save));
        // tests what is in the box and leaves the screen as it is, so an unsaved link is not lost
        const test = button("Test connection", "", async () => {
            const read = describe();
            if (read.error) { say("bad", read.error); return; }
            test.disabled = true;
            say("", "Working...");
            try {
                const r = await call("TestConnection", { sheet: sheet.value });
                say(r.Ok ? "ok" : "bad", r.Message);
            } catch (e) { say("bad", e.message); }
            test.disabled = false;
        });
        const key = s.CanCreateKey ? button("Create encryption key", "", () => change("CreateEncryptionKey", {}, key)) : null;
        add(panel, add(el("div", "rs-row"), save, test, key));
        add(panel, el("p", "rs-note", "Test connection checks the sheet in the box, even before it is saved. Where the key files are kept is set in config/settings.toml on the server."));
    }

    // ------------------------------------------------------------ Access log
    function accessLog(panel) {
        add(panel, el("h3", "", "Latest 200 entries"), el("p", "rs-note", "Settings changes, transfers, PIN activity, confidential details shown, access requests and decisions."));
        const search = input("search", "rs-input wide");
        search.placeholder = "Search these entries (name, action, details)"; search.setAttribute("aria-label", "Search the access log");
        search.addEventListener("input", () => {
            const q = search.value.trim().toLowerCase();
            holder.querySelectorAll("tbody tr").forEach(tr => tr.hidden = q !== "" && tr.textContent.toLowerCase().indexOf(q) < 0);
        });
        const holder = el("div", "", "Loading...");
        add(panel, search, el("div", "rs-row"), holder);
        call("GetLog").then(r => {
            holder.textContent = "";
            add(holder, r.Items.length ? table(["When", "Who (user ID)", "What", "Details"],
                r.Items.map(x => [x.At, x.User + " (" + x.UserId + ")", x.Action, x.Detail])) : el("p", "rs-note", "Nothing logged yet."));
        }).catch(e => holder.textContent = e.message);
    }

    // ------------------------------------------------------------ tabs
    const VIEWS = { connection, log: accessLog };

    function draw() {
        const tabs = byId("rsTabs");
        tabs.textContent = "";
        TABS.forEach(([key, title]) => {
            const b = el("button", "rs-tab", title);
            b.type = "button";
            b.setAttribute("role", "tab");
            b.setAttribute("aria-selected", String(key === current));
            b.addEventListener("click", () => { current = key; history.replaceState(null, "", "#" + key); say("", ""); draw(); });
            add(tabs, b);
        });
        const panel = byId("rsPanel");
        panel.textContent = "";
        VIEWS[current](panel);
    }

    async function load() {
        const result = await call("GetAll");
        if (result.Error_) { byId("rsPanel").textContent = ""; say("bad", result.Error_); return; }
        data = result;
        byId("rsDb").textContent = data.Database;
        draw();
    }

    const wanted = location.hash.slice(1);
    if (VIEWS.hasOwnProperty(wanted)) current = wanted;
    load().catch(e => say("bad", e.message));
})();
