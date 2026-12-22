// Settings › Components holds MiningCat's large parts, installed when they are needed, and the engine reading the images.
"use strict";

(() => {
  const { translate, $, api, el, icon, showError, confirmBox } = MiningCatPage;
  const { done, plain, row, showInstallLog } = MiningCatSettings;

  let catalog = null; // This is the last answer of /api/components.
  let busyInstalling = false;

  // These are what is installed (infrastructure/system/components.py) and the OCR engines (infrastructure/ocr/engine.py).
  const ONLINE_COMPANIES = { glens: "Google", bing: "Microsoft", gvision: "Google Cloud (your account)" };

  async function loadComponents() {
    const data = await api("/api/components");
    catalog = data;
    const { pytorch } = data;
    $("pytorch-state").textContent = pytorch.installed
      ? translate("settings_components.pytorch_installed", {
          build:
            pytorch.installed === "cuda"
              ? "NVIDIA GPU"
              : pytorch.installed === "cpu"
                ? translate("settings_components.cpu")
                : translate("settings_components.this_mac"),
        })
      : pytorch.nvidia
        ? translate("settings_components.pytorch_comes_with_nvidia")
        : translate("settings_components.pytorch_comes_with");
    for (const group of ["speech", "ocr", "capture"]) {
      $(`components-${group}`).replaceChildren(
        ...data.components.filter((component) => component.group === group).map(componentRow),
      );
    }
    renderOcrEngines(data.ocr);
  }

  function componentRow(component) {
    const size = `${MiningCatI18n.megabytes(component.size_mb)}${component.pytorch ? " + PyTorch" : ""}`;
    const install = () =>
      el(
        "button",
        {
          type: "button",
          class: "btn btn-outline-secondary",
          disabled: busyInstalling,
          onclick: () => installComponent(component),
        },
        icon("download"),
        " " + translate("common.install"),
      );
    const uninstall = () =>
      ["qwen", "taigi", "omnivoice"].includes(component.id)
        ? null
        : plain(
            "trash",
            translate("settings_components.uninstall_label", { label: MiningCatI18n.message(component.label) }),
            () => uninstallComponent(component),
            {
              disabled: busyInstalling,
            },
          );
    return row(MiningCatI18n.message(component.label), MiningCatI18n.message(component.description), [
      component.online
        ? el("span", { class: "badge text-bg-warning", text: translate("settings_components.online") })
        : null,
      el("span", { class: "mc-size", text: size }),
      ...(component.installed ? [done(translate("settings_components.installed")), uninstall()] : [install()]),
    ]);
  }

  // This asks for PyTorch's build when the component brings it, CUDA or CPU, with an NVIDIA GPU.
  // It resolves to the build, "" for the default one, or null when the user cancels.
  async function choosePytorch(component) {
    const { pytorch } = catalog;
    if (!component.pytorch || pytorch.installed || pytorch.builds.length < 2) {
      const sure = await confirmBox(
        translate("settings_components.install_component", { label: MiningCatI18n.message(component.label) }),
        translate("settings_components.install_message", {
          description: MiningCatI18n.message(component.description),
          size: component.size_mb,
          pytorch:
            component.pytorch && !pytorch.installed
              ? translate("settings_components.install_message_pytorch", { size: pytorch.sizes_mb[pytorch.builds[0]] })
              : "",
        }),
        translate("common.install"),
      );
      return sure ? "" : null;
    }
    const value = await MiningCatUI.dialog(
      translate("settings_components.install_component", { label: MiningCatI18n.message(component.label) }),
      translate("settings_components.install_pytorch_message", {
        description: MiningCatI18n.message(component.description),
        cuda: pytorch.sizes_mb.cuda,
        cpu: pytorch.sizes_mb.cpu,
      }),
      [
        { label: translate("common.cancel"), value: "" },
        { label: translate("settings_components.cpu"), value: "cpu" },
        { label: "NVIDIA GPU (CUDA)", value: "cuda", primary: true },
      ],
    );
    return value || null;
  }

  async function installComponent(component) {
    const pytorch = await choosePytorch(component);
    if (pytorch === null) return;
    try {
      await api(`/api/components/${component.id}/install`, pytorch ? { pytorch } : {});
      followComponents();
    } catch (err) {
      showError(err);
    }
  }

  async function uninstallComponent(component) {
    const sure = await confirmBox(
      translate("settings_components.uninstall_confirm", { label: MiningCatI18n.message(component.label) }),
      translate("settings_components.packages_removed"),
      translate("settings_components.uninstall"),
    );
    if (!sure) return;
    try {
      await api(`/api/components/${component.id}/uninstall`, {});
      followComponents();
    } catch (err) {
      showError(err);
    }
  }

  // The install runs as a job, followed until it ends with its log under the components, then the list is read again.
  let componentsPoll = null;
  async function followComponents() {
    if (componentsPoll) return;
    let closeLog = null;
    const check = async () => {
      let job;
      try {
        ({ job } = await api("/api/state"));
      } catch {
        return;
      }
      const busy = job.running && job.kind === "install";
      if (busy && !closeLog) closeLog = showInstallLog("components-log");
      if (busy !== busyInstalling) {
        busyInstalling = busy;
        await loadComponents().catch(showError);
      }
      if (busy) return;
      clearInterval(componentsPoll);
      componentsPoll = null;
      if (closeLog) setTimeout(closeLog, 3000);
      await loadComponents().catch(showError);
    };
    componentsPoll = setInterval(check, 2000);
    await check();
  }

  function renderOcrEngines(ocr) {
    const select = $("ocr-engine");
    const auto = ocr.engines.find((engine) => engine.auto && engine.installed);
    select.replaceChildren(
      new Option(
        auto
          ? translate("settings_components.automatic_label", { label: auto.label })
          : translate("settings_components.automatic_none"),
        "auto",
      ),
      ...ocr.engines.map((engine) => {
        const option = new Option(
          `${engine.label}${engine.online ? ` · ${translate("settings_components.online")}` : ""}${engine.installed ? "" : ` (${translate("settings_components.not_installed")})`}`,
          engine.name,
        );
        option.disabled = !engine.installed;
        return option;
      }),
    );
    select.value = ocr.preferred;
    const online = ONLINE_COMPANIES[ocr.preferred];
    $("ocr-online-warning").hidden = !online;
    $("ocr-online-company").textContent = online || "";
    const gvisionPackages = catalog.components.find((component) => component.id === "gvision");
    $("gvision-key").hidden = !(gvisionPackages && gvisionPackages.installed);
    $("gvision-remove").hidden = !ocr.google_vision_key;
    $("gvision-state").replaceChildren(...(ocr.google_vision_key ? [done(translate("common.saved"))] : []));
  }

  async function saveOcrEngine() {
    const engine = $("ocr-engine").value;
    if (ONLINE_COMPANIES[engine]) {
      const sure = await confirmBox(
        translate("settings_components.use_online_engine"),
        translate("settings_components.online_warning_message", { company: ONLINE_COMPANIES[engine] }),
        translate("settings_components.use_it"),
      );
      if (!sure) {
        $("ocr-engine").value = catalog.ocr.preferred;
        return;
      }
    }
    try {
      await api("/api/preferences", { ocr_engine: engine });
      await loadComponents();
    } catch (err) {
      showError(err);
    }
  }

  async function uploadGoogleVisionKey(file) {
    if (!file) return;
    const form = new FormData();
    form.append("key", file);
    const res = await fetch("/api/ocr/google-vision-key", {
      method: "POST",
      headers: { "X-MiningCat": "1" },
      body: form,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok)
      return showError({
        title: data.title || translate("common.error"),
        message: MiningCatI18n.message(data.error) || translate("ui.request_failed", { status: res.status }),
      });
    await loadComponents().catch(showError);
  }

  async function removeGoogleVisionKey() {
    const sure = await confirmBox(
      translate("settings_components.remove_key"),
      translate("settings_components.gvision_remove_message"),
      translate("common.remove"),
    );
    if (!sure) return;
    const res = await fetch("/api/ocr/google-vision-key", { method: "DELETE", headers: { "X-MiningCat": "1" } });
    if (!res.ok)
      return showError({
        title: translate("common.error"),
        message: translate("ui.request_failed", { status: res.status }),
      });
    await loadComponents().catch(showError);
  }

  function init() {
    $("ocr-engine").addEventListener("change", saveOcrEngine);
    $("gvision-pick").addEventListener("click", () => $("gvision-file").click());
    $("gvision-file").addEventListener("change", (event) => {
      const file = event.target.files[0];
      event.target.value = "";
      uploadGoogleVisionKey(file);
    });
    $("gvision-remove").addEventListener("click", removeGoogleVisionKey);
  }

  // An install may have started before the page loaded, so it is followed.
  const show = () => loadComponents().then(followComponents);

  MiningCatSettings.tab("components", { init, show });
})();
