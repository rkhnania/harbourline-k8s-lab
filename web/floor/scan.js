"use strict";
/* Plimsoll Floor - the camera as a scanner.

   Three ways a code arrives, in order of what a warehouse really uses:
   1. A hardware scanner (a handheld's trigger, or a Bluetooth ring scanner)
      types the code into the focused scan box and presses Enter. Nothing here
      is needed for that - it is just a keyboard.
   2. The camera, decoded by the browser's own BarcodeDetector (Chrome on
      Android).
   3. The camera, decoded by zxing, loaded only now and only where (2) is
      missing - iOS Safari. Same-origin file, no eval: allowed by the CSP.

   The camera needs a secure context (HTTPS the device trusts) and the site's
   Permissions-Policy to allow camera=(self). Without either, open() says so
   in words, and the scan box still works. */
const camera = {
  stream: null, timer: null, onCode: null, reader: null, busy: false,

  available() { return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia) && window.isSecureContext; },

  async open(onCode) {
    const dlg = document.getElementById("modal"), video = document.getElementById("cam-video"), msg = document.getElementById("cam-msg");
    if (!this.available()) {
      return void toast("error", "Camera not available here",
        window.isSecureContext ? "This browser has no camera access. Type or scan the code into the box instead."
                               : "The camera needs a secure (HTTPS) connection. Type or scan the code into the box instead.");
    }
    this.onCode = onCode;
    msg.textContent = "Starting the camera…";
    dlg.showModal();
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: false,
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } } });
    } catch (e) {
      this.close();
      return void toast("error", "No camera", e && e.name === "NotAllowedError"
        ? "Camera access was refused. Allow it for this site in Settings, or type the code instead."
        : "The camera could not start. Type or scan the code into the box instead.");
    }
    video.srcObject = this.stream;
    await video.play().catch(() => {});
    msg.textContent = "Point at a barcode on a bay label or a carton.";
    const detect = await this.decoder();
    if (!detect) { this.close(); return void toast("error", "Scanner did not load", "Type or scan the code into the box instead."); }
    const canvas = document.createElement("canvas"), ctx = canvas.getContext("2d", { willReadFrequently: true });
    const tick = async () => {
      if (!this.stream) return;
      if (!this.busy && video.readyState >= 2 && video.videoWidth) {
        this.busy = true;
        try {
          // The centre band only - where the on-screen frame is. Faster, and a
          // neighbouring label in shot is not read by mistake.
          const vw = video.videoWidth, vh = video.videoHeight, h = Math.round(vh * 0.4);
          canvas.width = vw; canvas.height = h;
          ctx.drawImage(video, 0, Math.round((vh - h) / 2), vw, h, 0, 0, vw, h);
          const code = await detect(canvas);
          if (code) {
            if (navigator.vibrate) navigator.vibrate(60);
            const cb = this.onCode; this.close(); cb && cb(code); return;
          }
        } catch { /* a frame that does not decode is the normal case */ }
        this.busy = false;
      }
      this.timer = setTimeout(tick, 120);
    };
    tick();
  },

  // A function canvas -> Promise<string|null>, from whichever decoder exists.
  async decoder() {
    if ("BarcodeDetector" in window) {
      try {
        const formats = (await BarcodeDetector.getSupportedFormats()).filter(f => ["code_128", "qr_code"].includes(f));
        if (formats.length) {
          const bd = new BarcodeDetector({ formats });
          return async c => { const r = await bd.detect(c); return r.length ? r[0].rawValue : null; };
        }
      } catch { /* fall through to zxing */ }
    }
    if (!window.ZXing) await new Promise((ok, fail) => {
      const s = document.createElement("script"); s.src = "../vendor/zxing/zxing.min.js";
      s.onload = ok; s.onerror = fail; document.head.appendChild(s);
    }).catch(() => null);
    if (!window.ZXing) return null;
    const Z = window.ZXing, hints = new Map();
    hints.set(Z.DecodeHintType.POSSIBLE_FORMATS, [Z.BarcodeFormat.CODE_128, Z.BarcodeFormat.QR_CODE]);
    hints.set(Z.DecodeHintType.TRY_HARDER, true);
    const reader = new Z.MultiFormatReader(); reader.setHints(hints);
    return async c => {
      try {
        const bmp = new Z.BinaryBitmap(new Z.HybridBinarizer(new Z.HTMLCanvasElementLuminanceSource(c)));
        return reader.decode(bmp).getText();
      } catch { return null; } finally { reader.reset(); }
    };
  },

  close() {
    clearTimeout(this.timer); this.timer = null; this.busy = false;
    if (this.stream) { this.stream.getTracks().forEach(t => t.stop()); this.stream = null; }
    const dlg = document.getElementById("modal"), video = document.getElementById("cam-video");
    if (video) video.srcObject = null;
    if (dlg && dlg.open) dlg.close();
  },
};
