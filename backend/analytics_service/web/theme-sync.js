/* Follows the e-Mandira Pranali light / dark choice. Both apps are served from one address, so the module can read the
   choice Mantine keeps in localStorage ("light", "dark" or "auto") and react when it changes in another tab or in the
   e-Mandira page that holds this one. With no choice saved, the theme the server rendered stays. */
(function () {
    var KEY = "mantine-color-scheme-value", root = document.documentElement;
    function apply() {
        var v = null;
        try { v = localStorage.getItem(KEY); } catch (e) { /* storage blocked: keep the server's choice */ }
        if (v === "auto") v = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
        if (v === "light" || v === "dark") root.setAttribute("data-theme", v);
    }
    apply();
    window.addEventListener("storage", function (e) { if (e.key === KEY) apply(); });
})();
