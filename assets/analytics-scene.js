/* Local, metre-based tactical diagram. Draw only the samples supplied by the timeline. */
(function (root) {
  'use strict';
  const TAU = Math.PI * 2;
  const DEG = Math.PI / 180;
  const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
  const initial = { mode: 'orbit', yaw: -9 * DEG, elevation: 53 * DEG, zoom: 1, focus:null };
  const defaultView = sport => sport === 'volleyball' ?
    { ...initial, yaw: -64 * DEG, elevation: 44 * DEG } : initial;
  const unit = n => Number.isFinite(n) && n >= 0 && n <= 1;
  const visible = p => !!p && p.visible !== false && !['hidden', 'missing', 'occluded'].includes(p.visibility)
    && unit(p.x) && unit(p.y);

  const {courts} = typeof module !== 'undefined' && module.exports ?
    require('./analytics-model.js') : root.JETTAnalyticsModel;
  // FIBA Official Basketball Rules 2024, Art. 2 and Diagram 1 (metres).
  // https://assets.fiba.basketball/image/upload/documents-corporate-fiba-official-rules-2024-v10a.pdf#page=7
  const court = { ...courts.basketball, rimOffset: 1.575, rimHeight: 3.05, three: 6.75 };
  const half = court.length / 2, side = court.width / 2;
  function rectangle(half, side) {
    return [[-half,-side], [half,-side], [half,side], [-half,side]];
  }

  // World u is the long axis. JETT X runs across the court, Y from one baseline to the other.
  // Orthographic overhead view, perspective elsewhere. The inverse intersects a ray with z=0.
  function camera(width, height, options) {
    const view = { ...defaultView(options?.sport), ...options };
    const sport = view.sport || 'basketball';
    const field = courts[sport];
    const apron = sport === 'football' ? 3 : sport === 'volleyball' ? 1.85 : view.mode==='top' ? 1 : .68;
    const deck = rectangle(field.length/2 + apron, field.width/2 + apron);
    const top = view.mode === 'top';
    // In overhead view, keep the serving end below the net and the attacking
    // goal at the right, matching the existing manual event forms.
    const yaw = (top ? 0 : view.yaw) + (sport === 'volleyball' ? Math.PI/2 : 0);
    const tilt = top ? Math.PI / 2 : view.elevation;
    const c = Math.cos(yaw), s = Math.sin(yaw), sin = Math.sin(tilt), cos = Math.cos(tilt);
    const invDistance = top ? 0 : court.length / (54 * field.length);
    function project(u, v, z = 0) {
      const across = u * c - v * s, along = u * s + v * c;
      const depth = along * cos + z * sin;
      const k = 1 / (1 - depth * invDistance);
      return { x: across * k, y: (along * sin - z * cos) * k, depth, k };
    }
    const bounds = deck.flatMap(([u, v]) => [project(u, v), project(u, v, -.32)]);
    for (const end of [-1, 1]) {
      if (sport === 'basketball') {
        bounds.push(project(end * 14.75, 0, 3.3));
        for (const v of [-.90, .90]) bounds.push(project(end * 12.8, v, 3.95));
      } else if (sport === 'football') {
        for (const v of [-3.66,3.66]) bounds.push(project(end*(field.length/2+2), v, 2.44));
      } else if (sport === 'volleyball') {
        bounds.push(project(0, end*5.5, 2.55), project(0, end*4.5, 3.23));
      }
    }
    const minX = Math.min(...bounds.map(p => p.x)), maxX = Math.max(...bounds.map(p => p.x));
    const minY = Math.min(...bounds.map(p => p.y)), maxY = Math.max(...bounds.map(p => p.y));
    const inset = clamp(Math.min(width, height) * (top && sport==='basketball' ? .026 : .055), 8, 36);
    const scale = Math.max(1, Math.min((width - 2 * inset) / (maxX - minX),
      (height - 2 * inset) / (maxY - minY))) * view.zoom;
    // Keep the original screen position of the chosen ground point while
    // magnifying the space around it. The same origin drives click-to-correct.
    let cx = (width - (maxX + minX) * scale) / 2, cy = (height - (maxY + minY) * scale) / 2;
    if (view.zoom > 1 && visible(view.focus)) {
      const anchor = project((view.focus.y - .5) * field.length, (.5 - view.focus.x) * field.width);
      if(top && view.following && sport==='basketball'){
        // Pan towards the subject, stopping at the edges of the floor.
        const u=Math.max(0,(field.length/2+1)*scale-width/2);
        const v=Math.max(0,(field.width/2+.9)*scale-height/2);
        cx-=clamp(anchor.x*scale,-u,u);
        cy-=clamp((anchor.y-.6)*scale,-v-Math.min(.9*scale,v),v);
      }else{
        const offset = scale * (1 - 1 / view.zoom);
        cx += ((maxX + minX) / 2 - anchor.x) * offset;
        cy += ((maxY + minY) / 2 - anchor.y) * offset;
      }
    }
    function world(u, v, z) {
      const p = project(u, v, z);
      return { x: cx + p.x * scale, y: cy + p.y * scale, depth: p.depth, scale: p.k * scale };
    }
    const point = (p, z = 0) => world((p.y - .5) * field.length, (.5 - p.x) * field.width, z);
    function ground(x, y) {
      const h = (y - cy) / scale;
      const along = h / (sin + h * cos * invDistance);
      const across = (x - cx) / scale * (1 - along * cos * invDistance);
      const px = .5 - (along * c - across * s) / field.width;
      const py = .5 + (across * c + along * s) / field.length;
      if (!(px >= -1e-9 && px <= 1 + 1e-9 && py >= -1e-9 && py <= 1 + 1e-9)) return null;
      return { x: clamp(px, 0, 1), y: clamp(py, 0, 1) };
    }
    return { world, point, ground, scale, top, field, sport, deck };
  }

  function path(ctx, points, stroke, width, fill, closed) {
    ctx.beginPath();
    for (let i = 0; i < points.length; i++) {
      const { x, y } = points[i];
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    if (closed) ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = width; ctx.stroke(); }
  }
  function disc(ctx, p, r, fill, stroke, width = 1) {
    ctx.beginPath();
    ctx.arc(p.x, p.y, r, 0, TAU);
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = width; ctx.stroke(); }
  }
  function arc(project, u, v, radius, a = 0, b = TAU, z = 0) {
    const steps = Math.ceil(18 * (b - a));
    return Array.from({ length: steps + 1 }, (_, i) => {
      const angle = a + (b - a) * i / steps;
      return project(u + radius * Math.cos(angle), v + radius * Math.sin(angle), z);
    });
  }

  function drawCourt(ctx, cam, width, height) {
    const { world, scale, deck } = cam;
    const surface = deck.map(([u, v]) => world(u, v));
    const bottom = deck.map(([u, v]) => world(u, v, -.32));
    const rim = Math.max(.75, scale * .05);
    const line = '#c2d6e6', secondary = '#9fb6ca';
    ctx.save();
    ctx.lineJoin = 'round';
    const shade = ctx.createRadialGradient(width / 2, height / 2, 0, width / 2, height / 2, width * .59);
    shade.addColorStop(0, '#203855');
    shade.addColorStop(1, '#101d30');
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, width, height);
    ctx.save();
    ctx.shadowColor = '#000b';
    ctx.shadowBlur = scale * .85;
    ctx.shadowOffsetY = scale * .55;
    path(ctx, bottom, null, 0, '#061321', true);
    ctx.restore();
    for (let i = 0; i < 4; i++) {
      const j = (i + 1) % 4;
      path(ctx, [surface[i], surface[j], bottom[j], bottom[i]], '#1b334a', .8, '#1d3b57', true);
    }
    path(ctx, surface, '#52708d', .9,
      cam.sport === 'football' ? '#205451' : cam.sport === 'volleyball' ? '#21697a' : '#29465f', true);
    if (cam.sport !== 'basketball') {
      if (cam.sport === 'football') drawFootball(ctx, cam);
      if (cam.sport === 'volleyball') drawVolleyball(ctx, cam);
      ctx.restore();
      return;
    }
    const floor = ctx.createLinearGradient(0, 0, 0, height);
    floor.addColorStop(0, '#496884');
    floor.addColorStop(1, '#334f6a');
    const boundary = [[-half, -side], [half, -side], [half, side], [-half, side]].map(([u, v]) => world(u, v));
    path(ctx, boundary, null, 0, floor, true);
    // Subtle alternating boards at fixed physical intervals.
    for (let i = 0; i < 50; i++) {
      const v = -side + i * .30;
      path(ctx, [world(-half, v), world(half, v), world(half, v + .3), world(-half, v + .3)],
        null, 0, i % 2 ? '#ffffff05' : '#00000004', true);
      for (let u = -13.9 + (i % 3) * 1.1; u < half; u += 3.3)
        path(ctx, [world(u, v), world(u, v + .30)], '#172f4a33', .5);
    }
    path(ctx, [world(0, -side), world(0, side)], line, rim);
    path(ctx, arc(world, 0, 0, 1.8), line, rim, '#324f68', true);
    // Existing JETT symbol, flattened on the floor so it turns with the view.
    const symbol = [
      [[183,85],[616,85],[572,151],[334,151]],
      [[408,182],[520,182],[417,341],[384,380],[345,405],[294,420],[250,424],
        [82,424],[153,352],[293,352],[331,346],[354,332],[373,309],[454,183]],
      [[112,242],[344,242],[326,260],[76,260]], [[76,287],[315,287],[297,304],[38,304]]
    ];
    for (const part of symbol) path(ctx, part.map(([x,y]) => world((x-327)/262, (y-255)/262)), null, 0, '#afc9dc', true);

    for (const end of [-1, 1]) {
      const local = (u, v, z = 0) => world(end * (half - u), v, z);
      const theta = Math.asin((side - .9) / court.three);
      const three = [local(0, -6.6), ...arc(local, court.rimOffset, 0, court.three, -theta, theta), local(0, 6.6)];
      path(ctx, three, line, rim, '#2948644d');
      path(ctx, [local(0, -2.45), local(5.8, -2.45), local(5.8, 2.45), local(0, 2.45)], line, rim, '#233f5a99');
      path(ctx, arc(local, 5.8, 0, 1.8, -Math.PI/2, Math.PI/2), line, rim);
      path(ctx, [local(1.2, -1.3), ...arc(local, court.rimOffset, 0, 1.3, -Math.PI/2, Math.PI/2), local(1.2, 1.3)], secondary, rim);
      for (const s of [-1, 1]) {
        for (const u of [1.75, 2.6, 3, 3.85, 4.7])
          path(ctx, [local(u, s * 2.45), local(u, s * 2.58)], secondary, rim);
        path(ctx, [local(8.325, s * side), local(8.325, s * (side + .32))], secondary, rim);
      }
    }
    path(ctx, boundary, '#deebf5', rim * 1.3, null, true);
    ctx.restore();
  }

  // FIFA stadium guidelines 5.3 (recommended 105 x 68 m); IFAB Law 1.
  // https://publications.fifa.com/fr/football-stadiums-guidelines/technical-guideline/stadium-guidelines/pitch-dimensions-and-surrounding-areas
  // https://www.theifab.com/laws/latest/the-field-of-play/
  function drawFootball(ctx, {field, world, scale, top}) {
    const half = field.length/2, side = field.width/2;
    const line = '#e5f8eddf', stroke = Math.max(.85, scale*.12);
    for (let i=0; i<14; i++) {
      const a = -half + i*field.length/14, b = a + field.length/14;
      path(ctx, [world(a,-side),world(b,-side),world(b,side),world(a,side)],
        null, 0, i%2 ? '#317666' : '#2e6c5e', true);
    }
    path(ctx, rectangle(half,side).map(([u,v])=>world(u,v)), line, stroke, null, true);
    path(ctx, [world(0,-side), world(0,side)], line, stroke);
    path(ctx, arc(world,0,0,9.15), line, stroke);
    disc(ctx, world(0,0), Math.max(1.3, scale*.16), line);
    for (const end of [-1,1]) {
      const local = (u,v,z=0) => world(end*(half-u),v,z);
      for (const depth of [16.5,5.5]) {
        const edge = 3.66 + depth;
        path(ctx, [local(0,-edge),local(depth,-edge),local(depth,edge),local(0,edge)], line, stroke);
      }
      const angle = Math.acos((16.5-11)/9.15);
      path(ctx, arc(local,11,0,9.15,-angle,angle), line, stroke);
      disc(ctx, local(11,0), Math.max(1.3, scale*.16), line);
      for (const s of [-1,1]) {
        path(ctx, arc((u,v)=>local(u,s*(side-v)),0,0,1,0,Math.PI/2),line,stroke);
        if (!top) {
          path(ctx, [local(0,s*side),local(0,s*side,1.5)], '#f8f9ef', .95);
          path(ctx, [local(0,s*side,1.5),local(.65,s*side,1.26),local(0,s*side,.98)], null,0,'#ffce80',true);
        }
      }
      // Transparent goal roof and rear supports. The posts are on the goal line.
      path(ctx, [local(0,-3.66,2.44),local(-2,-3.66,2.44),local(-2,3.66,2.44),local(0,3.66,2.44)],
        '#b2cbca',stroke,'#def6f448',true);
      for (const s of [-1,1]) {
        if (!top) path(ctx,[local(0,s*3.66),local(-2,s*3.66),local(-2,s*3.66,2.44)],'#bfd9da',stroke);
      }
      path(ctx, [local(0,-3.66),local(0,-3.66,2.44),local(0,3.66,2.44),local(0,3.66)],
        '#fff',Math.max(1.75,stroke*1.25));
    }
  }

  // FIVB 2025–2028 rules 1–2. Use the men's net height as a diagram reference.
  // https://www.fivb.com/wp-content/uploads/2025/01/FIVB-Volleyball_Rules2025_2028-EN-v05.pdf
  function drawVolleyball(ctx, {field, world, scale, top}) {
    const half = field.length/2, side = field.width/2;
    const line = '#fff5ed', stroke = Math.max(.85, scale*.05);
    path(ctx, rectangle(half,side).map(([u,v])=>world(u,v)), line,stroke,'#bd7557',true);
    path(ctx, rectangle(3,side).map(([u,v])=>world(u,v)), null,0,'#e7a67a65',true);
    for (const end of [-1,1]) {
      const u = end * (3-.025);
      path(ctx,[world(u,-side),world(u,side)],line,stroke);
      for (const s of [-1,1]) {
        for (let i=0; i<5; i++) {
          const v = side+.2+i*.35;
          path(ctx,[world(u,s*v),world(u,s*(v+.15))],line,stroke);
        }
        path(ctx,[world(end*(half+.2),s*side),world(end*(half+.35),s*side)],line,stroke);
      }
    }
    path(ctx,[world(0,-side),world(0,side)],line,stroke);
    const net = 2.43;
    if (!top) {
      path(ctx,[world(0,-5,net),world(0,5,net),world(0,5,net-1),world(0,-5,net-1)],null,0,'#0c203732',true);
      for (let i=-50; i<=50; i++)
        path(ctx,[world(0,i/10,net),world(0,i/10,net-1)],'#091d3142',.55);
      for (let i=1; i<10; i++)
        path(ctx,[world(0,-5,net-i/10),world(0,5,net-i/10)],'#091d3142',.55);
      path(ctx,[world(0,-5,net-1),world(0,5,net-1)],'#effbffc0',stroke);
    }
    path(ctx,[world(0,-5.5,net),world(0,5.5,net)],'#fff',stroke*1.4);
    for (const s of [-1,1]) {
      if (!top) {
        path(ctx,[world(0,5.5*s),world(0,5.5*s,2.55)],'#143255',stroke*3);
        path(ctx,[world(0,side*s,net-1),world(0,side*s,net)],line,stroke);
        for (let i=0; i<8; i++)
          path(ctx,[world(0,side*s,net+i/10),world(0,side*s,net+(i+1)/10)],
            i%2 ? '#ff7654' : '#fff',Math.max(1.2,stroke));
      }
      disc(ctx, world(0,5.5*s,2.55),Math.max(1.9,stroke*1.8),'#95bcd7','#243e5c');
    }
  }

  function drawBasket(ctx, cam, end) {
    const at = (u, v, z) => cam.world(end * (half - u), v, z);
    const rim = court.rimHeight, u = court.rimOffset;
    const thickness = Math.max(1, cam.scale * .08);
    ctx.save();
    ctx.lineJoin = ctx.lineCap = 'round';
    if (!cam.top) {
      const post = [at(-.45, 0, 0), at(-.45, 0, 2.65), at(.45, 0, 3.24), at(1.2, 0, 3.24)];
      path(ctx, post, '#192f47', thickness * 3.3);
      path(ctx, post, '#7392ac', thickness * 1.7);
      path(ctx, [at(-.45, 0, 0), at(-.45, 0, 1.65)], '#243a57', thickness * 4);
      path(ctx, [at(1.2,-.9,2.9), at(1.2,.9,2.9), at(1.2,.9,3.95), at(1.2,-.9,3.95)],
        '#cfe9f8', thickness, '#a6cfe463', true);
      path(ctx, [at(1.2,-.295,3.05), at(1.2,-.295,3.5), at(1.2,.295,3.5), at(1.2,.295,3.05)],
        '#fff', thickness * .62, null, true);
      for (let i = 0; i < 8; i++) {
        const a = i * TAU / 8;
        path(ctx, [at(u + .225 * Math.cos(a), .225 * Math.sin(a), rim),
          at(u + .14 * Math.cos(a + .55), .14 * Math.sin(a + .55), rim - .42)], '#eff8ffba', .65);
      }
      path(ctx, arc(at, u, 0, .14, 0, TAU, rim - .42), '#eff8ffba', .7);
    }
    path(ctx, [at(1.2, -.9, 2.9), at(1.2, .9, 2.9)], '#e3f1fc', thickness * 1.25);
    path(ctx, [at(1.2, 0, rim), at(u - .225, 0, rim)], '#ff8452', thickness);
    const hoop = arc(at, u, 0, .225, 0, TAU, rim);
    path(ctx, hoop, '#843f22', thickness * 1.6);
    path(ctx, hoop, '#ff9461', thickness);
    ctx.restore();
  }

  function trail(ctx, cam, points, color, selected) {
    if (!Array.isArray(points)) return;
    ctx.save();
    ctx.lineCap = 'round';
    let distance = 0;
    for (let i = 1; i < points.length; i++) {
      const a = points[i-1], b = points[i];
      if (!visible(a) || !visible(b)) { distance = 0; continue; }
      const p = cam.point(a), q = cam.point(b);
      const estimate = a.estimated || b.estimated;
      ctx.globalAlpha = (.28 + .68 * i / points.length) * (estimate ? .7 : 1);
      ctx.setLineDash(estimate ? [4, 6] : []);
      // Keep gaps visible even if adjacent observations are less than one dash apart.
      ctx.lineDashOffset = distance;
      path(ctx, [p, q], color, selected ? 3.5 : 2.1);
      distance = estimate ? distance + Math.hypot(q.x - p.x, q.y - p.y) : 0;
    }
    ctx.restore();
  }

  function arrow(ctx, cam, a) {
    if (!visible(a?.from) || !visible(a?.to) || !['pass','run'].includes(a.type)) return;
    const p = cam.point(a.from, a.type==='pass' ? .34 : 0), q = cam.point(a.to,.34);
    const dx = q.x - p.x, dy = q.y - p.y;
    // End ahead of the marker rim so the arrowhead stays visible under the labels.
    const len = Math.hypot(dx,dy) - clamp(q.scale*.63,8.6,26) - (a.to.selected ? 7 : 3);
    if (len < 6) return;
    const size = Math.min(len * .36, clamp(cam.scale * .52, 7, 15));
    const color = a.color || (a.type === 'pass' ? '#ffcd79' : '#abefe4');
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(Math.atan2(dy, dx));
    if (a.type === 'pass' || a.estimated || a.from.estimated || a.to.estimated) ctx.setLineDash([5, 4]);
    path(ctx, [{x:0,y:0},{x:len - .7 * size,y:0}], color, 2);
    path(ctx, [{x:len,y:0},{x:len-size,y:-.48*size},{x:len-.78*size,y:0},{x:len-size,y:.48*size}], null, 0, color, true);
    ctx.restore();
  }

  function marker(ctx, cam, player, color, ball) {
    const floor = cam.point(player), p = cam.point(player, ball ? .18 : .34);
    const r = ball ? clamp(p.scale * .27, 4.3, 11) : clamp(p.scale * .63, 8.6, 26);
    const lift = cam.top ? 0 : r * .24;
    const { estimated, selected, heading } = player;
    ctx.save();
    ctx.fillStyle = '#050f2080';
    ctx.beginPath();
    ctx.ellipse(floor.x + r * .12, floor.y + r * .24, r * 1.17, r * .69, 0, 0, TAU);
    ctx.fill();
    if (selected) disc(ctx, p, r + 4.5, '#f7d37d33', '#ffdb87', 2.1);
    if (player.pending) {
      ctx.save();ctx.setLineDash([3,3]);
      disc(ctx,p,r+2.4,'#ffcf790d','#ffd078',1.5);
      ctx.restore();
    }
    if (estimated) { ctx.globalAlpha = .68; ctx.setLineDash([3, 3]); }
    if (lift) disc(ctx, {x:p.x,y:p.y + lift}, r, '#182e4c', '#112139', 1);
    if (Number.isFinite(heading?.x) && Number.isFinite(heading?.y) && (heading.x || heading.y)) {
      const norm = Math.hypot(heading.x * cam.field.width, heading.y * cam.field.length);
      const head = cam.point({x:player.x + heading.x / norm, y:player.y + heading.y / norm}, .34);
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(Math.atan2(head.y-p.y, head.x-p.x));
      const gap = r + (selected ? 7 : 2);
      path(ctx, [{x:gap,y:-.38*r},{x:gap+.58*r,y:0},{x:gap,y:.38*r}], null, 0, selected ? '#ffdb87' : '#effaff', true);
      ctx.restore();
    }
    disc(ctx, p, r, color, estimated ? '#ffeeae' : '#f1faff', ball ? .85 : 1.4);
    const shine = ctx.createLinearGradient(0,p.y-r,0,p.y+r);
    shine.addColorStop(0, '#ffffff42');
    shine.addColorStop(.42, '#ffffff00');
    shine.addColorStop(1, '#07173656');
    disc(ctx, p, r - .7, shine);
    if (ball && cam.sport === 'football') {
      const points = Array.from({length:5}, (_,i) => {
        const a=i*TAU/5 - Math.PI/2;
        return {x:p.x+Math.cos(a)*r*.57, y:p.y+Math.sin(a)*r*.57};
      });
      path(ctx,points,null,0,'#152d44',true);
    } else if (ball && cam.sport === 'volleyball') {
      for (let i=0; i<3; i++) {
        const a=i*TAU/3;
        path(ctx,[p,{x:p.x+Math.cos(a+.5)*r*.53,y:p.y+Math.sin(a+.5)*r*.53},
          {x:p.x+Math.cos(a)*r,y:p.y+Math.sin(a)*r}],'#225295',Math.max(.9,r*.27));
      }
    } else if (ball) {
      path(ctx, [{x:p.x-r,y:p.y}, {x:p.x+r,y:p.y}], '#8c451c', .85);
      ctx.beginPath();
      ctx.ellipse(p.x, p.y, r * .47, r, 0, 0, TAU);
      ctx.stroke();
    } else {
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = '700 ' + Math.max(10, r * 1.10) + 'px system-ui, sans-serif';
      ctx.fillStyle = '#fff';
      ctx.shadowColor = '#172c4d';
      ctx.shadowBlur = 2;
      ctx.fillText(String(player.label ?? player.id ?? ''), p.x, p.y + .3, 1.65 * r);
    }
    ctx.restore();
    return { id: player.id, x: p.x, y: p.y, r: r + 3 };
  }

  // A hollow diamond with a caption distinguishes a recorded event from the
  // player discs and from manually observed ball positions.
  function locationMarker(ctx, cam, location, width, height, players) {
    const p=cam.point(location);
    const r=clamp(p.scale*.46,6,14), offset=clamp(p.scale*.63,9,26)+13;
    if (p.x<0 || p.y<0 || p.x>width || p.y>height) return;
    const obstacles=players.map(item=>cam.point(item,.34));
    const captions=[];
    for (const dx of [-1,1]) for (const dy of [-1,1]) {
      const x = p.x + (dx<0 ? -62-offset : offset);
      const y = p.y + (dy<0 ? -19-offset : offset);
      if (x<4 || y<4 || x+66>width || y+23>height) continue;
      const overlap = obstacles.filter(q=>Math.hypot(q.x-clamp(q.x,x,x+62),q.y-clamp(q.y,y,y+19))
        < clamp(q.scale*.63,8.6,26)+6).length;
      captions.push({x,y,overlap});
    }
    ctx.save();
    path(ctx, [{x:p.x,y:p.y-r},{x:p.x+r,y:p.y},{x:p.x,y:p.y+r},{x:p.x-r,y:p.y}],
      '#fff1b3',2,'#13253788',true);
    const caption=captions.find(c=>!c.overlap);
    if (!caption) { ctx.restore(); return; }
    const {x,y}=caption;
    path(ctx,[p,{x:x+31,y:y+10}],'#ffe299b8',1);
    ctx.fillStyle='#0b2135ec';
    ctx.fillRect(x,y,62,19);
    ctx.textAlign='center';
    ctx.textBaseline='middle';
    ctx.font='600 11px system-ui, sans-serif';
    ctx.fillStyle='#ffe299';
    ctx.fillText(location.label,x+31,y+9.5);
    ctx.restore();
  }

  function create(canvas, callbacks = {}) {
    const ctx = canvas.getContext('2d');
    const floor = canvas.ownerDocument.createElement('canvas'), floorCtx = floor.getContext('2d');
    const view = { ...initial };
    const arena=root.JETTAnalyticsArena?.create(canvas.ownerDocument);
    let following=false, focus=null, transition=0, blend=0, prior=0;
    const reduceMotion=root.matchMedia?.('(prefers-reduced-motion: reduce)');
    let width, height, dpr, cam, frame = {}, hits = [], drag = null, disposed = false;
    const style = { touchAction: canvas.style.touchAction, cursor: canvas.style.cursor };
    canvas.style.touchAction = 'none';

    function refreshView(){
      callbacks.onViewChange?.({...view,following});
    }
    function stopFollowing(){
      if(transition)root.cancelAnimationFrame(transition);
      following=false;focus=null;transition=blend=prior=0;
    }
    // Animate the lens only. Player and ball coordinates never depend on
    // animation-frame rate, easing or the previously opened video.
    function easeCamera(now){
      const target=following ? 1 : 0;
      const step=reduceMotion?.matches ? 1 : 1-Math.exp(-clamp(now-prior,0,50)/65);
      prior=now;
      blend+=(target-blend)*step;
      if(Math.abs(target-blend)<.006)blend=target;
      transition=blend===target ? 0 : root.requestAnimationFrame(easeCamera);
      if(!blend && !following)focus=null;
      cam=null;
      draw();
    }
    function follow(enabled){
      if(disposed || !arena || (frame.sport && frame.sport!=='basketball'))return;
      following=!!enabled;
      view.mode='top';view.zoom=1;view.focus=null;
      if(transition)root.cancelAnimationFrame(transition);
      prior=root.performance.now();
      easeCamera(prior);
      refreshView();
    }
    function draw() {
      if (disposed || !width || !height) return;
      const overhead=arena && view.mode==='top' && frame.sport==='basketball';
      if(overhead && following){
        const target=frame.players?.find(p=>p.selected && visible(p))
          || (frame.followBall && visible(frame.ball) ? frame.ball : null);
        if(target && (target.x!==focus?.x || target.y!==focus?.y)){
          focus={x:target.x,y:target.y};
          cam=null;
        }
      }
      const moving=overhead && (following || blend>0);
      if (!cam) {
        cam = camera(width, height, {...view, sport:frame.sport,
          ...(moving ? {zoom:1+.65*blend,focus,following:true} : {})});
        if(!moving){
          floorCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
          if(overhead)arena.floor(floorCtx,cam,width,height);
          else {
            drawCourt(floorCtx, cam, width, height);
            if (cam.sport === 'basketball')
              for (const end of [-1, 1]) drawBasket(floorCtx, cam, end);
          }
        }
      }
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      if(!moving)ctx.drawImage(floor, 0, 0);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if(moving)arena.floor(ctx,cam,width,height);
      const players = (frame.players || []).filter(visible)
        .sort((a, b) => (Number(!!a.selected) - Number(!!b.selected)) || (overhead ? b.x-a.x : cam.point(a).depth - cam.point(b).depth));
      const color = p => p.color || (p.team === 'B' ? '#f26343' : '#267cf5');
      for (const p of players) trail(ctx, cam, p.trail, color(p), p.selected);
      const ball=visible(frame.ball)?frame.ball:null;
      // Video cues are gestures, not court observations. They cannot affect
      // the edit surface, ball trail, 3D markers or camera following.
      const action=frame.simulated ? ball && frame.ballAction : !ball && frame.videoAction;
      const pose=overhead && action && !frame.editing ? arena.projectAction(cam,players,action) : null;
      if (ball) {
        ctx.save();
        if(pose){
          const point=cam.point(ball);
          ctx.translate(pose.ground.x-point.x,pose.ground.y-point.y);
        }
        trail(ctx,cam,ball.trail,'#ffb452');
        ctx.restore();
      }
      for (const a of frame.arrows || []) arrow(ctx, cam, a);
      if (visible(frame.shot)) {
        const p = cam.point(frame.shot), r = clamp(p.scale * .37, 6, 16);
        disc(ctx, p, r, '#ffd88c3d', '#ffe2ab', 1.8);
        disc(ctx, p, 2.5, '#fff0ca');
      }
      if (visible(frame.location)) locationMarker(ctx,cam,frame.location,width,height,players);
      if(overhead){
        ctx.save();
        for(const p of frame.ballMarks || []){
          if(!visible(p))continue;
          ctx.globalAlpha=Math.max(0,1-p.age/.65);
          disc(ctx,cam.point(p),clamp(cam.scale*.15,3,7),'#ff9437','#722f11',1);
        }
        ctx.restore();
        hits=arena.actors(ctx,cam,players,ball,frame.time || 0,pose);
      }else hits = players.map(p => marker(ctx, cam, p, color(p), false));
      if (!overhead && ball) {
        const fill = cam.sport==='football'?'#ecf5fa':cam.sport==='volleyball'?'#ffdf71':'#ff9f39';
        marker(ctx, cam, frame.ball, fill, true);
      }
      if (frame.simulated) {
        ctx.save();
        ctx.font = '600 11px system-ui, sans-serif';
        ctx.fillStyle = '#101d30ca';
        ctx.fillRect(9, 8, 62, 22);
        ctx.fillStyle = '#ffc97c';
        ctx.fillText('模拟轨迹', 17, 23);
        ctx.restore();
      }
    }
    function resize() {
      if (disposed) return;
      const w = canvas.clientWidth, h = canvas.clientHeight, ratio = clamp(root.devicePixelRatio || 1, 1, 2);
      if (w === width && h === height && dpr === ratio) return;
      width = w; height = h; dpr = ratio;
      canvas.width = floor.width = Math.round(width * dpr);
      canvas.height = floor.height = Math.round(height * dpr);
      cam = null;
      draw();
    }
    function change() {
      cam = null;
      draw();
      refreshView();
    }
    function zoom(factor, pointer) {
      if (disposed || !Number.isFinite(factor) || factor <= 0) return;
      if(following || blend){
        view.zoom=1+.65*blend;view.focus=focus;
        stopFollowing();
      }
      if (factor > 1 && frame.sport && (!pointer || view.zoom <= 1)) {
        const anchor = pointer && cam?.ground(pointer.x, pointer.y)
          || frame.players?.find(p => p.selected && visible(p));
        if (anchor) view.focus = {x:anchor.x, y:anchor.y};
      }
      view.zoom = clamp(view.zoom * factor, .7, 3);
      if (view.zoom <= 1) view.focus = null;
      change();
    }
    function setView(mode) {
      if (disposed || !['orbit', 'top', 'reset'].includes(mode)) return;
      stopFollowing();
      if (mode === 'reset') {
        Object.assign(view, defaultView(frame.sport));
        if(arena && frame.sport==='basketball')view.mode='top';
      }
      else view.mode = mode;
      change();
    }
    function position(e) {
      const box = canvas.getBoundingClientRect();
      return { x: (e.clientX - box.left) * width / box.width, y: (e.clientY - box.top) * height / box.height };
    }
    function hit(p) {
      for (let i = hits.length - 1; i >= 0; i--){
        const h=hits[i],y=h.head===undefined?h.y:clamp(p.y,h.head,h.y);
        if (Math.hypot(p.x - h.x, p.y - y) <= h.r) return h;
      }
    }
    function cursor(p) {
      canvas.style.cursor = drag?.moved ? 'grabbing' : frame.editing ? 'crosshair' : p && hit(p) ? 'pointer' : 'grab';
    }
    function down(e) {
      if (!cam || e.button !== 0 || drag) return;
      canvas.setPointerCapture(e.pointerId);
      drag = { ...position(e), id: e.pointerId, ...view, moved: false };
    }
    function move(e) {
      const p = position(e);
      if (!drag) { cursor(p); return; }
      if (e.pointerId !== drag.id) return;
      const dx = p.x - drag.x, dy = p.y - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) < 4) return;
      drag.moved = true;
      stopFollowing();
      view.mode = 'orbit';
      view.yaw = (drag.mode === 'top' ? 0 : drag.yaw) + dx * .009;
      view.elevation = clamp((drag.mode === 'top' ? 88 * DEG : drag.elevation) - dy * .008, 18 * DEG, 88 * DEG);
      cursor(p);
      change();
    }
    function up(e) {
      if (drag?.id !== e.pointerId) return;
      const p = position(e);
      const clicked = !drag.moved && Math.hypot(p.x - drag.x, p.y - drag.y) < 4;
      drag = null;
      cursor(p);
      if (!clicked || !cam) return;
      if (frame.editing) {
        const coords = cam.ground(p.x, p.y);
        if (coords) callbacks.onPlace?.(coords.x, coords.y);
      } else {
        const target = hit(p);
        if (target) callbacks.onSelect?.(target.id);
      }
    }
    function cancel(e) {
      if (drag?.id === e.pointerId) { drag = null; cursor(); }
    }
    function wheel(e) {
      e.preventDefault();
      zoom(Math.exp(clamp(-e.deltaY * (e.deltaMode === 0 ? .002 : .045), -.25, .25)), position(e));
    }
    const listeners = { pointerdown: down, pointermove: move, pointerup: up, pointercancel: cancel,
      lostpointercapture: cancel, wheel };
    for (const [name, fn] of Object.entries(listeners)) canvas.addEventListener(name, fn, { passive: false });
    const observer = root.ResizeObserver ? new root.ResizeObserver(resize) : null;
    observer?.observe(canvas);
    root.addEventListener('resize', resize);
    resize();
    cursor();
    return {
      render(next) {
        if (disposed) return;
        const changed = !!next?.editing !== !!frame.editing;
        if (frame.sport !== next?.sport) {
          stopFollowing();
          const mode=arena && next?.sport==='basketball' ? 'top' : frame.sport==='basketball' && arena ? 'orbit' : view.mode;
          Object.assign(view, defaultView(next?.sport), {mode});
          cam = null;
          drag = null;
          refreshView();
        }
        frame = next || {};
        if (changed) cursor();
        draw();
      },
      setView, zoom, follow,
      destroy() {
        if (disposed) return;
        disposed = true;
        stopFollowing();
        arena?.destroy();
        observer?.disconnect();
        root.removeEventListener('resize', resize);
        for (const [name, fn] of Object.entries(listeners)) canvas.removeEventListener(name, fn);
        if (drag && canvas.hasPointerCapture(drag.id)) canvas.releasePointerCapture(drag.id);
        Object.assign(canvas.style, style);
        floor.width = floor.height = 0;
        hits = []; frame = {}; drag = null;
      }
    };
  }
  const api = { create, camera, visible };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.JETTAnalyticsScene = api;
})(typeof window !== 'undefined' ? window : globalThis);
