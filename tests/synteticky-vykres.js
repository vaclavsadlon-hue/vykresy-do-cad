/* Testovací "ručně kreslený" půdorys 12 × 8 m v M 1:100 při 300 DPI
   (zažloutlý papír se stínem, roztřesené čáry, natočení listu).
   Použití v konzoli prohlížeče:  await import('./tests/synteticky-vykres.js') */
'use strict';

window.makeTest = (rotDeg = 1.2) => {
  const W = 3000, H = 2100, c = Vec.makeCanvas(W, H), g = c.getContext('2d');
  const grd = g.createLinearGradient(0, 0, W, H);
  grd.addColorStop(0, '#efe6c8'); grd.addColorStop(1, '#b8ad8e');
  g.fillStyle = grd; g.fillRect(0, 0, W, H);
  g.translate(W / 2, H / 2); g.rotate(rotDeg * Math.PI / 180); g.translate(-W / 2, -H / 2);
  let seed = 1; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const wob = (x1, y1, x2, y2, w) => {
    g.lineWidth = w; g.lineCap = 'butt'; g.strokeStyle = '#2a2a33'; g.beginPath();
    const n = 30;
    for (let i = 0; i <= n; i++) {
      const t = i / n, x = x1 + (x2 - x1) * t + (rnd() - 0.5) * 1.5, y = y1 + (y2 - y1) * t + (rnd() - 0.5) * 1.5;
      i ? g.lineTo(x, y) : g.moveTo(x, y);
    }
    g.stroke();
  };
  const m = 118.11, ox = 500, oy = 400;                 // 1 m = 118,11 px
  const P = (x, y) => [ox + x * m, oy + y * m];
  const wall = (a, b, t) => { const A = P(...a), B = P(...b); wob(A[0], A[1], B[0], B[1], t * m); };
  wall([-0.225, 0], [12.225, 0], 0.45); wall([12, 0], [12, 8], 0.45);
  wall([12.225, 8], [-0.225, 8], 0.45); wall([0, 8], [0, 0], 0.45);
  wall([5, 0], [5, 8], 0.15); wall([5, 4.5], [12, 4.5], 0.15);
  const k1 = P(0, -1.2), k2 = P(12, -1.2);
  wob(k1[0], k1[1], k2[0], k2[1], 3);
  for (const k of [k1, k2]) wob(k[0] - 12, k[1] + 12, k[0] + 12, k[1] - 12, 3);
  g.fillStyle = '#2a2a33'; g.textAlign = 'center';
  g.font = '60px cursive'; g.fillText('1200', (k1[0] + k2[0]) / 2, k1[1] - 15);
  g.font = '70px cursive';
  g.fillText('Obývací pokoj', ...P(2.5, 4)); g.fillText('Kuchyň', ...P(8.5, 2.2)); g.fillText('Ložnice', ...P(8.5, 6.3));
  g.font = '50px cursive'; g.fillText('28,5 m²', ...P(2.5, 4.6));
  wob(...P(1, 1), ...P(3, 2.5), 3);
  return c;
};

/** Výsledek, jaký by vrátil Claude (pro test exportu bez API klíče). */
window.fakeAi = () => {
  const m = 118.11, ox = 500, oy = 400, P = (x, y) => [ox + x * m, oy + y * m];
  const [x1, y1] = P(0, -1.2), [x2, y2] = P(12, -1.2);
  return {
    drawing: { type: 'pudorys', title: 'Půdorys přízemí', scale_text: 'M 1:100', scale_denominator: 100, dimension_unit: 'cm', floor_or_level: '1.NP', summary: 'Test' },
    title_block: { project: 'Rodinný dům Test', investor: 'Jan Novák', location: 'Brno', author: 'Ing. Dvořák', drawn_by: '', date: '1978', drawing_number: '3', part: 'stavební', stage: '', other: [] },
    texts: [
      { text: 'Obývací pokoj', x: P(2.5, 4)[0], y: P(2.5, 4)[1] - 25, height_px: 50, angle_deg: 0, category: 'room_name', confidence: 'high' },
      { text: 'Kuchyň', x: P(8.5, 2.2)[0], y: P(8.5, 2.2)[1] - 25, height_px: 50, angle_deg: 0, category: 'room_name', confidence: 'high' },
      { text: 'Ložnice', x: P(8.5, 6.3)[0], y: P(8.5, 6.3)[1] - 25, height_px: 50, angle_deg: 0, category: 'room_name', confidence: 'medium' },
      { text: '28,5 m²', x: P(2.5, 4.6)[0], y: P(2.5, 4.6)[1] - 18, height_px: 36, angle_deg: 0, category: 'area', confidence: 'high' },
    ],
    dimensions: [
      { value_text: '1200', value_mm: 12000, x1, y1, x2, y2, text_x: (x1 + x2) / 2, text_y: y1 - 35, confidence: 'high' },
      { value_text: '500', value_mm: 5000, x1: P(0, 8.8)[0], y1: P(0, 8.8)[1], x2: P(5, 8.8)[0], y2: P(5, 8.8)[1], text_x: P(2.5, 8.8)[0], text_y: P(2.5, 8.8)[1] - 30, confidence: 'high' },
      { value_text: '700', value_mm: 7000, x1: P(5, 8.8)[0], y1: P(5, 8.8)[1], x2: P(12, 8.8)[0], y2: P(12, 8.8)[1], text_x: P(8.5, 8.8)[0], text_y: P(8.5, 8.8)[1] - 30, confidence: 'high' },
    ],
    rooms: [
      { number: '101', name: 'Obývací pokoj', area_m2: 28.5, floor_finish: 'parkety', height_text: '2,60', label_x: P(2.5, 4)[0], label_y: P(2.5, 4)[1] },
      { number: '102', name: 'Kuchyň', area_m2: 14.2, floor_finish: 'dlažba', height_text: '2,60', label_x: P(8.5, 2.2)[0], label_y: P(8.5, 2.2)[1] },
    ],
    openings: [{ kind: 'door', label: '80/197', x1: P(5, 2)[0], y1: P(5, 2)[1], x2: P(5, 2.8)[0], y2: P(5, 2.8)[1], width_mm: 800, height_mm: 1970, note: '' }],
    lines: [{ kind: 'stairs', x1: P(1, 1)[0], y1: P(1, 1)[1], x2: P(3, 2.5)[0], y2: P(3, 2.5)[1] }],
    warnings: ['Testovací upozornění: skvrna v pravém dolním rohu.'],
  };
};
