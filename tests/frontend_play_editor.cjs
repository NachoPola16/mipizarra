const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

const [html, assets] = process.argv.slice(2);
const play = {
    nombre: 'Saque', etiquetas: 'num', actual: 0,
    fases: [{
        piezas: [
            { id: 'A1', tipo: 'A', n: 1, x: 0, y: 0 },
            { id: 'A2', tipo: 'A', n: 2, x: 500, y: 470 },
            { id: 'B', tipo: 'B', n: 0, x: 12, y: 12 },
        ],
        flechas: [{ tipo: 'pase', de: 'A1', aId: 'A2' }],
    }],
};

async function main() {
    const browser = await chromium.launch({ executablePath: process.env.MIPIZARRA_TEST_CHROMIUM || undefined });
    try {
        const page = await browser.newPage({ reducedMotion: 'reduce' });
        const errors = [];
        page.on('pageerror', (err) => errors.push(err.message));
        await page.addInitScript(() => { window.print = () => {}; });

        const saved = { id: 1, nombre: play.nombre, revision: 'a'.repeat(64), datos: play, ejercicio: true };
        const posts = [];
        await page.route('http://mipizarra.test/**', async (route) => {
            const url = new URL(route.request().url());
            if (url.pathname === '/ejercicios/nuevo/') return route.fulfill({ path: html });
            if (url.pathname === '/jugadas/biblioteca.json') {
                return route.fulfill({ json: [{ ...play, id: 'j_001', ejercicio: {}, edades: ['U16'], descripcion: 'Saque.' }] });
            }
            if (url.pathname === '/jugadas/guardadas/') {
                if (route.request().method() === 'GET') return route.fulfill({ json: { jugadas: [saved] } });
                const post = route.request().postDataJSON();
                posts.push(post);
                if (post.revision !== saved.revision) {
                    return route.fulfill({ status: 409, json: { codigo: 'conflicto_jugada', actual: saved } });
                }
                saved.revision = 'b'.repeat(64);
                return route.fulfill({ json: { ...saved, creada: false } });
            }
            if (url.pathname.startsWith('/static/')) {
                const asset = path.join(assets, url.pathname.slice('/static/'.length));
                try { return await route.fulfill({ path: asset }); } catch { return route.fulfill({ status: 404 }); }
            }
            return route.fulfill({ status: 404 });
        });

        await page.goto('http://mipizarra.test/ejercicios/nuevo/');
        assert.equal(await page.locator('#ej-objetivo').isVisible(), true);
        await page.locator('#bib-lista button').first().click();
        const board = page.locator('#pista');
        const view = await board.getAttribute('viewBox');
        const [x, y, w, h] = view.split(' ').map(Number);
        assert.ok(x <= -30 && y <= -30 && x + w >= 530 && y + h >= 500);
        const preview = await page.locator('#bib-lista img').first().getAttribute('src');
        assert.ok(decodeURIComponent(preview).includes('viewBox="' + view + '"'));
        assert.equal(await board.locator('circle[r="16"]').count(), 2);

        await page.locator('#btn-imprimir').click();
        assert.equal(await page.locator('#impresion svg').first().getAttribute('viewBox'), view);
        assert.equal((await page.pdf({ printBackground: true })).toString('ascii', 0, 5), '%PDF-');

        async function download(selector) {
            const pending = page.waitForEvent('download');
            await page.locator(selector).click();
            return fs.readFile(await (await pending).path());
        }
        const png = await download('#btn-png');
        assert.equal(png.readUInt32BE(16), 1200);
        assert.equal(png.readUInt32BE(20), Math.round(1200 * h / w));
        const pixel = await page.evaluate(async ({ base64, wx, wy }) => {
            const img = new Image();
            img.src = 'data:image/png;base64,' + base64;
            await img.decode();
            const canvas = document.createElement('canvas');
            canvas.width = img.width;
            canvas.height = img.height;
            const ctx = canvas.getContext('2d');
            ctx.drawImage(img, 0, 0);
            return Array.from(ctx.getImageData(wx, wy, 1, 1).data);
        }, { base64: png.toString('base64'), wx: Math.round((-x - 9) * 1200 / w), wy: Math.round(-y * 1200 / w) });
        assert.ok(pixel[0] > 170 && pixel[1] < 170, 'The orange thrower is visible beyond the court boundary');

        const gif = await download('#btn-gif');
        assert.equal(gif.toString('ascii', 0, 3), 'GIF');
        assert.equal(gif.readUInt16LE(6), 480);
        assert.equal(gif.readUInt16LE(8), Math.round(480 * h / w));

        function answer(pattern, accept) {
            return page.waitForEvent('dialog').then(async (dialog) => {
                const response = dialog.message();
                if (accept) await dialog.accept(); else await dialog.dismiss();
                assert.match(response, pattern);
            });
        }
        await page.locator('#nombre').fill('Edición sin guardar');
        await Promise.all([answer(/cambios sin guardar/, false), page.locator('#plantillas').selectOption({ index: 1 })]);
        assert.equal(await page.locator('#nombre').inputValue(), 'Edición sin guardar');
        assert.equal(await board.locator('circle[r="16"]').count(), 2);

        async function save(pattern, accept) {
            await Promise.all([answer(pattern, accept), page.locator('#btn-guardar').click()]);
            await page.waitForFunction(() => !document.querySelector('#btn-guardar').disabled);
        }
        await page.locator('#nombre').fill(play.nombre);
        await save(/nombre/, false);
        assert.equal(posts.length, 1);
        assert.equal(posts[0].revision, null);
        await save(/nombre/, true);
        assert.equal(posts.length, 3);
        assert.equal(posts[2].revision, 'a'.repeat(64));
        saved.revision = 'c'.repeat(64);
        await save(/versión guardada ha cambiado/, false);
        assert.equal(posts.length, 4);
        assert.equal(posts[3].revision, 'b'.repeat(64));
        await page.locator('#ej-objetivo').fill('Entrar por ambos lados');
        await page.locator('#ej-material').fill('Un aro de suelo');
        await page.locator('#ej-minutos').fill('8');
        await page.locator('[data-herr="R"]').click();
        await board.click({ position: { x: 150, y: 180 } });
        assert.equal(await board.locator('[data-pieza="R1"]').count(), 1);
        const drill = JSON.parse((await download('#btn-json')).toString());
        assert.equal(drill.ejercicio.minutos, 8);
        assert.equal(drill.ejercicio.objetivo, 'Entrar por ambos lados');
        await page.locator('#btn-imprimir').click();
        assert.match(await page.locator('#impresion').textContent(), /Un aro de suelo/);
        await page.locator('#ej-objetivo').fill('Otra cosa');
        await Promise.all([answer(/cambios sin guardar/, true), page.locator('#archivo').setInputFiles({
            name: 'prueba.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(drill)),
        })]);
        await page.waitForFunction(() => document.querySelector('#ej-objetivo').value === 'Entrar por ambos lados');
        await page.locator('#plantillas').selectOption('aros');
        assert.equal(await page.locator('#ej-sin-tiro').isChecked(), true);
        assert.equal(await board.locator('[data-pieza^="R"]').count(), 3);
        assert.match(await page.locator('#ej-material').inputValue(), /Tres aros/);
        await page.locator('#btn-deshacer').click();
        assert.equal(await page.locator('#ej-objetivo').inputValue(), 'Entrar por ambos lados');
        assert.equal(await page.locator('#ej-sin-tiro').isChecked(), false);
        await page.locator('#plantillas').selectOption('frente-zona');
        assert.equal(await board.locator('[data-pieza^="D"]').count(), 2);
        assert.equal(await board.locator('[data-pieza^="A"]').count(), 3);
        await page.locator('#btn-fase-sig').click();
        assert.match(await page.locator('#fase-etq').textContent(), /2 de 2/);

        // «Nuevo ejercicio» deja el editor en blanco y «Atrás» devuelve el anterior sin salir de la página
        await Promise.all([answer(/cambios sin guardar/, true), page.locator('#btn-otro').click()]);
        assert.equal(await page.locator('#ej-objetivo').inputValue(), '');
        assert.equal(await board.locator('[data-pieza]').count(), 0);
        await page.goBack();
        await page.waitForFunction(() => document.querySelector('#ej-objetivo').value !== '');
        assert.equal(await board.locator('[data-pieza^="A"]').count(), 3);
        // tras imprimir (dar por terminado), «Atrás» deja el editor en blanco para otro
        await page.locator('#btn-imprimir').click();
        await Promise.all([answer(/cambios sin guardar/, true), page.goBack()]);
        await page.waitForFunction(() => document.querySelector('#ej-objetivo').value === '');
        assert.deepEqual(errors, []);
    } finally {
        await browser.close();
    }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
