
"use strict";

(() => {
    let active = null;

    function bind() {
        const panel = document.querySelector(
            ".rosap-order-panel"
        );

        if (!panel || active?.panel === panel) return;

        dispose();

        const find = name => panel.querySelector(
            '[data-order="' + name + '"]'
        );

        const unlock = find("unlock");
        const controls = find("controls");
        const group = find("group");
        const device = find("device");
        const list = find("list");
        const save = find("save");
        const reset = find("reset");
        const cancel = find("cancel");

        const state = panel.querySelector(
            ".rosap-order-state"
        );

        const view = document.querySelector(
            ".rosap-yaml-editor[data-view]"
        ).dataset.view;

        const page = document.querySelector(
            'meta[name="rosap-page-token"]'
        ).content;

        let token = "";
        let revision = "";
        let order = [];
        let original = [];
        let labels = {};
        let busy = false;
        let expired = false;
        let timer = null;
        let selectedGroup = "";
        let selectedDevice = "common";

        const dirty = () =>
            JSON.stringify(order) !==
            JSON.stringify(original);

        const show = text => {
            find("message").textContent = text;
        };

        async function request(
            action, extra = {}, keepalive = false
        ) {
            const response = await fetch("api/layout", {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                keepalive,
                headers: {
                    "Content-Type": "application/json",
                    "X-ROSAP-Page": page
                },
                body: JSON.stringify({
                    action, view, token, ...extra
                })
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(
                    data.error || "Operace se nezdařila."
                );
            }

            return data;
        }

        function refresh() {
            unlock.disabled = busy || Boolean(token);
            controls.hidden = !token;

            group.disabled = busy || expired;
            device.disabled = busy || expired;
            save.disabled = busy || expired || !dirty();
            reset.disabled = busy || expired;
            cancel.disabled = busy;

            state.textContent = expired
                ? "Relace vypršela"
                : token ? "Odemčeno" : "Uzamčeno";

            list.querySelectorAll("button")
                .forEach(button => {
                    button.disabled = busy || expired ||
                        button.dataset.edge === "true";
                });
        }

        function move(from, to) {
            if (busy || expired || !token) return;
            if (to < 0 || to >= order.length) return;
            if (from === to) return;

            const next = [...order];
            const item = next.splice(from, 1)[0];

            next.splice(to, 0, item);
            order = next;

            render();
            show("Neuložené změny.");
        }

        function render() {
            list.replaceChildren();

            order.forEach((id, index) => {
                const row = document.createElement("div");

                row.className = "rosap-order-row";
                row.dataset.index = String(index);

                const handle = document.createElement("span");
                handle.className = "rosap-order-handle";
                handle.textContent = "⠿";
                handle.title = "Přetáhnout položku";

                const label = document.createElement("span");
                label.className = "rosap-order-label";
                label.textContent = labels[id] || id;

                const up = document.createElement("button");
                up.type = "button";
                up.textContent = "↑";
                up.title = "Posunout nahoru";
                up.dataset.edge = String(index === 0);
                up.onclick = () => move(index, index - 1);

                const down = document.createElement("button");
                down.type = "button";
                down.textContent = "↓";
                down.title = "Posunout dolů";
                down.dataset.edge = String(
                    index === order.length - 1
                );

                down.onclick = () => move(index, index + 1);

                let pointer = null;

                handle.addEventListener(
                    "pointerdown", event => {
                        if (busy || expired || !token ||
                            !event.isPrimary ||
                            event.button !== 0) return;

                        event.preventDefault();

                        pointer = event.pointerId;
                        handle.setPointerCapture(pointer);
                        row.classList.add("dragging");
                    }
                );

                handle.addEventListener(
                    "pointerup", event => {
                        if (pointer !== event.pointerId) return;

                        pointer = null;
                        row.classList.remove("dragging");

                        const destination = document
                            .elementFromPoint(
                                event.clientX,
                                event.clientY
                            )
                            ?.closest(".rosap-order-row");

                        if (destination &&
                            list.contains(destination)) {

                            move(
                                index,
                                Number(destination.dataset.index)
                            );
                        }
                    }
                );

                const stop = () => {
                    pointer = null;
                    row.classList.remove("dragging");
                };

                handle.addEventListener("pointercancel", stop);
                handle.addEventListener("lostpointercapture", stop);

                row.append(handle, label, up, down);
                list.append(row);
            });

            refresh();
        }

        async function load() {
            const result = await request("load", {
                group: group.value,
                device: device.value
            });

            labels = Object.fromEntries(
                result.group.items.map(
                    item => [item.id, item.label]
                )
            );

            order = [...result.order];
            original = [...result.order];
            revision = result.revision;
            selectedGroup = group.value;
            selectedDevice = device.value;

            render();

            show(
                result.local_override
                    ? "Vlastní místní pořadí."
                    : "Zděděné pořadí."
            );
        }

        function lock() {
            clearTimeout(timer);
            token = "";
            expired = false;
            order = [];
            original = [];
            revision = "";
            list.replaceChildren();
            refresh();
        }

        async function leave() {
            if (busy) return false;

            if (!token) return true;

            if (dirty() &&
                !window.confirm(
                    "Zahodit neuložené uspořádání?"
                )) return false;

            busy = true;
            refresh();

            try {
                await request("cancel");
            } catch (_) {
                // Relace vyprsi automaticky.
            } finally {
                busy = false;
                lock();
            }

            return true;
        }

        unlock.onclick = async () => {
            if (busy || token) return;

            busy = true;
            refresh();

            try {
                if (window.ROSAPEditor &&
                    !(await window.ROSAPEditor.leave())) return;

                const session = await request("unlock");

                token = session.token;
                expired = false;

                timer = setTimeout(() => {
                    expired = true;
                    refresh();
                    show(
                        "Relace vypršela. Zrušte změny "
                        + "a odemkněte znovu."
                    );
                }, session.expires_in * 1000);

                const result = await request("groups");

                group.replaceChildren();

                result.groups.forEach(item => {
                    const option = document.createElement("option");

                    option.value = item.id;
                    option.textContent = item.title;

                    group.append(option);
                });

                if (!group.options.length) {
                    throw new Error("Žádné dostupné skupiny.");
                }

                device.value = "common";

                await load();

            } catch (error) {
                if (token) {
                    await request("cancel").catch(() => {});
                }
                lock();
                show(error.message);
            } finally {
                busy = false;
                refresh();
            }
        };

        async function changeSelection() {
            if (busy || expired || !token) return;

            if (dirty() &&
                !window.confirm(
                    "Zahodit změny aktuální skupiny?"
                )) {
                group.value = selectedGroup;
                device.value = selectedDevice;
                return;
            }

            busy = true;
            refresh();

            try {
                await load();
            } catch (error) {
                group.value = selectedGroup;
                device.value = selectedDevice;
                show(error.message);
            } finally {
                busy = false;
                refresh();
            }
        }

        group.onchange = changeSelection;
        device.onchange = changeSelection;

        async function commit(action) {
            if (busy || expired || !token) return;
            if (action === "save" && !dirty()) return;

            const question = action === "reset"
                ? "Odstranit vlastní pořadí této skupiny?"
                : "Uložit pořadí na tomto serveru?";

            if (!window.confirm(question)) return;

            busy = true;
            refresh();

            try {
                await request(action, {
                    group: selectedGroup,
                    device: selectedDevice,
                    order,
                    revision,
                    confirmed: true
                });

                lock();
                busy = false;
                window.location.reload();

            } catch (error) {
                show(error.message);
            } finally {
                busy = false;
                refresh();
            }
        }

        save.onclick = () => commit("save");
        reset.onclick = () => commit("reset");

        cancel.onclick = async () => {
            if (await leave()) show("Uzamčeno.");
        };

        panel.addEventListener("toggle", async () => {
            if (!panel.open && token) {
                if (!(await leave())) panel.open = true;
            }
        });

        active = {
            panel,
            dirty,
            busy: () => busy,
            leave,
            dispose: () => {
                if (token && !busy) {
                    request("cancel", {}, true).catch(() => {});
                }

                lock();
            }
        };

        refresh();
    }

    function dispose() {
        if (active) {
            active.dispose();
            active = null;
        }
    }

    window.ROSAPOrder = Object.freeze({
        bind,
        dispose,
        leave: async () => active
            ? await active.leave()
            : true
    });

    window.addEventListener("beforeunload", event => {
        if (active &&
            (active.dirty() || active.busy())) {
            event.preventDefault();
            event.returnValue = "";
        }
    });

    window.addEventListener("pagehide", dispose);

    window.addEventListener("pageshow", event => {
        if (event.persisted) bind();
    });

    bind();
})();
