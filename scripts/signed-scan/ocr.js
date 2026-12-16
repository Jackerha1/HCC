// Local, read-only: OCR pages of a scanned PDF with the macOS Vision framework.
// usage: osascript -l JavaScript ocr.js <in.pdf> <out.json> <firstPage> <lastPage>
ObjC.import('PDFKit'); ObjC.import('Vision'); ObjC.import('AppKit');
function run(argv) {
  const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  const first = parseInt(argv[2], 10), last = Math.min(parseInt(argv[3], 10), doc.pageCount); const out = [];
  for (let p = first; p <= last; p++) {
    const page = doc.pageAtIndex(p - 1), b = page.boundsForBox($.kPDFDisplayBoxMediaBox);
    const w = 1800, h = Math.round(w * b.size.height / b.size.width);
    const data = page.thumbnailOfSizeForBox($.NSMakeSize(w, h), $.kPDFDisplayBoxMediaBox).TIFFRepresentation;
    const req = $.VNRecognizeTextRequest.alloc.init;
    req.setRecognitionLevel(0); req.setRecognitionLanguages($(['vi-VT'])); req.setUsesLanguageCorrection(true);
    $.VNImageRequestHandler.alloc.initWithDataOptions(data, $.NSDictionary.dictionary).performRequestsError($([req]), null);
    const res = req.results, lines = [];
    for (let i = 0; i < res.count; i++) {
      const o = res.objectAtIndex(i), c = o.topCandidates(1).objectAtIndex(0), bb = o.boundingBox;
      lines.push({t: ObjC.unwrap(c.string), x: bb.origin.x, top: 1 - (bb.origin.y + bb.size.height), bottom: 1 - bb.origin.y});
    }
    out.push({page: p, rotation: page.rotation, lines: lines});
  }
  $(JSON.stringify(out)).writeToFileAtomicallyEncodingError(argv[1], true, $.NSUTF8StringEncoding, null);
  return 'pages ' + first + '-' + last + ', lines ' + out.reduce((n, p) => n + p.lines.length, 0);
}
