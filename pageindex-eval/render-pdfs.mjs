// Print the HTML documents written by build-pdfs.py to A4 PDFs with Chromium.
// The validity note of each document is the running header of every page; the footer is the page number.
//
// usage: node render-pdfs.mjs docs/manifest.json
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const require = createRequire(path.join(HERE, '..', '..', 'HCC-FE', 'package.json'))
const { chromium } = require('@playwright/test')

const escape = (s) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const box = 'font-family:"Times New Roman",Times,serif;width:100%;padding:0 18mm 0 22mm;color:#333'

const manifest = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
const browser = await chromium.launch()
const page = await browser.newPage()
for (const doc of manifest) {
  await page.goto(pathToFileURL(doc.html).href, { waitUntil: 'load' })
  await page.pdf({
    path: doc.pdf,
    format: 'A4',
    printBackground: true,
    displayHeaderFooter: true,
    headerTemplate: `<div style='${box};font-size:7.5pt;font-style:italic'>${escape(doc.header)}</div>`,
    footerTemplate: `<div style='${box};font-size:9pt;text-align:center'><span class='pageNumber'></span></div>`,
    margin: { top: '24mm', bottom: '18mm', left: '22mm', right: '18mm' },
  })
  console.log(`${path.basename(doc.pdf)} ${(fs.statSync(doc.pdf).size / 1024).toFixed(0)} KB`)
}
await browser.close()
