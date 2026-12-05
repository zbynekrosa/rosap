"use strict";

(() => {
    const media = window.matchMedia(
        "(max-width: 700px)"
    );

    let pending = null;
    let currentUrl = location.href;

    const device = () =>
        media.matches ? "mobile" : "desktop";

    function normalizeLinks() {
        document.querySelectorAll('a[href^="?"]')
            .forEach(link => {
                const url = new URL(
                    link.getAttribute("href"),
                    location.href
                );
                url.searchParams.set(
                    "device", device()
                );
                link.href = url.href;
            });
    }

    async function navigate(url, historyMode) {

        if (window.ROSAPOrder &&
            !(await window.ROSAPOrder.leave())) {
            history.replaceState({}, "", currentUrl);
            normalizeLinks();
            return;
        }

        if (window.ROSAPEditor &&
            !(await window.ROSAPEditor.leave())) {
            history.replaceState(
                {}, "", currentUrl
            );
            normalizeLinks();
            return;
        }

        if (pending) pending.abort();

        const controller = new AbortController();
        pending = controller;

        try {
            const response = await fetch(url.href, {
                credentials: "same-origin",
                signal: controller.signal,
                cache: "no-store"
            });

            if (!response.ok) {
                throw new Error("HTTP error");
            }

            const html = await response.text();

            const next = new DOMParser()
                .parseFromString(html, "text/html");

            const shell = next.querySelector(
                ".rosap-shell"
            );

            const current = document.querySelector(
                ".rosap-shell"
            );

            const header = current?.querySelector(
                ".rosap-top-header"
            );

            if (!shell || !current || !header ||
                !shell.querySelector(".rosap-main") ||
                !shell.querySelector(".rosap-navigation")) {
                throw new Error("Invalid page");
            }

            if (controller.signal.aborted) return;

            const children = [...shell.children]
                .filter(node =>
                    !node.matches(".rosap-top-header")
                );

            const oldMeta = document.querySelector(
                'meta[name="rosap-page-token"]'
            );

            const newMeta = next.querySelector(
                'meta[name="rosap-page-token"]'
            );

            if (!oldMeta || !newMeta) {
                throw new Error("Missing page token");
            }

            window.ROSAPOrder?.dispose();
            window.ROSAPEditor?.dispose();

            oldMeta.content = newMeta.content;

            current.replaceChildren(
                header, ...children
            );

            document.body.dataset.device = device();

            if (historyMode === "push") {
                history.pushState({}, "", url.href);
            } else if (historyMode === "replace") {
                history.replaceState({}, "", url.href);
            }

            currentUrl = location.href;
            normalizeLinks();
            window.ROSAPEditor?.bind();
            window.ROSAPOrder?.bind();
            document.dispatchEvent(new Event("rosap:page-changed"));

        } catch (error) {
            if (error.name !== "AbortError") {
                location.href = url.href;
            }
        } finally {
            if (pending === controller) {
                pending = null;
            }
        }
    }

    {

        document.addEventListener("click", event => {

            if (event.defaultPrevented ||
                event.button !== 0 ||
                event.ctrlKey || event.metaKey ||
                event.shiftKey || event.altKey) return;

            const link = event.target.closest("a");

            if (!link || link.target ||
                link.hasAttribute("download")) return;

            if (!link.closest(".rosap-shell")) return;

            const url = new URL(link.href, location.href);

            if (url.origin !== location.origin ||
                url.pathname !== location.pathname ||
                !url.searchParams.has("view")) return;

            event.preventDefault();

            url.searchParams.set("device", device());

            navigate(url, "push");
        });

        window.addEventListener("popstate", () => {
            const url = new URL(location.href);
            url.searchParams.set("device", device());
            navigate(url, "replace");
        });
    }

    function synchronizeDevice() {

        if (document.body.dataset.device === device()) {
            return;
        }

        const url = new URL(location.href);

        url.searchParams.set("device", device());

        navigate(url, "replace");
    }

    normalizeLinks();
    synchronizeDevice();

    if (media.addEventListener) {
        media.addEventListener(
            "change", synchronizeDevice
        );
    } else {
        media.addListener(synchronizeDevice);
    }
})();


// ROSAP - mobile repaint

(() => {

    const mobile = window.matchMedia(
        "(max-width: 700px)"
    );

    let frame = 0;
    let lastPaint = 0;

    function repaint() {

        if (!mobile.matches) return;
        if (document.visibilityState === "hidden") return;
        if (window.innerWidth <= 0) return;
        if (window.innerHeight <= 0) return;

        if (frame) return;

        frame = requestAnimationFrame(() => {

            frame = 0;

            const now = performance.now();

            if (now - lastPaint < 150) return;

            const shell = document.querySelector(
                ".rosap-shell"
            );

            if (!shell) return;

            if (shell.getBoundingClientRect().width <= 0) {
                return;
            }

            lastPaint = now;

            shell.classList.add("rosap-repaint");

            requestAnimationFrame(() => {

                shell.getBoundingClientRect();

                shell.classList.remove(
                    "rosap-repaint"
                );
            });
        });
    }

    document.addEventListener(
        "visibilitychange",
        repaint
    );

    window.addEventListener(
        "pageshow",
        repaint
    );

    window.addEventListener(
        "focus",
        repaint
    );

    window.addEventListener(
        "resize",
        repaint,
        { passive: true }
    );

    if (window.visualViewport) {

        window.visualViewport.addEventListener(
            "resize",
            repaint,
            { passive: true }
        );
    }

    if ("ResizeObserver" in window) {

        const observer = new ResizeObserver(
            repaint
        );

        observer.observe(
            document.documentElement
        );
    }

    repaint();

})();


// ROSAP - kopirovani YAML

document.addEventListener("click", async event => {

    const button = event.target.closest(
        "[data-rosap-copy-yaml]"
    );

    if (!button) return;

    const panel = button.closest(
        ".rosap-yaml-editor"
    );

    if (!panel) return;

    const area = panel.querySelector("textarea");
    const message = panel.querySelector(
        ".rosap-editor-message"
    );

    try {

        await navigator.clipboard.writeText(
            area.value
        );

        message.textContent =
            "YAML zkopírován.";

    } catch (error) {

        area.focus();
        area.select();

        message.textContent =
            "Text je označen. Zkopírujte jej ručně.";
    }
});
// All disclosure panels start closed on entry, including browser history restoration.
(()=>{function closePanels(){for(const d of document.querySelectorAll('.rosap-shell details[open]'))d.open=false;}document.addEventListener('rosap:page-changed',closePanels);window.addEventListener('pageshow',closePanels);closePanels();})();
