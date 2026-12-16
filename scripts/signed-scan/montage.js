// Local, read-only: cut labelled horizontal bands out of PDF pages and stack them into one PNG.
// usage: osascript -l JavaScript montage.js <in.pdf> <items.json> <out.png>   items: [{page, top, bottom, label}] (fractions from the page top)
ObjC.import('PDFKit'); ObjC.import('AppKit');
function run(argv) {
  const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  const items = JSON.parse(ObjC.unwrap($.NSString.stringWithContentsOfFileEncodingError(argv[1], $.NSUTF8StringEncoding, null)));
  const W = 1560, LH = 30; const bands = []; let total = 0;
  for (const it of items) {
    const page = doc.pageAtIndex(it.page - 1), b = page.boundsForBox($.kPDFDisplayBoxMediaBox);
    const x0 = it.x0 || 0, x1 = it.x1 || 1, Wr = Math.round(W / (x1 - x0)); const H = Math.round(Wr * b.size.height / b.size.width), top = Math.max(0, it.top), bottom = Math.min(1, it.bottom);
    const h = Math.round((bottom - top) * H);
    bands.push({img: page.thumbnailOfSizeForBox($.NSMakeSize(Wr, H), $.kPDFDisplayBoxMediaBox), src: $.NSMakeRect(Math.round(x0 * Wr), Math.round((1 - bottom) * H), W, h), h: h, label: it.label});
    total += h + LH;
  }
  const rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(null, W, total, 8, 4, true, false, $.NSDeviceRGBColorSpace, 0, 0);
  $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep));
  $.NSColor.whiteColor.set; $.NSRectFill($.NSMakeRect(0, 0, W, total));
  const attrs = $.NSDictionary.dictionaryWithObjectsForKeys($([$.NSFont.boldSystemFontOfSize(18), $.NSColor.blackColor]), $([$.NSFontAttributeName, $.NSForegroundColorAttributeName]));
  let y = total;
  for (const bd of bands) {
    y -= LH; $.NSColor.colorWithCalibratedRedGreenBlueAlpha(0.82, 0.89, 1, 1).set; $.NSRectFill($.NSMakeRect(0, y, W, LH));
    $(bd.label).drawAtPointWithAttributes($.NSMakePoint(8, y + 4), attrs);
    y -= bd.h; bd.img.drawInRectFromRectOperationFraction($.NSMakeRect(0, y, W, bd.h), bd.src, $.NSCompositingOperationCopy, 1.0);
  }
  $.NSGraphicsContext.currentContext.flushGraphics;
  rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $.NSDictionary.dictionary).writeToFileAtomically(argv[2], true);
  return bands.length + ' bands, ' + W + 'x' + total;
}
