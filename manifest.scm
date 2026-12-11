;; Development environment on GNU Guix, used by ./guix-dev.
;; Guix provides the system tools; Python 3.14 (uv) and the Python packages (pip, in .venv) come from upstream, as on other distributions.
;; ./guix-dev runs them in an FHS container, where their prebuilt binaries (torch, onnxruntime, opencv, ruff...) find the libraries they expect.
(specifications->manifest
 '(;; shell and basic tools
   "bash" "coreutils" "findutils" "grep" "sed" "gawk" "which" "less" "procps"
   "make" "git" "nss-certs" "curl"
   ;; Python 3.14 and the venv (uv downloads Python: it isn't in Guix)
   "uv"
   ;; what the prebuilt wheels link against (libstdc++, libgcc_s, libz...)
   "gcc-toolchain" "zlib"
   ;; MiningCat's system dependencies
   "ffmpeg" "portaudio"
   ;; PyGObject (game capture), when pip has to build it
   "pkg-config" "glib" "gobject-introspection" "cairo"
   ;; Biome (make lint), through npx
   "node"))
