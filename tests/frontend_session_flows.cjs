const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(process.argv[2], 'utf8');

function element(dataset = {}) {
    const listeners = new Map();
    const classes = new Set();
    return {
        dataset, style: {}, value: '', innerHTML: '', textContent: '', children: [],
        options: [{ text: 'Infantil' }], selectedIndex: 0,
        classList: {
            add: cls => classes.add(cls), remove: cls => classes.delete(cls),
            contains: cls => classes.has(cls),
        },
        addEventListener: (event, fn) => listeners.set(event, fn),
        click: () => listeners.get('click')?.(),
        focus: function () { this.focused = true; },
        setAttribute: () => {},
    };
}

function browser(hash = '') {
    const elements = new Map();
    const el = key => {
        if (!elements.has(key)) elements.set(key, element());
        return elements.get(key);
    };
    const tabs = { sesion: element({ mode: 'sesion' }), reglamento: element({ mode: 'reglamento' }) };
    const calls = [];
    el('[data-reprompt]').dataset.reprompt = '/reprompt/';
    el('edad').value = 'U14';
    el('objetivo').value = 'Pase';
    el('duracion').value = '60';
    const context = vm.createContext({
        document: {
            querySelectorAll: selector => selector.startsWith('.mode-tab') ? Object.values(tabs) : [],
            querySelector: selector => selector.includes('[data-mode=') ? tabs.reglamento : el(selector),
            getElementById: el,
            addEventListener: () => {},
        },
        location: { hash }, AbortController,
        setInterval: () => 1, clearInterval: () => {},
        fetch: (url, options) => new Promise(resolve => {
            calls.push({
                url, signal: options.signal, payload: JSON.parse(options.body),
                reply: (data, status = 200) => resolve({ ok: status < 400, status, json: async () => data }),
            });
        }),
    });
    vm.runInContext(source, context);
    const run = script => vm.runInContext(script, context);
    return { el, tabs, calls, run };
}

const warmup = '**CALENTAMIENTO (10 min)**\nJuego: Saltos\nReglas: Saltar en parejas.';
const exercise = 'Ejercicio 2.2: Pase\nDuración: 8 min\nOrganización:\nTres jugadores pasan.';
const cooldown = '**VUELTA A LA CALMA (5 min)**\nJuego: Tiro libre\nReglas: Alternar tiradores.';
const fundamentals = '**Fundamentos**: Equilibrio al recibir.';
const session = {
    sesion: [warmup, '**PARTE PRINCIPAL**', 'Ejercicio 1: Pase [ej_051]\nOrganización: En parejas.',
        '**DESCANSO (2 min)**', exercise, cooldown, fundamentals].join('\n\n'),
    edad: 'U14',
    diagramas: [
        { id: 'mismo_id', nombre: 'Pase', bloque: '2.2', titulo: 'Primer dibujo', svg: '<svg>edit-1</svg>' },
        { id: 'mismo_id', nombre: 'Pase', bloque: '2.2', titulo: 'Segundo dibujo', svg: '<svg>edit-2</svg>' },
        { id: 'vuelta_a_la_calma', bloque: 'vuelta_a_la_calma', svg: '<svg>cool</svg>' },
    ],
};

async function generate(view) {
    const pending = view.run('generar()');
    await view.run('generar()');
    assert.equal(view.calls.length, 1);
    view.calls[0].reply(session);
    await pending;
    view.el('listo-ver').click();
}

async function correctLastExercise() {
    const view = browser();
    await generate(view);
    const html = view.el('resultado-contenido').innerHTML;
    assert.equal((html.match(/<h3 class='ejercicio-title'>/g) || []).length, 2);
    assert(html.indexOf('DESCANSO (2 min)') < html.indexOf('<svg>edit-1</svg>'));
    assert(html.indexOf('VUELTA A LA CALMA') < html.indexOf('<svg>cool</svg>'));
    view.el('edad').value = 'U10';
    view.el('reprompt-instruccion').value = 'Añade un pase';
    view.run('selectedEjercicios.add(2)');
    const pending = view.run('aplicarReprompt()');
    await view.run('aplicarReprompt()');
    assert.equal(view.calls.length, 2);
    const call = view.calls[1];
    assert.equal(call.payload.edad, 'U14');
    assert.equal(call.payload.descripcion, 'Duración: 8 min\nOrganización:\nTres jugadores pasan.');
    call.reply({
        ejercicio: { nombre: 'Pase corregido', descripcion: 'Con un pase adicional.' },
        diagramas: [{ svg: '<svg>corrected</svg>' }],
    });
    await pending;
    const result = view.run('currentResult');
    assert.equal(result.sesion, session.sesion.replace(exercise,
        'Ejercicio 2.2: Pase corregido\nDuración: 8 min\nOrganización:\nCon un pase adicional.'));
    assert.deepEqual(Array.from(result.diagramas, d => [d.bloque, d.svg]), [
        ['2.2', '<svg>corrected</svg>'], ['vuelta_a_la_calma', '<svg>cool</svg>'],
    ]);
}

async function switchingModesCancelsGeneration() {
    const view = browser();
    const stale = view.run('generar()');
    view.tabs.reglamento.click();
    assert.equal(view.el('btn-reglamento').disabled, false);
    assert.equal(view.calls[0].signal.aborted, true);
    view.calls[0].reply(session);
    await stale;
    assert.equal(view.el('listo').classList.contains('visible'), false);
    assert.equal(view.el('listo-ver').focused, undefined);
    assert.equal(view.el('form-reglamento').style.display, '');
    assert.equal(view.run('currentResult'), null);
}

async function switchingModesCancelsCorrection() {
    const view = browser();
    await generate(view);
    view.el('reprompt-instruccion').value = 'Añade un pase';
    view.run('selectedEjercicios.add(1); selectedEjercicios.add(2)');
    const stale = view.run('aplicarReprompt()');
    view.tabs.reglamento.click();
    assert.equal(view.calls[1].signal.aborted, true);
    assert.equal(view.el('btn-reprompt').disabled, false);
    view.calls[1].reply({ ejercicio: { nombre: 'Respuesta tardía' } });
    await stale;
    assert.equal(view.calls.length, 2);
    assert.equal(view.run('currentResult.sesion'), session.sesion);
    assert.equal(view.el('results').classList.contains('visible'), false);
}

async function partialCorrectionsPreserveSuccessfulChanges() {
    const view = browser();
    await generate(view);
    view.el('reprompt-instruccion').value = 'Cambia los pases';
    view.run('selectedEjercicios.add(1); selectedEjercicios.add(2)');
    const pending = view.run('aplicarReprompt()');
    view.calls[1].reply({ error: 'Servidor ocupado' }, 503);
    await new Promise(resolve => setImmediate(resolve));
    view.calls[2].reply({ ejercicio: { nombre: 'Otro pase', descripcion: 'Con un cambio de mano.' } });
    await pending;
    const result = view.run('currentResult');
    assert(result.sesion.includes('Ejercicio 1: Pase [ej_051]'));
    assert(result.sesion.includes('Ejercicio 2.2: Otro pase'));
    assert(result.sesion.includes(fundamentals));
    assert(view.el('form-error').textContent.includes('Servidor ocupado'));
    assert.deepEqual(Array.from(result.diagramas, d => d.svg),
        ['<svg>edit-1</svg>', '<svg>edit-2</svg>', '<svg>cool</svg>']);
}

async function main() {
    const automatic = browser();
    automatic.el('objetivo').value = '   ';
    const pending = automatic.run('generar()');
    assert.equal(automatic.calls[0].payload.objetivo, '');
    automatic.calls[0].reply({ ...session, objetivo: 'Bote y pase', objetivo_automatico: true });
    await pending;
    assert.equal(automatic.run('currentObjetivo'), 'Bote y pase');
    assert.match(automatic.el('listo-meta').textContent, /Bote y pase/);
    assert.equal(browser('#reglamento').run('currentMode'), 'reglamento');
    await correctLastExercise();
    await switchingModesCancelsGeneration();
    await switchingModesCancelsCorrection();
    await partialCorrectionsPreserveSuccessfulChanges();
    const keys = ['calentamiento', 'principal', '1', 'descanso', '2.2', 'vuelta_a_la_calma', 'fundamentos'];
    session.bloques = session.sesion.split('\n\n').map((texto, i) => ({
        texto, bloque: keys[i], ficha_id: i === 2 ? 'ej_051' : null,
    }));
    await correctLastExercise();
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
