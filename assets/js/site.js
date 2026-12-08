// ---------- reactive particle field (overlays the video, doesn't replace it) ----------
(function initParticleField(){
  const canvas = document.getElementById('field');
  if(!canvas) return;
  const ctx = canvas.getContext('2d');
  let w, h, particles = [];
  const mouse = {x:-9999, y:-9999};

  function resize(){ w = canvas.width = window.innerWidth; h = canvas.height = window.innerHeight; }
  resize();
  window.addEventListener('resize', resize);

  function initParticles(){
    particles = [];
    const count = Math.min(90, Math.floor((w*h)/13000));
    const colors = ['155,109,255','79,195,255','255,110,199'];
    for(let i=0;i<count;i++){
      particles.push({
        x: Math.random()*w, y: Math.random()*h, r: Math.random()*1.4+0.3,
        vx:(Math.random()-0.5)*0.12, vy:(Math.random()-0.5)*0.12,
        c: colors[Math.floor(Math.random()*colors.length)], tw: Math.random()*Math.PI*2
      });
    }
  }
  initParticles();

  document.addEventListener('mousemove', e=>{
    mouse.x = e.clientX; mouse.y = e.clientY;
    const glow = document.getElementById('glow');
    if(glow){ glow.style.left = e.clientX+'px'; glow.style.top = e.clientY+'px'; }
  });
  document.addEventListener('mouseleave', ()=>{ mouse.x=-9999; mouse.y=-9999; });

  // ==================== RIPPLE EFFECT — click on empty space, expanding rings fade out ====================
  // experimental / easy to remove: delete this block (down to the matching ==== END ==== line) to revert.
  let ripples = [];
  document.addEventListener('click', e=>{
    // skip clicks on actual interactive stuff — only "empty" background clicks should ripple
    if(e.target.closest('a, button, .preview-panel, .nav-arrow, .big-card, .go-back, input, textarea, select')) return;
    ripples.push({x:e.clientX, y:e.clientY, born:performance.now()});
  });
  const RIPPLE_LIFE_MS = 900, RIPPLE_MAX_R = 150;
  function drawRipples(now){
    ripples = ripples.filter(rp => now - rp.born < RIPPLE_LIFE_MS);
    for(const rp of ripples){
      const t = (now - rp.born) / RIPPLE_LIFE_MS; // 0 -> 1
      const r = t * RIPPLE_MAX_R;
      const alpha = 0.5 * (1 - t);
      ctx.beginPath();
      ctx.strokeStyle = `rgba(155,109,255,${alpha})`;
      ctx.lineWidth = 2;
      ctx.arc(rp.x, rp.y, r, 0, Math.PI*2);
      ctx.stroke();
      ctx.beginPath();
      ctx.strokeStyle = `rgba(79,195,255,${alpha*0.7})`;
      ctx.lineWidth = 1;
      ctx.arc(rp.x, rp.y, r*0.7, 0, Math.PI*2);
      ctx.stroke();
    }
  }
  // ==================== END RIPPLE EFFECT ====================

  function tick(){
    ctx.clearRect(0,0,w,h);
    for(const p of particles){
      p.x += p.vx; p.y += p.vy; p.tw += 0.02;
      const dx = p.x - mouse.x, dy = p.y - mouse.y;
      const dist = Math.sqrt(dx*dx+dy*dy);
      if(dist < 130){ const f=(130-dist)/130; p.x += (dx/dist)*f*2; p.y += (dy/dist)*f*2; }
      if(p.x < -10) p.x = w+10; if(p.x > w+10) p.x = -10;
      if(p.y < -10) p.y = h+10; if(p.y > h+10) p.y = -10;
      const alpha = 0.3 + Math.sin(p.tw)*0.2;
      ctx.beginPath(); ctx.fillStyle = `rgba(${p.c},${Math.max(0.08,alpha)})`;
      ctx.arc(p.x,p.y,p.r,0,Math.PI*2); ctx.fill();
    }
    drawRipples(performance.now()); // <- remove this line too if deleting the ripple block above
    requestAnimationFrame(tick);
  }
  tick();
})();

// ---------- shared helper: preload an image, resolve true/false instead of throwing ----------
function preloadImage(src){
  return new Promise(resolve=>{
    const img = new Image();
    img.onload = ()=>resolve(true);
    img.onerror = ()=>resolve(false);
    img.src = src;
  });
}

// ---------- shared Night City screenshot list — edit here once, both index.html and mods.html use it ----------
// paths are root-relative (leading slash) on purpose — this file gets included from pages at different folder
// depths (index.html at root, mods/nightCity.html one level deep), and a leading slash keeps them all correct
// no matter where the including page lives, instead of breaking on subpages.
// these are the SMALL/compressed versions — shown in the panel thumbnail + mods.html cards.
const NIGHT_CITY_IMAGES = [
  '/assets/img/mods/rwyn_nightcity/lowres/low_res1.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res2.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res3.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res4.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res5.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res6.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res7.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res8.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res9.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res10.jpg',
  '/assets/img/mods/rwyn_nightcity/lowres/low_res11.jpg'
];

// full-resolution originals — ONLY ever shown in the home page's hover lightbox popup, never the panel thumbnail.
// index i here must be the same shot as index i in NIGHT_CITY_IMAGES above, so they swap in correctly.
const NIGHT_CITY_IMAGES_FULLRES = [
  '/assets/img/mods/rwyn_nightcity/fullres/full_res1.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res2.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res3.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res4.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res5.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res6.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res7.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res8.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res9.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res10.png',
  '/assets/img/mods/rwyn_nightcity/fullres/full_res11.png'
];

// tracks which full-res images have actually finished downloading/caching
const NIGHT_CITY_FULLRES_READY = new Array(NIGHT_CITY_IMAGES_FULLRES.length).fill(false);

// delay the cache a bit so they dont get stuck 404
if(document.getElementById('lightboxOverlay')){
  window.addEventListener('load', ()=>{
    NIGHT_CITY_IMAGES_FULLRES.forEach((src, i)=>{
      const img = new Image();
      if('fetchPriority' in img) img.fetchPriority = 'low';
      img.onload = ()=>{
        NIGHT_CITY_FULLRES_READY[i] = true;
        document.dispatchEvent(new CustomEvent('nightcity-fullres-ready', {detail:{index:i}}));
      };
      img.src = src;
    });
  });
}

// ---------- shared site footer — appended to every page from this one file so it never needs editing in
// more than one place. root-relative link (leading slash), same reasoning as NIGHT_CITY_IMAGES above: this
// script loads from pages at different folder depths, and a leading slash keeps the link correct everywhere.
// kept small/quiet on purpose (low opacity, tiny text) — present and reachable, not shouting for attention. ----------
(function initFooter(){
  const footer = document.createElement('footer');
  footer.className = 'site-footer';
  footer.innerHTML = '&copy; Rwyn · <a href="/privacy.html">Privacy</a> · <a href="https://baker.rwyn.app/" target="_blank" rel="noopener">RWX Baker</a>';
  document.body.appendChild(footer);
})();
