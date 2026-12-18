// Settings › Components holds MiningCat's large parts, installed when they are needed, and the engine reading the images.
"use strict";

(() => {
  const { $, api, el, icon, showError, confirmBox } = MiningCatPage;
  const { showInstallLog } = MiningCatSettings;

  let catalog = null; // This is the last answer of /api/components.
  let busyInstalling = false;

  // These are what is installed (infrastructure/system/components.py) and the OCR engines (infrastructure/ocr/engine.py).
  const ONLINE_COMPANIES = { glens: "Google", bing: "Microsoft", gvision: "Google Cloud (your account)" };

  async function loadComponents() {
    const data = await api("/api/components");
    catalog = data;
    const { pytorch } = data;
    $("pytorch-state").textContent = pytorch.installed
      ? `PyTorch is installed (${pytorch.installed === "cuda" ? "NVIDIA GPU" : pytorch.installed === "cpu" ? "CPU" : "this Mac's"} build).`
      : "PyTorch comes with the first component needing it" +
        (pytorch.nvidia
          ? ": with an NVIDIA GPU, its CUDA build is much faster (about 3 GB), the CPU one is lighter (about 300 MB)."
          : ".");
    for (const group of ["speech", "ocr", "capture"]) {
      $(`components-${group}`).replaceChildren(
        ...data.components.filter((component) => component.group === group).map(componentRow),
      );
    }
    renderOcrEngines(data.ocr);
  }

  function componentRow(component) {
    const running = busyInstalling;
    const size = `${component.size_mb >= 1000 ? `${(component.size_mb / 1000).toFixed(1)} GB` : `${component.size_mb} MB`}${component.pytorch ? " + PyTorch" : ""}`;
    return el(
      "div",
      { class: "d-flex flex-wrap align-items-center gap-2 border-bottom pb-2" },
      el(
        "div",
        { class: "me-auto" },
        el(
          "div",
          { class: "fw-medium" },
          component.label,
          component.online ? el("span", { class: "badge text-bg-warning ms-2", text: "online" }) : null,
        ),
        el("div", { class: "small text-body-secondary", text: component.description }),
      ),
      component.installed
        ? el("span", { class: "badge text-bg-success" }, icon("check2"), " Installed")
        : el("span", { class: "small text-body-secondary", text: size }),
      component.installed
        ? ["qwen", "taigi", "omnivoice"].includes(component.id)
          ? null
          : el(
              "button",
              {
                type: "button",
                class: "btn btn-sm btn-outline-danger",
                disabled: running,
                title: "Uninstall",
                onclick: () => uninstallComponent(component),
              },
              icon("trash"),
            )
        : el(
            "button",
            {
              type: "button",
              class: "btn btn-sm btn-outline-primary",
              disabled: running,
              onclick: () => installComponent(component),
            },
            icon("download"),
            " Install",
          ),
    );
  }

  // This asks for PyTorch's build when the component brings it, CUDA or CPU, with an NVIDIA GPU.
  // It resolves to the build, "" for the default one, or null when the user cancels.
  async function choosePytorch(component) {
    const { pytorch } = catalog;
    if (!component.pytorch || pytorch.installed || pytorch.builds.length < 2) {
      const sure = await confirmBox(
        `Install ${component.label}?`,
        `${component.description}\n\nIt downloads about ${component.size_mb} MB` +
          (component.pytorch && !pytorch.installed
            ? `, and PyTorch (about ${pytorch.sizes_mb[pytorch.builds[0]]} MB)`
            : "") +
          ", then installs it on this computer (a few minutes).",
        "Install",
      );
      return sure ? "" : null;
    }
    const value = await MiningCatUI.dialog(
      `Install ${component.label}?`,
      `${component.description}\n\nIt needs PyTorch. This computer has an NVIDIA GPU: PyTorch's CUDA build uses it (much faster, ` +
        `about ${pytorch.sizes_mb.cuda} MB to download); the CPU build is lighter (about ${pytorch.sizes_mb.cpu} MB).`,
      [
        { label: "Cancel", value: "" },
        { label: "CPU", value: "cpu" },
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
      `Uninstall ${component.label}?`,
      "Its packages are removed (PyTorch stays: other components use it).",
      "Uninstall",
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
      new Option(`Automatic${auto ? ` (${auto.label})` : " (none installed)"}`, "auto"),
      ...ocr.engines.map((engine) => {
        const option = new Option(
          `${engine.label}${engine.online ? " · online" : ""}${engine.installed ? "" : " (not installed)"}`,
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
    $("gvision-state").textContent = ocr.google_vision_key ? "A key is saved." : "No key yet.";
  }

  async function saveOcrEngine() {
    const engine = $("ocr-engine").value;
    if (ONLINE_COMPANIES[engine]) {
      const sure = await confirmBox(
        "Use an online engine?",
        `The images MiningCat reads (comic pages, video frames, game captures) will be sent to ${ONLINE_COMPANIES[engine]}.`,
        "Use it",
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
      return showError({ title: data.title || "Error", message: data.error || `Request failed (${res.status})` });
    await loadComponents().catch(showError);
  }

  async function removeGoogleVisionKey() {
    const sure = await confirmBox(
      "Remove the key?",
      "Google Cloud Vision won't be usable until you give a key again.",
      "Remove",
    );
    if (!sure) return;
    const res = await fetch("/api/ocr/google-vision-key", { method: "DELETE", headers: { "X-MiningCat": "1" } });
    if (!res.ok) return showError({ title: "Error", message: `Request failed (${res.status})` });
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
