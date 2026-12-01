/* Port of softpay2030 js/AnalyticsRequests.js (same design). Access requests on the Analytical Dashboard
   (<base>/api/requests/...): asking for temporary access to something the dashboard held back (names and details in a
   tab, or confidential details), and deciding other people's requests for the approvers. The server checks every
   rule; this only draws. Server text only ever goes in as text. */
window.AnalyticsRequests = (function () {
    "use strict";

    function create(kit) {
        const el = kit.el, add = kit.add, linkButton = kit.linkButton;

        const BASE = document.body.dataset.base || "";
        async function call(method, args) {
            const response = await fetch(BASE + "/api/requests/" + method.toLowerCase(), {
                method: "POST", credentials: "same-origin", cache: "no-store",
                headers: { "Content-Type": "application/json; charset=utf-8", "X-MD-Request": "1" }, body: JSON.stringify(args || {})
            });
            if (response.status === 401) { window.location.reload(); throw new Error("Your session has ended."); }
            if (!response.ok) throw new Error("The server answered " + response.status + ".");
            return await response.json();
        }

        function button(text, primary, onClick) {
            const b = el("button", "an-btn" + (primary ? " primary" : ""), text);
            b.type = "button";
            b.addEventListener("click", onClick);
            return b;
        }
        function textBox(label, max) {
            const input = el("input", "an-input no-lock");
            input.type = "text"; input.maxLength = max; input.autocomplete = "off";
            input.setAttribute("aria-label", label);
            return input;
        }
        function pick(options) {
            const s = el("select", "an-input no-lock");
            options.forEach(([v, t]) => { const o = el("option", "", t); o.value = v; add(s, o); });
            return s;
        }
        // Enter presses the button
        const onEnter = (input, action) => input.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); action(); } });
        const status = () => { const n = el("div", "an-pinmsg"); n.setAttribute("role", "status"); return n; };
        const line = (title, small) => add(el("div", "grow"), el("span", "", title), el("small", "", small));
        const STATES = { PENDING: "○ Waiting", APPROVED: "✓ Approved", REJECTED: "✕ Rejected" };

        /** Below a screen where something was held back: what may be asked for, and what this user has asked before. */
        function askPanel(choices) {
            const panel = el("div", "an-panel an-block");
            const what = pick(choices.map(c => [c.Value, c.Label]));
            const hours = pick([[1, "1 hour"], [4, "4 hours"], [8, "8 hours"], [24, "1 day"], [72, "3 days"]]);
            hours.value = "4";
            const why = textBox("Why you need it", 500);
            why.placeholder = "Why you need it (do not type account or ID numbers)";
            const message = status(), mine = el("ul", "an-reqlist");
            const send = button("Request access", true, () => submit());
            async function submit() {
                if (send.disabled) return;
                send.disabled = true; message.textContent = "Sending...";
                try {
                    const r = await call("Ask", { permission: what.value, reason: why.value, hours: parseInt(hours.value, 10) });
                    message.textContent = r.Message;
                    if (r.Ok) { why.value = ""; loadMine(); }
                } catch (e) { message.textContent = e.message; }
                send.disabled = false;
            }
            onEnter(why, submit);
            async function loadMine() {
                try {
                    const r = await call("Mine");
                    mine.textContent = "";
                    r.Items.forEach(i => add(mine, add(el("li"), line(i.PermissionName + " for " + i.Hours + (i.Hours === 1 ? " hour" : " hours"), "Asked " + i.RequestedOn + ": " + i.Reason),
                        el("span", "an-pill", STATES[i.Status] || i.Status))));
                    if (r.Items.some(i => i.Status === "APPROVED")) {
                        add(mine, add(el("li"), line("Approved access ends by itself.", "Reload the dashboard to use it."), linkButton("Reload", kit.reload)));
                    }
                } catch (e) { message.textContent = e.message; }
            }
            const wrap = (label, control, cls) => add(el("label", cls || ""), el("span", "", label), control);
            add(panel, el("h3", "", "Need more access?"),
                add(el("div", "an-askform"), wrap("Access", what), wrap("For", hours), wrap("Reason", why, "grow"), send),
                message, mine, el("div", "an-note", "Someone with the approval permission decides. You cannot approve your own request."));
            loadMine();
            return panel;
        }

        // ------------------------------------------------------------ approvers
        let open = false;

        async function approvals(holder, may) {
            holder.hidden = !may;
            if (!may) { holder.textContent = ""; open = false; return; }
            let items = [], problem = "";
            try {
                const r = await call("Pending");
                items = r.Items; problem = r.Error_;
            } catch (e) { problem = e.message; }
            holder.textContent = "";
            holder.className = "an-approvals";
            const list = el("div", "an-panel an-block");
            list.hidden = !open;
            const toggle = button("Access requests waiting for you (" + items.length + ")", false, () => {
                open = !open; list.hidden = !open; toggle.setAttribute("aria-expanded", String(open));
            });
            toggle.setAttribute("aria-expanded", String(open));
            const message = status();
            const rows = el("ul", "an-reqlist");
            items.forEach(i => {
                const note = textBox("Note for " + i.Requester, 500);
                note.placeholder = "Note (optional)";
                const decide = async approve => {
                    buttons.forEach(b => b.disabled = true);
                    try {
                        const r = await call("Decide", { requestId: i.RequestID, approve: approve, note: note.value });
                        if (r.Ok) { await approvals(holder, true); return; }
                        message.textContent = r.Message;
                    } catch (e) { message.textContent = e.message; }
                    buttons.forEach(b => b.disabled = false);
                };
                const buttons = [button("Approve", true, () => decide(true)), button("Reject", false, () => decide(false))];
                onEnter(note, () => { });
                add(rows, add(el("li"), line(i.Requester + " asks: " + i.PermissionName,
                    "For " + i.Hours + (i.Hours === 1 ? " hour" : " hours") + ". Asked " + i.RequestedOn + ": " + i.Reason), note, ...buttons));
            });
            add(list, el("h3", "", "Access requests"), items.length ? rows : el("div", "an-none", problem || "Nothing is waiting for you."), message);
            add(holder, toggle, list);
        }

        return { askPanel: askPanel, approvals: approvals };
    }

    return { create: create };
})();
