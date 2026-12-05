
"use strict";

(() => {

    let active = null;

    function bind() {

        const panel = document.querySelector(
            ".rosap-yaml-editor[data-view]"
        );

        if (!panel) return;

        if (active?.panel === panel) return;

        dispose();

        const area = panel.querySelector("textarea");
        const unlock = panel.querySelector(
            ".rosap-unlock-checkbox"
        );
        const message = panel.querySelector(
            ".rosap-editor-message"
        );
        const state = panel.querySelector(
            ".rosap-editor-state"
        );

        const save = panel.querySelector(
            '[data-action="save"]'
        );
        const validate = panel.querySelector(
            '[data-action="validate"]'
        );
        const cancel = panel.querySelector(
            '[data-action="cancel"]'
        );
        const copy = panel.querySelector(
            '[data-action="copy"]'
        );

        const pageToken = document.querySelector(
            'meta[name="rosap-page-token"]'
        ).content;

        const view = panel.dataset.view;

        let token = "";
        let original = area.value;
        let confirmation = "";
        let busy = false;
        let expired = false;
        let timer = null;

        function show(text) {
            message.textContent = text;
        }

        function dirty() {
            return area.value !== original;
        }

        function controls() {

            const enabled = Boolean(token)
                && !busy && !expired;

            area.readOnly = !enabled;
            validate.disabled = !enabled;
            save.disabled = !enabled
                || !confirmation || !dirty();
            cancel.disabled = busy || !token;
            unlock.disabled = busy;
            for (const b of panel.querySelectorAll('[data-action="to-json"], [data-action="to-yaml"]')) b.disabled = !enabled;

            state.textContent = expired
                ? "Relace vypršela"
                : token
                    ? "Editace povolena"
                    : "Uzamčeno";
        }

        async function request(
            action, values = {}, keepalive = false
        ) {

            const response = await fetch(
                "api/editor",
                {
                    method: "POST",
                    credentials: "same-origin",
                    headers: {
                        "Content-Type": "application/json",
                        "X-ROSAP-Page": pageToken
                    },
                    body: JSON.stringify({
                        action, view, token, ...values
                    }),
                    keepalive,
                    cache: "no-store"
                }
            );

            const result = await response.json();

            if (!response.ok) {
                throw new Error(
                    result.error || "Operace se nezdařila."
                );
            }

            return result;
        }

        function lock() {

            clearTimeout(timer);
            token = "";
            expired = false;
            confirmation = "";
            area.value = original;
            unlock.checked = false;

            controls();
        }

        async function discard(ask = true) {

            if (busy) return false;

            if (ask && dirty() &&
                !window.confirm(
                    "Zahodit neuložené změny YAML?"
                )) {

                unlock.checked = Boolean(token);
                return false;
            }

            busy = true;
            controls();

            try {
                if (token) {
                    await request("cancel");
                }
            } catch (error) {
                show(
                    "Editor uzamčen místně. "
                    + "Serverová relace vyprší automaticky."
                );
            } finally {
                busy = false;
                lock();
            }

            return true;
        }

        unlock.addEventListener(
            "change", async () => {

                if (busy) return;

                if (!unlock.checked) {
                    await discard();
                    return;
                }

                if (dirty()) {
                    unlock.checked = false;
                    return;
                }

                busy = true;
                controls();

                try {

                    if (window.ROSAPOrder &&
                        !(await window.ROSAPOrder.leave())) {
                        unlock.checked = false;
                        return;
                    }

                    const result = await request(
                        "unlock"
                    );

                    token = result.token;
                    original = result.text;
                    area.value = original;
                    confirmation = "";
                    expired = false;

                    timer = setTimeout(() => {

                        expired = true;
                        confirmation = "";

                        controls();

                        show(
                            "Relace vypršela. "
                            + "Zkopírujte neuložený YAML "
                            + "nebo zrušte změny."
                        );

                    }, result.expires_in * 1000);

                    panel.open = true;

                    show(
                        "Editace povolena na 10 minut."
                    );

                } catch (error) {

                    lock();
                    show(error.message);

                } finally {
                    busy = false;
                    controls();
                }
            }
        );

        for (const format of ['json','yaml']) {
            panel.querySelector('[data-action="to-'+format+'"]').addEventListener('click', async () => {
                if (busy || !token || expired) return;
                if (!window.confirm('Převod formátu odstraní komentáře. Pokračovat?')) return;
                busy=true; controls();
                try { area.value=(await request('convert',{text:area.value,format})).text; confirmation=''; show('Formát převeden. Zkontrolujte a uložte.'); }
                catch(e){show(e.message);}
                finally{busy=false;controls();}
            });
        }
        area.addEventListener("input", () => {

            confirmation = "";
            controls();
            show("Neuložené změny.");
        });

        validate.addEventListener(
            "click", async () => {

                if (busy || !token || expired) return;

                busy = true;
                confirmation = "";
                controls();

                try {

                    const result = await request(
                        "validate",
                        {text: area.value}
                    );

                    if (!expired) {

                        confirmation =
                            result.confirmation;

                        show(
                            "Konfigurace je platná. "
                            + "Můžete uložit změny."
                        );
                    }

                } catch (error) {

                    show(error.message);

                } finally {

                    busy = false;
                    controls();
                }
            }
        );

        save.addEventListener(
            "click", async () => {

                if (busy || !token ||
                    !confirmation || expired ||
                    !dirty()) return;

                if (!window.confirm(
                    "Uložit konfiguraci pouze na tomto serveru? "
                    + "Původní konfigurace bude zálohována."
                )) return;

                busy = true;
                controls();

                try {

                    await request("save", {
                        text: area.value,
                        confirmation
                    });

                    original = area.value;
                    lock();

                    window.location.reload();

                } catch (error) {

                    confirmation = "";
                    show(error.message);

                } finally {

                    busy = false;
                    controls();
                }
            }
        );

        cancel.addEventListener(
            "click", async () => {

                if (await discard()) {
                    show("Editor uzamčen.");
                }
            }
        );

        copy.addEventListener(
            "click", async () => {

                try {

                    await navigator.clipboard.writeText(
                        area.value
                    );

                    show("YAML zkopírován.");

                } catch (error) {

                    area.focus();
                    area.select();

                    show(
                        "Text označen. "
                        + "Zkopírujte jej ručně."
                    );
                }
            }
        );

        panel.addEventListener(
            "toggle", async () => {

                if (!panel.open && token) {

                    if (busy ||
                        !(await discard())) {

                        panel.open = true;
                    }
                }
            }
        );

        active = {

            panel,

            dirty,

            busy: () => busy,

            leave: async () => {

                if (busy) {

                    show(
                        "Probíhá operace editoru."
                    );

                    return false;
                }

                return token || dirty()
                    ? await discard()
                    : true;
            },

            dispose: () => {

                clearTimeout(timer);

                if (token && !busy) {
                    request(
                        "cancel", {}, true
                    ).catch(() => {});
                }

                lock();
            }
        };

        controls();
    }

    function dispose() {

        if (active) {
            active.dispose();
            active = null;
        }
    }

    window.ROSAPEditor = Object.freeze({

        bind,

        dispose,

        leave: async () =>
            active ? await active.leave() : true
    });

    window.addEventListener(
        "beforeunload", event => {

            if (active &&
                (active.dirty() || active.busy())) {

                event.preventDefault();
                event.returnValue = "";
            }
        }
    );

    window.addEventListener(
        "pagehide", dispose
    );

    window.addEventListener(
        "pageshow", event => {

            if (event.persisted) {
                window.location.reload();
            }
        }
    );

    bind();

})();
