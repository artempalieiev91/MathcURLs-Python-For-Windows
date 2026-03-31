const fs = require('fs');
const puppeteer = require('puppeteer');
const { parse } = require('csv-parse');
const { stringify } = require('csv-stringify');

function normalizeUrl(rawUrl) {
  try {
    const url = new URL(rawUrl);
    let host = url.hostname.replace(/^www\./, '').toLowerCase();
    let path = url.pathname.replace(/\/$/, '').toLowerCase();
    return `${host}${path}`;
  } catch {
    return '';
  }
}

async function getFinalUrl(browser, inputUrl) {
  try {
    let fullUrl = inputUrl.trim();
    if (!/^https?:\/\//i.test(fullUrl)) {
      fullUrl = 'https://' + fullUrl;
    }

    const page = await browser.newPage();
    await page.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36');

    await Promise.race([
      page.goto(fullUrl, { waitUntil: 'domcontentloaded', timeout: 25000 }),
      new Promise((_, reject) => setTimeout(() => reject(new Error('Custom timeout')), 20000))
    ]);

    const finalUrl = page.url();
    await page.close();
    return finalUrl;
  } catch (e) {
    console.error(`\n⚠️  Error opening ${inputUrl}: ${e.message}`);
    return null;
  }
}

(async () => {
  const inputPath = 'puppeteer_needed.tmp.csv';
  if (!fs.existsSync(inputPath)) {
    console.log('⚠️  puppeteer_needed.tmp.csv not found. Nothing to check.');
    return;
  }

  const input = fs.createReadStream(inputPath);
  const parser = parse({ delimiter: ',', trim: true });
  const records = [];
  input.pipe(parser).on('data', row => records.push(row)).on('end', async () => {
    if (records.length === 0) {
      console.log('⚠️  puppeteer_needed.tmp.csv is empty. Skipping Puppeteer check.');
      return;
    }

    console.log(`=== Step 2: Puppeteer JS redirect checking ===`);
    console.log(`🔍 Puppeteer will check ${records.length} pairs...`);

    const browser = await puppeteer.launch({ headless: true });
    const output = fs.createWriteStream('output.csv', { flags: 'a' });
    const csvWriter = stringify();
    csvWriter.pipe(output);

    let index = 0;
    const total = records.length;

    for (const [url1, url2] of records) {
      index++;
      const percent = Math.floor((index / total) * 100);
      const barLength = 30;
      const done = Math.floor(percent / (100 / barLength));
      const left = barLength - done;
      const bar = '[' + '#'.repeat(done) + '-'.repeat(left) + `] ${percent}% (${index}/${total})`;
      process.stdout.write('\r' + bar + ` Checking: ${url1}`);

      const final1 = await getFinalUrl(browser, url1);
      const final2 = await getFinalUrl(browser, url2);

      if (!final1 || !final2) {
        console.log(`\n✘ One of websites is dead: ${url1}, ${url2}`);
        csvWriter.write([url1, url2, 'One of websites is dead']);
        continue;
      }

      if (normalizeUrl(final1) === normalizeUrl(final2)) {
        console.log(`\n✔ Match with redirect with Puppeteer: ${url1} → ${final1}`);
        csvWriter.write([url1, url2, 'Match with redirect with Puppeteer']);
      } else {
        console.log(`\n✘ No match: ${url1} → ${final1} | ${url2} → ${final2}`);
        csvWriter.write([url1, url2, 'No Redirect or not Match']);
      }
    }

    await browser.close();
    csvWriter.end();
    console.log('\n✅ Puppeteer phase completed.');
  });
})();
