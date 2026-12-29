// Läser streckkoder i webbläsaren. Direkt från kameran kräver https, men ett foto fungerar även över http på hemmanätet.
const { MultiFormatReader, BinaryBitmap, HybridBinarizer, HTMLCanvasElementLuminanceSource, DecodeHintType, BarcodeFormat } = ZXing;
const reader = new MultiFormatReader();
reader.setHints(new Map([[DecodeHintType.TRY_HARDER, true],
  [DecodeHintType.POSSIBLE_FORMATS, [BarcodeFormat.EAN_13, BarcodeFormat.EAN_8, BarcodeFormat.UPC_A, BarcodeFormat.UPC_E]]]));
const canvas = document.createElement("canvas"), context = canvas.getContext("2d", { willReadFrequently: true });
const note = document.querySelector("#skanning"), video = document.querySelector("#bild");

// Streckkoden kan ligga på tvären, så bilden provas även vriden ett kvarts varv.
function read(image, width, height, longest, turned) {
  const scale = Math.min(1, longest / Math.max(width, height)), w = Math.round(width * scale), h = Math.round(height * scale);
  [canvas.width, canvas.height] = turned ? [h, w] : [w, h];
  if (turned) context.setTransform(0, 1, -1, 0, h, 0);
  context.drawImage(image, 0, 0, w, h);
  try {
    return reader.decodeWithState(new BinaryBitmap(new HybridBinarizer(new HTMLCanvasElementLuminanceSource(canvas)))).getText();
  } catch { return null; } // Ingen kod i bilden.
}

const show = (code) => location.assign(`/skafferi/ny?kod=${encodeURIComponent(code)}`);

function tell(text) {
  note.textContent = translate(text);
  note.hidden = false;
}

document.querySelector("#foto").addEventListener("change", async ({ target }) => {
  if (!target.files.length) return;
  note.hidden = true;
  try {
    const image = await createImageBitmap(target.files[0]);
    for (const longest of [1000, 1800, 600]) {
      for (const turned of [false, true]) {
        const code = read(image, image.width, image.height, longest, turned);
        if (code) return show(code);
      }
    }
  } catch { /* En fil som inte är en bild. */ }
  target.value = "";
  tell("Hittade ingen streckkod. Prova närmare och i bra ljus.");
});

const open = document.querySelector("#oppna");
open.hidden = !navigator.mediaDevices?.getUserMedia;
open.addEventListener("click", async () => {
  try {
    video.srcObject = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } } });
    await video.play();
  } catch { return tell("Det gick inte att öppna kameran."); }
  open.hidden = true;
  video.hidden = false;
  let turned = false;
  const timer = setInterval(() => {
    if (!video.videoWidth) return;
    const code = read(video, video.videoWidth, video.videoHeight, 1000, turned);
    turned = !turned;
    if (!code) return;
    clearInterval(timer);
    video.srcObject.getTracks().forEach((track) => track.stop());
    show(code);
  }, 200);
});
document.querySelector("#kamera").hidden = false;
