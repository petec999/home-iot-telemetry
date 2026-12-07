/* node test-native-card.cjs /path/to/transformed/viomi-room-map.js [full]
 * "full" tests the installed temporary walls / areas integration as well.
 * Requires Playwright and Chromium. All Home Assistant data and media are synthetic.
 */
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { chromium } = require('playwright');

(async () => {
  if (!process.argv[2]) throw Error('Pass the transformed viomi-room-map.js path');
  const browser = await chromium.launch(process.env.CHROMIUM ? {executablePath:process.env.CHROMIUM} : {});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('http://fixture.test/**', async route => {
      if (new URL(route.request().url()).pathname === '/cloud.png') {
        const png = await page.evaluate(() => window.rawPNG);
        await route.fulfill({contentType:'image/png', body:Buffer.from(png)});
      } else {
        await route.fulfill({contentType:'text/html', body:'<!doctype html><body></body>'});
      }
    });
    await page.goto('http://fixture.test/');
    await page.addScriptTag({content:readFileSync(process.argv[2],'utf8')});
    await page.addScriptTag({path:join(__dirname,'test-native-card.js')});
    const result = await page.evaluate(full => window.testViomiNativeCard(full), process.argv[3] === 'full');
    if (errors.length) throw Error(errors.join('\n'));
    console.log(result);
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode = 1;});
