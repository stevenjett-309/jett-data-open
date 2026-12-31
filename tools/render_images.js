const fs = require("node:fs/promises");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

async function main() {
  const taskFile = process.argv[2];
  if (!taskFile) {
    throw new Error("Missing render task file path.");
  }

  const tasks = JSON.parse(await fs.readFile(taskFile, "utf8"));
  const launchOptions = { headless: true };
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE) {
    launchOptions.executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
  }
  const browser = await chromium.launch(launchOptions);

  for (const task of tasks) {
    await fs.mkdir(path.dirname(task.output), { recursive: true });
    const page = await browser.newPage({
      viewport: { width: task.width, height: task.height },
      deviceScaleFactor: task.scale || 1,
    });
    // Rendering is deliberately self-contained: no remote fonts, CDN or cloud calls.
    await page.route(/^https?:\/\//, route => route.abort());
    await page.goto(pathToFileURL(path.resolve(task.html)).toString(), {
      waitUntil: "networkidle",
    });
    await page.evaluate(async () => {
      if (window.JETTNamesReady) await window.JETTNamesReady;
      if (window.JETTBrandingReady) await window.JETTBrandingReady;
      if (window.JETTCityReady) await window.JETTCityReady;
      if (document.fonts && document.fonts.ready) {
        await document.fonts.ready;
      }
    });
    await page.waitForTimeout(120);
    // New report templates may opt into their content height; legacy canvases
    // retain their exact dimensions and layout.
    if (task.fit_selector) {
      const height = await page.locator(task.fit_selector).evaluate(element =>
        Math.ceil(element.getBoundingClientRect().bottom + window.scrollY +
          parseFloat(getComputedStyle(document.body).paddingBottom || 0)));
      await page.setViewportSize({ width: task.width, height: Math.max(100, height) });
    }
    await page.evaluate(() => window.JETTLayoutCity?.());
    await page.screenshot({
      path: task.output,
      type: "png",
      fullPage: false,
      omitBackground: false,
    });
    await page.close();
  }

  await browser.close();
  console.log(`Rendered ${tasks.length} images.`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
