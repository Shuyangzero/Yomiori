// Reading a paper directly as PDF, in a real browser against a disposable library
// (scripts/preview_pdf_fixture.py): notes on the page, search, figure list, zoom and
// page keys, the side panel and the help text. No model is configured, so the
// selection bar shows only note tools.
// Run: node tests/browser/pdf-reading.cjs   (PLAYWRIGHT=path/to/playwright if not resolvable;
//      CHROME=path/to/chrome to pick a browser; TEMP must point to a writable folder)
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');

const ROOT = path.resolve(__dirname, '../..');
const PID = 'pdf-paper';
const CHROME = process.env.CHROME || ['C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(fs.existsSync);
const step = (name) => console.log('  ✓ ' + name);

async function main() {
  const python = process.env.PYTHON || (process.platform === 'win32' ? path.join(ROOT, '.venv/Scripts/python.exe') : 'python3');
  const service = spawn(python, ['-X', 'utf8', 'scripts/preview_pdf_fixture.py'], { cwd: ROOT, stdio: ['ignore', 'pipe', 'inherit'], windowsHide: true });
  const exited = new Promise((resolve, reject) => { service.once('exit', resolve); service.once('error', reject); });
  let url, browser, page, timer;
  try {
    const lines = createInterface({ input: service.stdout });
    url = await Promise.race([
      new Promise(resolve => lines.on('line', line => { const m = line.match(/Yomiori 已启动：(http:\/\/127\.0\.0\.1:\d+)/u); if (m) resolve(m[1]); })),
      exited.then(code => { throw Error('Fixture exited during startup: ' + code); }),
      new Promise((_, reject) => { timer = setTimeout(() => reject(Error('Fixture startup timed out')), 60000); }),
    ]);
    browser = await chromium.launch(CHROME ? { executablePath: CHROME } : {});
    page = await browser.newPage({ locale: 'zh-CN', viewport: { width: 1440, height: 1000 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const reader = async () => (await (await page.request.get(url + '/api/p/' + PID + '/part/reader')).json()).data;
    const notes = async () => Object.values((await reader()).notes || {}).filter(n => !n.deleted);
    const until = async (fn, what) => { for (let i = 0; i < 60; i++) { if (await fn()) return; await page.waitForTimeout(150); } throw Error('Timed out: ' + what + (errors.length ? ' (page errors: ' + errors.join('; ') + ')' : '')); };
    const showPage = async (n) => {
      try {
        // Re-scroll on every poll: a smooth scroll still running from an earlier jump can carry the view away.
        await page.waitForFunction(n => {
          const p = document.getElementById('orig-' + n), r = p.getBoundingClientRect();
          if (r.top > innerHeight / 2 || r.bottom < 0) p.scrollIntoView({ block: 'start', behavior: 'instant' });
          return p.querySelectorAll('.pdf-text-content span').length > 10;
        }, n, { polling: 200 });
      } catch (e) {
        console.error(await page.evaluate(n => { const p = document.getElementById('orig-' + n), r = p.getBoundingClientRect();
          return { n, top: r.top, bottom: r.bottom, vh: innerHeight, layer: !!p.querySelector('.pdf-text-layer'), content: p.querySelectorAll('.pdf-text-content').length,
            sel: String(getSelection()), title: p.querySelector('.pdf-page-surface')?.title, side: document.body.className }; }, n));
        throw e;
      }
    };
    /* Select the characters of one sentence on a page, as a mouse drag would. */
    const select = (n, sentence) => page.evaluate(([n, sentence]) => {
      const spans = [...document.querySelectorAll('#orig-' + n + ' .pdf-text-content span')];
      const flat = spans.map(s => s.textContent).join('');
      const want = sentence.replace(/\s+/g, '');
      const at = flat.indexOf(want);
      if (at < 0) throw Error('Not on page: ' + sentence);
      let pos = 0, first, last;
      for (const s of spans) {
        if (first === undefined && pos + s.textContent.length > at) first = s;
        if (pos + s.textContent.length >= at + want.length) { last = s; break; }
        pos += s.textContent.length;
      }
      const range = document.createRange();
      range.setStart(first.firstChild, 0); range.setEnd(last.firstChild, last.textContent.length);
      const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
      const r = last.getBoundingClientRect();
      last.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, clientX: r.right, clientY: r.bottom }));
    }, [n, sentence]);

    await page.goto(url + '/read/' + PID);
    await page.waitForFunction(() => document.body.classList.contains('pdf-main'));
    assert.equal(await page.locator('#paper .orig-page').count(), 3);

    // 1. Selection bar offers notes even without a model, and a highlight keeps real word spacing.
    await showPage(1);
    await select(1, 'We train a sparse autoencoder on chart images of stocks.');
    const bar = page.locator('#pdfselbar.open');
    await bar.waitFor();
    const buttons = await bar.locator('button').evaluateAll(bs => bs.map(b => b.dataset.pdf + (b.dataset.color ? ':' + b.dataset.color : '')));
    // AI buttons depend on whether this machine has a model; note tools are always there.
    assert.deepEqual(buttons.filter(b => !['explain', 'translate', 'ask'].includes(b)),
      ['highlight:yellow', 'highlight:green', 'highlight:blue', 'highlight:pink', 'note', 'question', 'copy']);
    await bar.locator('[data-color="green"]').click();
    await until(async () => (await notes()).length === 1, 'highlight saved');
    let [hl] = await notes();
    assert.equal(hl.kind, 'highlight'); assert.equal(hl.color, 'green'); assert.equal(hl.pdf.page, 1);
    assert.equal(hl.quote, 'We train a sparse autoencoder on chart images of stocks.');
    assert.equal(hl.pdf.rects.length, 1, 'one line gives one rectangle');
    assert.ok(hl.pdf.rects[0].every(v => v >= 0 && v <= 1));
    assert.equal(await page.locator('#orig-1 .pdf-hl.c-green').count(), 1);
    step('highlight on the page with spacing, colour and one rectangle per line');

    // 2. It survives a reload; clicking it opens the menu; "写笔记" edits it in the notes panel.
    await page.reload();
    await page.waitForFunction(() => document.querySelectorAll('#orig-1 .pdf-hl').length === 1);
    await showPage(1);
    const box = await page.locator('#orig-1 .pdf-hl').boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await page.locator('#popover.open [data-pdfn="note"]').click();
    const textarea = page.locator('#notespanel .card[data-note] textarea');
    await textarea.fill('Retrieval rather than regression.');
    await until(async () => (await notes())[0]?.body === 'Retrieval rather than regression.', 'note body saved');
    assert.equal((await notes())[0].kind, 'note');
    assert.deepEqual(await page.locator('#notespanel .np-sec').allTextContents(), ['第 1 页']);
    await textarea.press('Escape');
    await page.waitForFunction(() => document.querySelector('#orig-1 .pdf-hl.has-note'));
    step('reload, highlight menu, note written in the panel under its page');

    // 3. The card jumps back to the highlight from elsewhere in the paper.
    await showPage(3);
    await page.locator('#notespanel .card[data-note] .quote').click();
    await page.waitForFunction(() => { const r = document.querySelector('#orig-1 .pdf-hl').getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight; });
    step('notes panel card returns to the highlight');

    // 4. Q on a selection asks a question about it.
    await showPage(3);
    await select(3, 'Results hold for a zebra quokka sample as well.');
    await bar.waitFor();
    await page.keyboard.press('q');
    await until(async () => (await notes()).some(n => n.kind === 'question' && n.pdf.page === 3), 'question saved');
    await page.locator('#notespanel .card[data-note] textarea').press('Escape');
    step('Q turns a selection into a question');

    // 5. Ctrl+F searches the page text and marks hits on the page; Escape clears them.
    await page.locator('#notespanel').click({ position: { x: 5, y: 5 } }).catch(() => {});
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press('Control+f');
    await page.locator('.find-panel input').fill('sparse autoencoder');
    await page.waitForFunction(() => document.querySelector('.find-count').textContent === '1 / 2');
    assert.equal(await page.locator('#orig-1 .pdf-find.on').count(), 1);
    await page.locator('.find-panel input').press('Enter');
    await page.waitForFunction(() => document.querySelector('.find-count').textContent === '2 / 2' && document.querySelector('#orig-3 .pdf-find.on'));
    await page.locator('.find-panel input').fill('no such words here');
    await page.waitForFunction(() => document.querySelector('.find-count').textContent === '0 / 0');
    await page.locator('.find-panel input').press('Escape');
    assert.equal(await page.locator('.pdf-find').count(), 0);
    step('Ctrl+F finds text across pages and steps through hits');

    // 6. The figure list is built from the figures found on the pages.
    await page.locator('[data-rail="gallery"]').click();
    const fig = page.locator('.dock-gallery-entry.pdf-fig');
    await fig.first().waitFor();
    assert.equal(await fig.count(), 1);
    assert.match(await fig.locator('h3').textContent(), /图 1.*第 2 页/);
    await fig.locator('.pdf-crop').click();
    await page.waitForFunction(() => Math.abs(document.getElementById('orig-2').getBoundingClientRect().top) < 300);
    step('图表 lists the captioned figure and jumps to its page');

    // 7. Keys page through and zoom the PDF; the Aa panel offers PDF zoom instead of text typography.
    await page.evaluate(() => { document.activeElement?.blur(); PR.openSide(null); document.getElementById('orig-1').scrollIntoView({ block: 'start' }); });
    await page.waitForTimeout(200);
    const pageNo = () => page.locator('[data-pdft="page"]').inputValue();
    await page.keyboard.press('j'); await until(async () => await pageNo() === '2', 'j to page 2');
    await page.keyboard.press(']'); await until(async () => await pageNo() === '3', '] to page 3');
    await page.keyboard.press('k'); await until(async () => await pageNo() === '2', 'k back to page 2');
    const zoom = () => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--pdf-zoom').trim());
    await page.keyboard.press('='); assert.equal(await zoom(), '1.1');
    assert.equal(await page.locator('[data-pdft="fit"]').textContent(), '110%');
    await page.keyboard.press('0'); assert.equal(await zoom(), '1');
    const aa = await page.evaluate(() => { PR.renderSettings(); return { zoom: !!document.querySelector('#settings #range-pdfZoom'),
      text: ['#range-fs', '#range-measure', '#range-lh', '.reading-font', '[data-p="margin"]'].filter(s => document.querySelector('#settings ' + s)) }; });
    assert.deepEqual(aa, { zoom: true, text: [] });
    step('j/k and [ ] page through, = and 0 zoom, Aa panel shows PDF zoom');

    // 8. No second copy of the PDF in the side panel.
    await page.keyboard.press('o');
    assert.equal(await page.evaluate(() => PR.dockVisible('pages')), false);
    await page.evaluate(() => PR.toggleDock());
    assert.equal(await page.evaluate(() => PR.dockVisible('pages')), false);
    step('side panel never opens the original pages a second time');

    // 9. Help lists what the keys do here, and AI sources can point at a page.
    const help = await page.evaluate(() => { PR.toggleDrawer(true, 'about'); return document.querySelector('#drawer .keyrows').innerText; });
    assert.match(help, /下一页/); assert.match(help, /放大 PDF/); assert.doesNotMatch(help, /改译文|下一段/);
    assert.equal(await page.evaluate(() => PR.sourceHref({ paper: 'x', anchor: 'orig-3' })), '/read/x#orig-3');
    assert.equal(await page.evaluate(() => PR.sourceHref({ paper: 'x', anchor: 'p1' })), '/read/x#b-p1');
    step('help shows PDF shortcuts; page sources link to the page');

    // 10. Deleting the highlight from its menu removes it.
    await page.evaluate(() => PR.toggleDrawer(false));
    await page.evaluate(() => PR.saveNote({ ...Object.values(PR.state.reader.notes).find(n => n.pdf.page === 1 && !n.deleted), kind: 'highlight', body: '' }));
    await showPage(1);
    const mark = await page.locator('#orig-1 .pdf-hl').boundingBox();
    await page.mouse.click(mark.x + mark.width / 2, mark.y + mark.height / 2);
    await page.locator('#popover.open [data-pdfn="del"]').click();
    await until(async () => !(await notes()).some(n => n.pdf.page === 1), 'highlight deleted');
    assert.equal(await page.locator('#orig-1 .pdf-hl').count(), 0);
    step('highlight menu deletes it');

    // 11. 目录 is the PDF's own bookmarks, then every page; 术语 is gone; About does not count translated pages.
    await page.evaluate(() => PR.toggleDrawer(true, 'toc'));
    await page.waitForFunction(() => document.querySelectorAll('#drawer .toc a[data-top]').length === 3);
    assert.deepEqual(await page.locator('#drawer .toc a[data-top] .outline-title').allTextContents(), ['1 Introduction', '2 Results', '2.1 Robustness']);
    assert.equal(await page.locator('#drawer .toc a.l2[data-top]').count(), 1, 'the nested bookmark is indented');
    assert.equal(await page.locator('#drawer .toc a:not([data-top])').count(), 3, 'every page is listed after the bookmarks');
    assert.equal(await page.locator('.drawer-tabs [data-tab="terms"]').isHidden(), true);
    await page.locator('#drawer .toc a[data-top="0.1"]').click();
    const atMark = n => page.waitForFunction(n => { const r = document.querySelector('#orig-' + n + ' #pdf-at')?.getBoundingClientRect(); return r && r.top > 0 && r.bottom < innerHeight; }, n);
    await atMark(3);
    const about = await page.evaluate(() => { PR.toggleDrawer(true, 'about'); return document.querySelector('#drawer .about').innerText; });
    assert.match(about, /原版 PDF，共 3 页/); assert.doesNotMatch(about, /0 \/ 3 页/);
    await page.evaluate(() => PR.toggleDrawer(false));
    step('目录 shows the PDF bookmarks and jumps to the place; no 术语 tab; About is honest');

    // 12. Links on the page: hovering an inner link previews its target, clicking jumps there with a way back,
    // and a web link opens in a new tab.
    await page.context().route('https://example.org/**', route => route.fulfill({ body: 'ok', contentType: 'text/plain' }));
    await showPage(1);
    const linkAt = i => page.evaluate(i => {
      const s = document.querySelector('#orig-1 .pdf-page-surface').getBoundingClientRect(), [l, t, w, h] = PR.pdfNav.data().links['1'][i].rect;
      return { x: s.left + (l + w / 2) * s.width, y: s.top + (t + h / 2) * s.height };
    }, i);
    // The earlier jump may still be settling and move the page; aim again until the hover card shows.
    const hover = async (i, card) => {
      for (let tries = 0; tries < 10; tries++) {
        await showPage(1);
        const at = await linkAt(i);
        await page.mouse.move(at.x - 40, at.y - 40);
        await page.mouse.move(at.x, at.y);
        if (await page.locator('#popover.open ' + card).waitFor({ timeout: 1500 }).then(() => true, () => false)) return at;
      }
      throw Error('No hover card over link ' + i);
    };
    let at = await hover(0, '.pdf-peek img');
    assert.match(await page.locator('#popover.open .hd').textContent(), /跳到第 3 页/);
    assert.equal(await page.locator('#orig-1 .pdf-link.hot').count(), 1);
    await page.mouse.click(at.x, at.y);
    await atMark(3);
    await page.locator('.jump-back:not([hidden]) .jump-back-go').waitFor();
    at = await hover(1, '.pdf-link-url');
    const [tab] = await Promise.all([page.context().waitForEvent('page'), page.mouse.click(at.x, at.y)]);
    await tab.waitForLoadState();
    assert.equal(tab.url(), 'https://example.org/charts');
    await tab.close();
    step('page links preview, jump with a way back, and open web pages');

    // 13. "图 1" in an AI answer jumps to the page the figure is on; numbers the paper does not have stay text.
    const xrefs = await page.evaluate(() => {
      const d = document.createElement('div'); d.id = 'xref-probe'; d.style.cssText = 'position:fixed;top:80px;left:20px;z-index:9999;background:#fff';
      d.innerHTML = PR.md('见 [图 1](#fig:1)，以及 [表 9](#tab:9)。'); document.body.append(d);
      return [...d.querySelectorAll('a.xref')].map(a => a.dataset.kind + a.dataset.key);
    });
    assert.deepEqual(xrefs, ['fig1']);
    await showPage(3);
    await page.locator('#xref-probe a.xref').click();
    await page.waitForFunction(() => Math.abs(document.getElementById('orig-2').getBoundingClientRect().top) < 400);
    await page.evaluate(() => document.getElementById('xref-probe').remove());
    step('figure numbers in answers jump to the figure page');

    // 14. 1–4 on a selection highlight in that colour.
    await showPage(3);
    await select(3, 'The sparse autoencoder features stay stable.');
    await bar.waitFor();
    await page.keyboard.press('3');
    await until(async () => (await notes()).some(n => n.kind === 'highlight' && n.color === 'blue' && n.pdf.page === 3), 'blue highlight from key 3');
    step('1–4 highlight a selection');

    // 15. The narrow-screen Aa panel does not bring back the original/translation switch.
    const narrow = await page.evaluate(() => {
      document.body.classList.add('mobile-read'); PR.renderSettings();
      const row = document.querySelector('#settings .view-row-narrow'), shown = row ? getComputedStyle(row).display : 'none';
      document.body.classList.remove('mobile-read'); return shown;
    });
    assert.equal(narrow, 'none');
    step('narrow screens hide the view switch');

    // 16. The library says the paper can be read as is, instead of "译文 0 / 3 页".
    await page.goto(url + '/');
    await page.locator('[role=option]', { hasText: 'When Price Charts Rhyme' }).click();
    await page.waitForFunction(() => /原版 PDF，共 3 页，可以直接读/.test(document.querySelector('.jobbox')?.innerText || ''));
    assert.doesNotMatch(await page.locator('.jobbox').innerText(), /译文：0/);
    step('library detail describes a PDF-only paper');

    assert.deepEqual(errors, []);
    console.log('PASS: reading directly as PDF');
  } finally {
    clearTimeout(timer);
    if (browser) await browser.close();
    if (url && service.exitCode === null) {
      try {
        const { token } = await (await fetch(url + '/api/library')).json();
        const response = await fetch(url + '/api/shutdown', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json', 'X-Token': token } });
        if (!response.ok) throw Error('Shutdown HTTP ' + response.status);
      } catch { service.kill(); }
    } else if (service.exitCode === null) service.kill();
    await exited;
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
