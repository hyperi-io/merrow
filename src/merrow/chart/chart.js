// merrow's chart kinds on Vega-Lite, drawn to SVG by Vega in merrow's page.
// Each kind takes a theme-free spec from Python and a theme `t` of colours and sizes.
(() => {
  function config(t) {
    return {
      background: t.canvas, font: t.font, padding: {left: 16, right: 20, top: 16, bottom: 14},
      view: {stroke: null},
      axis: {domain: false, ticks: false, labelColor: t.muted, labelFontSize: t.tick, labelPadding: 8,
             labelFont: t.font, labelLimit: 0, labelFlush: false, labelOverlap: false, labelAngle: 0,
             titleColor: t.muted, titleFontSize: t.tick, titleFontWeight: 'normal', titlePadding: 12,
             titleFont: t.font, titleLimit: 0, gridColor: t.grid, gridWidth: t.gridW, gridOpacity: 1},
      title: {anchor: 'start', frame: 'bounds', color: t.ink, font: t.titleFont, fontSize: t.title,
              fontWeight: t.titleW, subtitleColor: t.muted, subtitleFont: t.font, subtitleFontSize: t.sub,
              subtitlePadding: 6, subtitleLineHeight: t.sub * 1.35, offset: 14, lineHeight: t.title * 1.25, limit: 0},
      legend: {orient: 'top', direction: 'horizontal', title: null, labelColor: t.ink, labelFont: t.font,
               labelFontSize: t.small, symbolSize: t.pt, symbolStrokeWidth: 1.8, columnPadding: 18, labelLimit: 0,
               offset: 12, padding: 0},
      text: {color: t.ink, font: t.font, fontSize: t.label, limit: 0},
      range: {category: t.cats},
    };
  }

  async function svg(spec, t) {
    const vl = {$schema: 'https://vega.github.io/schema/vega-lite/v6.json', config: config(t), ...spec};
    const view = new vega.View(vega.parse(vegaLite.compile(vl).spec), {renderer: 'none'});
    const out = await view.toSVG();
    view.finalize();
    return out;
  }

  const title = (d) => d.title ? {text: d.title, subtitle: d.subtitle ? d.subtitle.split('\n') : undefined} : undefined;
  // Vega's SVG text has no paint-order, so a halo is a second copy under the text.
  const halo = (mark, t) => [{...mark, mark: {...mark.mark, stroke: t.canvas, strokeWidth: 5, strokeJoin: 'round'}}, mark];
  const num = (v) => JSON.stringify(v);
  const tickExpr = (d) => `datum.value + ${JSON.stringify(d.suffix || '')}`;

  function xAxis(d, field) {
    return {field, type: 'quantitative',
            scale: {type: d.scale || 'linear', domain: d.domain, nice: false, zero: false},
            axis: {values: d.ticks, labelExpr: tickExpr(d), grid: true, title: d.xTitle || null}};
  }

  function leftLabels(d, t, y) {
    const out = [];
    const two = d.rows.some(r => r.sub);
    out.push({transform: [{filter: 'datum.label'}],
              mark: {type: 'text', align: 'right', baseline: 'middle', x: -t.gap, dy: two ? -t.label * 0.5 : 0,
                     fontWeight: t.labelW},
              encoding: {y, text: {field: 'label'}}});
    if (two) {
      out.push({transform: [{filter: 'datum.sub && datum.label'}],
                mark: {type: 'text', align: 'right', baseline: 'middle', x: -t.gap, dy: t.small * 0.78,
                       color: t.muted, fontSize: t.small},
                encoding: {y, text: {field: 'sub'}}});
      out.push({transform: [{filter: 'datum.sub && !datum.label'}],
                mark: {type: 'text', align: 'right', baseline: 'middle', x: -t.gap, color: t.muted, fontSize: t.small},
                encoding: {y, text: {field: 'sub'}}});
    }
    return out;
  }

  const parityRule = (d, t) => ({mark: {type: 'rule', color: t.parityC, strokeWidth: t.parityW},
                                 encoding: {x: {datum: d.parity}}});

  // A horizontal dot plot: a row a subject, filled, hollow or loss dots, an
  // optional faint range a row, a parity rule, every dot labelled with its value.
  function dot(d, t) {
    let pos = -1, prev;
    const rows = d.rows.map((r) => {
      if (r.group !== prev) pos += pos < 0 ? 1 : 1 + (d.groupGap ?? 0);
      else pos += 1;
      prev = r.group;
      return {...r, pos};
    });
    const span = pos + 1.1;
    const y = {field: 'pos', type: 'quantitative', axis: null,
               scale: {domain: [-0.55, pos + 0.55], reverse: true, nice: false, zero: false}};
    const x = xAxis(d, 'value');
    const series = d.series.map(s => ({...s, ink: t[s.color] || s.color}));
    const names = series.map(s => s.name);
    const used = series.filter(s => s.shown && rows.some(r => r.series === s.key)).map(s => s.name);
    const legend = used.length < 2 ? null : {values: used};
    const named = rows.map(r => ({...r, series: names[series.findIndex(s => s.key === r.series)]}));
    const fill = {field: 'series', type: 'nominal', legend,
                  scale: {domain: names, range: series.map(s => s.hollow ? t.canvas : s.ink)}};
    const stroke = {field: 'series', type: 'nominal', legend,
                    scale: {domain: names, range: series.map(s => s.ink)}};
    const layer = [];
    if (named.some(r => r.lo != null)) {
      layer.push({transform: [{filter: 'datum.lo != null'}],
                  mark: {type: 'rule', strokeWidth: t.rangeW, strokeCap: 'round', color: t.range},
                  encoding: {y, x: {...x, field: 'lo'}, x2: {field: 'hi'}}});
    }
    if (d.parity != null) layer.push(parityRule(d, t));
    if (d.stems) {
      layer.push({mark: {type: 'rule', strokeWidth: t.stemW},
                  encoding: {y, x, x2: {datum: d.parity ?? d.domain[0]}, stroke}});
    }
    layer.push({mark: {type: 'point', shape: 'circle', size: t.pt, strokeWidth: 1.8, opacity: 1},
                encoding: {y, x, fill, stroke}});
    const value = (side) => ({
      transform: [{filter: side === 'left' ? 'datum.side == "left"' : 'datum.side != "left"'}],
      mark: {type: 'text', align: side === 'left' ? 'right' : 'left', baseline: 'middle',
             dx: side === 'left' ? -t.pad : t.pad, fontWeight: t.valueW, fontSize: t.value},
      encoding: {y, x, text: {field: 'text'}, color: {condition: {test: 'datum.loss', value: t.loss}, value: t.ink}}});
    layer.push(...halo(value('right'), t), ...halo(value('left'), t));
    if (d.rangeLabels) {
      const high = {transform: [{filter: 'datum.hiText'}],
                    mark: {type: 'text', align: 'left', baseline: 'middle', dx: t.rangeW * 0.5 + t.labelGap,
                           fontSize: t.small, color: t.muted},
                    encoding: {y, x: {...x, field: 'hiPos'}, text: {field: 'hiText'}}};
      const low = {transform: [{filter: 'datum.loText'}],
                   mark: {type: 'text', align: 'left', baseline: 'top', dy: t.rangeW * 0.5 + 3, fontSize: t.small, color: t.loss},
                   encoding: {y, x: {...x, field: 'lo'}, text: {field: 'loText'}}};
      layer.push(...halo(high, t), ...halo(low, t));
    }
    layer.push(...leftLabels({rows: named}, t, y));
    if (d.alignLabel) {
      layer.push({data: {values: [{pos: 0, t: d.alignLabel}]},
                  mark: {type: 'text', align: 'right', baseline: 'middle', x: -t.gap, opacity: 0, fontWeight: t.labelW},
                  encoding: {y, text: {field: 't'}}});
    }
    return svg({width: t.w, height: t.row * span, data: {values: named}, title: title(d), layer}, t);
  }

  // A dumbbell: where each subject started, where it is now, and a reference tick.
  function dumbbell(d, t) {
    const rows = d.rows.map((r, i) => ({...r, i}));
    const y = {field: 'i', type: 'ordinal', axis: null, scale: {paddingOuter: 0.45}};
    const x = xAxis(d, 'b');
    const enc = (f) => ({...x, field: f});
    const loss = {condition: {test: 'datum.loss', value: t.loss}, value: t.ink};
    const label = (f, txt, cond, align, dx, colour, weight) => ({
      transform: [{filter: cond}],
      mark: {type: 'text', align, baseline: 'middle', dx, fontWeight: weight, fontSize: t.value,
             ...(typeof colour === 'string' ? {color: colour} : {})},
      encoding: {y, x: enc(f), text: {field: txt}, ...(typeof colour === 'string' ? {} : {color: colour})}});
    const layer = [];
    if (d.parity != null) layer.push(parityRule(d, t));
    layer.push({mark: {type: 'rule', strokeWidth: t.stemW + 1, color: t.range, strokeCap: 'round'},
                encoding: {y, x: enc('a'), x2: {field: 'b'}}});
    if (rows.some(r => r.ref != null)) {
      layer.push({transform: [{filter: 'datum.ref != null'}],
                  mark: {type: 'tick', orient: 'vertical', color: t.ink, thickness: 2, size: t.row * 0.5},
                  encoding: {y, x: enc('ref')}});
      layer.push({transform: [{filter: 'datum.reftext'}],
                  mark: {type: 'text', baseline: 'top', dy: t.row * 0.25 + 2, fontSize: t.small, color: t.muted},
                  encoding: {y, x: enc('ref'), text: {field: 'reftext'}}});
    }
    layer.push(
      {mark: {type: 'point', shape: 'circle', size: t.pt, strokeWidth: 1.8, opacity: 1, fill: t.canvas, stroke: t.muted},
       encoding: {y, x: enc('a')}},
      {mark: {type: 'point', shape: 'circle', size: t.pt, strokeWidth: 1.8, opacity: 1, filled: true},
       encoding: {y, x: enc('b'), color: {condition: {test: 'datum.loss', value: t.loss}, value: t.c1}}},
      ...halo(label('b', 'btext', 'datum.bside == "left"', 'right', -t.pad, loss, t.valueW), t),
      ...halo(label('b', 'btext', 'datum.bside != "left"', 'left', t.pad, loss, t.valueW), t),
      ...halo(label('a', 'atext', 'datum.a >= datum.b', 'left', t.pad, t.muted, 400), t),
      ...halo(label('a', 'atext', 'datum.a < datum.b', 'right', -t.pad, t.muted, 400), t),
      ...leftLabels(d, t, y),
    );
    for (const note of d.notes || []) {
      layer.push({data: {values: [{...note, i: 0}]},
                  mark: {type: 'text', align: 'center', baseline: 'bottom', dy: -t.row * 0.34,
                         fontSize: t.small, color: note.ink ? t.ink : t.muted, fontWeight: note.ink ? t.valueW : 400},
                  encoding: {y, x: {...x, field: 'x'}, text: {field: 'text'}}});
    }
    return svg({width: t.w, height: t.row * rows.length, data: {values: rows}, title: title(d), layer}, t);
  }

  // A table of numbers as colour. Python sets each cell's fill and text colour,
  // so text contrast is measured, not guessed from a threshold.
  function heat(d, t) {
    const cells = d.rows.flatMap((r, i) => d.cols.map((c, j) => ({i, label: r.label, sub: r.sub || '', col: c,
      text: r.texts[j], fill: r.fills[j], ink: r.inks[j]})));
    const y = {field: 'i', type: 'ordinal', axis: null};
    const labels = d.cols.map((c, j) => `datum.value == ${num(c)} ? ${num(d.colLabels[j])}`).join(' : ') + ' : datum.value';
    const x = {field: 'col', type: 'ordinal', sort: d.cols, title: d.xTitle || null,
               axis: {orient: 'top', grid: false, labelExpr: labels}};
    const first = `datum.col == ${num(d.cols[0])}`;
    return svg({
      width: {step: t.cell}, height: {step: t.row * 0.82}, data: {values: cells}, title: title(d),
      layer: [
        {mark: {type: 'rect', cornerRadius: 4, stroke: t.canvas, strokeWidth: 3},
         encoding: {y, x, color: {field: 'fill', type: 'nominal', scale: null, legend: null}}},
        {mark: {type: 'text', fontSize: t.value, fontWeight: t.valueW, baseline: 'middle'},
         encoding: {y, x, text: {field: 'text'}, color: {field: 'ink', type: 'nominal', scale: null, legend: null}}},
        {transform: [{filter: first}],
         mark: {type: 'text', align: 'right', baseline: 'middle', x: -t.gap,
                dy: d.rows.some(r => r.sub) ? -t.label * 0.5 : 0, fontWeight: t.labelW},
         encoding: {y, text: {field: 'label'}}},
        {transform: [{filter: `${first} && datum.sub`}],
         mark: {type: 'text', align: 'right', baseline: 'middle', x: -t.gap, dy: t.small * 0.78, color: t.muted, fontSize: t.small},
         encoding: {y, text: {field: 'sub'}}},
      ],
    }, t);
  }

  // Every text's box, every dot's box and the canvas, in the SVG's own px, for the lint.
  async function measure(markup) {
    const host = document.getElementById('o');
    host.innerHTML = markup;
    await document.fonts.ready;
    const root = host.querySelector('svg');
    const at = root.getBoundingClientRect();
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return {x: r.x - at.x, y: r.y - at.y, w: r.width, h: r.height};
    };
    const texts = [...root.querySelectorAll('text')]
      .filter(el => getComputedStyle(el).opacity !== '0' && el.getAttribute('opacity') !== '0')
      .map(el => ({text: el.textContent, halo: el.hasAttribute('stroke'), ...box(el)}));
    const dots = [...root.querySelectorAll('.mark-symbol path')].map(box);
    const out = {texts, dots, width: at.width, height: at.height};
    host.innerHTML = '';
    return out;
  }

  window.chart = {dot, dumbbell, heat, measure};
})();
