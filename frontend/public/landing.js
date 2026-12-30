(function(){
  "use strict";
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- marquee ---------- */
  var words = ["Record every step","Compare runs","First divergence","13 failure types","Mistake → test","95% intervals","Quality gate","16 attack tests","Human approval","Secret hiding","Offline simulator"];
  var track = document.getElementById("marquee-track");
  var seq = words.map(function(w){ return "<span>"+w+" <b>·</b></span>"; }).join("");
  track.innerHTML = seq + seq;

  /* ---------- failure tiles + attack grid ---------- */
  var evWidths = [82,64,91,47,73,58,88,39,69,95,52,77,61];
  document.getElementById("fail-tiles").innerHTML = evWidths.map(function(w,i){
    var n = ("0"+(i+1)).slice(-2);
    return '<div class="tile"><b>F-'+n+'</b>evidence<div class="ev'+(i%3===1?" amber":"")+'"><i style="width:'+w+'%"></i></div><div class="ev"><i style="width:'+(100-w)+'%"></i></div></div>';
  }).join("");
  var attackHtml = "";
  for (var c=1;c<=8;c++){
    attackHtml += '<div class="attack-cat"><div class="sq">✕</div><div class="sq">✕</div><span>CAT 0'+c+'</span></div>';
  }
  document.getElementById("attack-grid").innerHTML = attackHtml;

  /* ---------- simulation ---------- */
  var STEP_DEFS = [
    {name:"plan",         kind:"model", base:620, tok:412, failP:0.02},
    {name:"search_docs",  kind:"tool",  base:340, tok:0,   failP:0.04},
    {name:"read_context", kind:"tool",  base:280, tok:0,   failP:0.03},
    {name:"reason",       kind:"model", base:890, tok:768, failP:0.03},
    {name:"call_api",     kind:"tool",  base:520, tok:0,   failP:0.09, retryP:0.38},
    {name:"verify",       kind:"model", base:460, tok:256, failP:0.04},
    {name:"write_output", kind:"tool",  base:310, tok:0,   failP:0.03},
    {name:"final_check",  kind:"model", base:380, tok:192, failP:0.02}
  ];

  function genRun(force){
    force = force || {};
    var steps = [], failed = false, cum = 0;
    STEP_DEFS.forEach(function(def, i){
      if (failed){
        steps.push({def:def, status:"skipped", dur:0, start:cum, tok:0, retry:false});
        return;
      }
      var dur = def.base * (0.55 + Math.random()*0.95);
      var retry = !!(def.retryP && Math.random() < def.retryP);
      if (force.retryAt === i) retry = true;
      if (force.slowAt === i) dur *= 2.6;
      if (retry) dur *= 1.75;
      var failP = def.failP + (retry ? 0.10 : 0);
      var status = "ok";
      if (force.failAt === i || Math.random() < failP) status = "fail";
      if (force.passAll) status = "ok";
      var tok = def.tok ? Math.round(def.tok * (0.7 + Math.random()*0.7)) : 0;
      steps.push({def:def, status:status, dur:dur, start:cum, tok:tok, retry:retry});
      cum += dur;
      if (status === "fail") failed = true;
    });
    var tokens = steps.reduce(function(s,x){ return s + x.tok; }, 0);
    return {
      steps: steps,
      passed: !failed,
      totalMs: cum,
      tokens: tokens,
      cost: tokens * 0.0000025 + steps.filter(function(s){return s.def.kind==="tool" && s.status!=="skipped";}).length * 0.00012
    };
  }

  function wilson(passes, n){
    if (!n) return [0,1];
    var z = 1.96, p = passes/n, d = 1 + z*z/n;
    var c = (p + z*z/(2*n)) / d;
    var m = z * Math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d;
    return [Math.max(0, c-m), Math.min(1, c+m)];
  }
  function pct(x){ return Math.round(x*100) + "%"; }

  /* ---------- canvas drawing ---------- */
  var COLORS = { model:"#38bdf8", tool:"#a3e635", fail:"#fb4d5e", amber:"#fbbf24",
                 ink:"#e9eff7", mut:"#8fa1b8", dim:"#5d6f87", line:"#1e2a3a", skipped:"#33445c" };

  function fitCanvas(canvas){
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = canvas.clientWidth, h = canvas.clientHeight;
    if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)){
      canvas.width = Math.round(w*dpr); canvas.height = Math.round(h*dpr);
    }
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr,0,0,dpr,0,0);
    return {ctx:ctx, w:w, h:h};
  }
  function roundRect(ctx,x,y,w,h,r){
    r = Math.min(r, h/2, w/2);
    ctx.beginPath();
    ctx.moveTo(x+r,y); ctx.arcTo(x+w,y,x+w,y+h,r); ctx.arcTo(x+w,y+h,x,y+h,r);
    ctx.arcTo(x,y+h,x,y,r); ctx.arcTo(x,y,x+w,y,r); ctx.closePath();
  }

  function drawRun(canvas, run, progress, divergeIdx){
    var f = fitCanvas(canvas), ctx = f.ctx, W = f.w, H = f.h;
    ctx.clearRect(0,0,W,H);
    if (!run) return;
    var labelW = W < 480 ? 96 : 128;
    var rightPad = W < 480 ? 58 : 92;
    var top = 16, rowH = (H - top - 26) / run.steps.length;
    var plotW = Math.max(60, W - labelW - rightPad);
    var total = Math.max(run.totalMs, 1);
    var simNow = progress * total;

    /* time grid */
    ctx.font = "10px 'JetBrains Mono',monospace";
    for (var g=0; g<=4; g++){
      var gx = labelW + plotW * g/4;
      ctx.strokeStyle = COLORS.line; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(gx, top-4); ctx.lineTo(gx, H-22); ctx.stroke();
      ctx.fillStyle = COLORS.dim; ctx.textAlign = "center";
      ctx.fillText((total*g/4/1000).toFixed(1)+"s", gx, H-8);
    }

    run.steps.forEach(function(step, i){
      var y = top + i*rowH, barH = Math.min(20, rowH-12), barY = y + (rowH-barH)/2;
      var isDiverge = (i === divergeIdx);

      if (isDiverge){
        ctx.fillStyle = "rgba(251,191,36,.07)";
        roundRect(ctx, 4, y+1, W-8, rowH-2, 8); ctx.fill();
        ctx.strokeStyle = "rgba(251,191,36,.65)"; ctx.setLineDash([4,4]);
        roundRect(ctx, 4, y+1, W-8, rowH-2, 8); ctx.stroke(); ctx.setLineDash([]);
      }

      /* label */
      ctx.textAlign = "right";
      ctx.font = (step.status==="skipped" ? "" : "700 ") + "11.5px 'JetBrains Mono',monospace";
      ctx.fillStyle = step.status==="skipped" ? COLORS.dim : COLORS.ink;
      ctx.fillText(step.def.name, labelW-12, barY + barH/2 + 4);
      ctx.font = "9px 'JetBrains Mono',monospace";
      ctx.fillStyle = step.def.kind==="model" ? COLORS.model : COLORS.tool;
      if (W >= 480) ctx.fillText(step.def.kind.toUpperCase(), labelW-12, barY + barH/2 + 15);

      if (step.status === "skipped"){
        var sx = labelW + (step.start/total)*plotW;
        ctx.strokeStyle = COLORS.skipped; ctx.setLineDash([3,4]); ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(sx, barY+barH/2); ctx.lineTo(sx+26, barY+barH/2); ctx.stroke();
        ctx.setLineDash([]);
        ctx.textAlign = "left"; ctx.font = "10px 'JetBrains Mono',monospace";
        ctx.fillStyle = COLORS.dim;
        ctx.fillText("skipped", sx+32, barY+barH/2+3.5);
        return;
      }

      var x = labelW + (step.start/total)*plotW;
      var fullW = Math.max(7, (step.dur/total)*plotW);
      var frac = Math.max(0, Math.min(1, (simNow - step.start)/step.dur));
      if (frac <= 0){
        ctx.fillStyle = "#1a2636";
        roundRect(ctx, x, barY, fullW, barH, 5); ctx.fill();
        return;
      }
      var done = frac >= 1;
      var baseColor = step.def.kind==="model" ? COLORS.model : COLORS.tool;
      var color = !done ? COLORS.amber : (step.status==="fail" ? COLORS.fail : baseColor);

      /* track */
      ctx.fillStyle = "#16202f";
      roundRect(ctx, x, barY, fullW, barH, 5); ctx.fill();
      /* retry segment (first attempt) */
      var wNow = Math.max(5, fullW*frac);
      if (step.retry && done){
        var firstW = fullW/1.75;
        ctx.fillStyle = COLORS.amber;
        roundRect(ctx, x, barY, firstW, barH, 5); ctx.fill();
        ctx.fillStyle = color;
        ctx.fillRect(x+firstW-4, barY, Math.max(0, wNow-firstW+4), barH);
        roundRect(ctx, x+firstW, barY, Math.max(0,wNow-firstW), barH, 5); ctx.fill();
      } else {
        ctx.fillStyle = color;
        roundRect(ctx, x, barY, wNow, barH, 5); ctx.fill();
      }
      if (!done){ /* running pulse cap */
        ctx.fillStyle = "#fff3d6";
        ctx.beginPath(); ctx.arc(x+wNow, barY+barH/2, 3.2, 0, Math.PI*2); ctx.fill();
      }

      /* right meta */
      if (done){
        ctx.textAlign = "left";
        ctx.font = "10.5px 'JetBrains Mono',monospace";
        var meta = Math.round(step.dur) + "ms" + (step.tok ? " · " + step.tok + " tok" : "");
        if (step.retry) meta += " · retry";
        if (step.status==="fail") meta = "✕ " + meta;
        ctx.fillStyle = step.status==="fail" ? COLORS.fail : (step.retry ? COLORS.amber : COLORS.mut);
        var metaW = ctx.measureText(meta).width;
        if (x+fullW+9+metaW <= W-6){
          ctx.textAlign = "left";
          ctx.fillText(meta, x+fullW+9, barY+barH/2+3.5);
        } else {
          ctx.textAlign = "right";
          if (W < 480) ctx.fillText(meta, W-8, barY-3); else ctx.fillText(meta, x-9, barY+barH/2+3.5);
        }
      }
      if (isDiverge && done){
        ctx.textAlign = "left";
        ctx.font = "700 11px 'JetBrains Mono',monospace";
        ctx.fillStyle = COLORS.amber;
        ctx.fillText("◆", 9, barY+barH/2+4);
      }
    });
  }

  /* ---------- state + UI ---------- */
  var canvasA = document.getElementById("canvas-a");
  var canvasB = document.getElementById("canvas-b");
  var zone = document.getElementById("canvas-zone");
  var paneB = document.getElementById("pane-b");
  var chip = document.getElementById("status-chip");
  var traceIdEl = document.getElementById("trace-id");
  var noteEl = document.getElementById("divergence-note");
  var compareBtn = document.getElementById("btn-compare");

  var state = {
    runs: 0, passes: 0, history: [], traceSeq: 0,
    compare: false, runA: null, runB: null, divergeIdx: -1,
    animating: false, raf: null
  };

  function setChip(text, cls){
    chip.textContent = text;
    chip.className = "status-chip" + (cls ? " "+cls : "");
  }
  function updateStats(lastRun){
    document.getElementById("stat-runs").textContent = state.runs;
    var rateEl = document.getElementById("stat-rate");
    var ciEl = document.getElementById("stat-ci");
    if (state.runs === 0){
      rateEl.textContent = "—"; ciEl.textContent = "run it to find out";
    } else {
      var ci = wilson(state.passes, state.runs);
      rateEl.textContent = pct(state.passes/state.runs);
      ciEl.textContent = "95% CI " + pct(ci[0]) + "–" + pct(ci[1]) +
        (state.runs < 10 ? " · too few runs to trust" : "");
      var fill = document.getElementById("ci-fill");
      fill.style.left = (ci[0]*100) + "%";
      fill.style.width = Math.max(1.5,(ci[1]-ci[0])*100) + "%";
      document.getElementById("ci-mark").style.left = "calc(" + (state.passes/state.runs*100) + "% - 1px)";
    }
    if (lastRun){
      document.getElementById("stat-tokens").textContent = lastRun.tokens.toLocaleString("en-IN");
      document.getElementById("stat-cost").innerHTML =
        (lastRun.totalMs/1000).toFixed(2) + "s <small>/ $" + lastRun.cost.toFixed(4) + "</small>";
    }
    var hist = document.getElementById("history");
    hist.innerHTML = state.history.slice(-42).map(function(p){
      return '<i class="'+(p?"p":"f")+'"></i>';
    }).join("");
  }
  function recordRun(run){
    state.runs++; if (run.passed) state.passes++;
    state.history.push(run.passed);
  }

  function animate(runs, onDone){
    if (state.raf) cancelAnimationFrame(state.raf);
    if (reduced){ runs.forEach(function(r){ drawRun(r.canvas, r.run, 1, r.diverge); }); onDone && onDone(); return; }
    state.animating = true;
    var maxTotal = Math.max.apply(null, runs.map(function(r){ return r.run.totalMs; }));
    var durMs = Math.min(3200, Math.max(1500, maxTotal*0.62));
    var t0 = null;
    function frame(t){
      if (!t0) t0 = t;
      var p = Math.min(1, (t-t0)/durMs);
      var eased = 1 - Math.pow(1-p, 1.6);
      runs.forEach(function(r){ drawRun(r.canvas, r.run, eased, r.diverge); });
      if (p < 1){ state.raf = requestAnimationFrame(frame); }
      else { state.animating = false; onDone && onDone(); }
    }
    state.raf = requestAnimationFrame(frame);
  }

  function runSingle(){
    exitCompare();
    state.traceSeq++;
    traceIdEl.textContent = "trace_#" + ("000"+state.traceSeq).slice(-4);
    var run = genRun();
    state.runA = run; state.divergeIdx = -1;
    noteEl.className = "divergence-note";
    setChip("● RUNNING", "running");
    animate([{canvas:canvasA, run:run, diverge:-1}], function(){
      recordRun(run);
      updateStats(run);
      setChip(run.passed ? "✓ PASSED" : "✕ FAILED", run.passed ? "pass" : "fail");
    });
  }

  function runBatch(){
    exitCompare();
    var last = null;
    for (var i=0;i<10;i++){ last = genRun(); recordRun(last); }
    state.traceSeq += 10;
    traceIdEl.textContent = "trace_#" + ("000"+state.traceSeq).slice(-4) + " · batch ×10";
    state.runA = last; state.divergeIdx = -1;
    noteEl.className = "divergence-note";
    if (state.raf) cancelAnimationFrame(state.raf);
    drawRun(canvasA, last, 1, -1);
    updateStats(last);
    setChip("×10 RECORDED", last.passed ? "pass" : "fail");
  }

  function findDivergence(a, b){
    for (var i=0;i<a.steps.length;i++){
      var sa = a.steps[i], sb = b.steps[i];
      if (sa.status !== sb.status) return i;
      if (sa.retry !== sb.retry) return i;
      if (sa.dur > 0 && sb.dur > 0 && Math.max(sa.dur,sb.dur)/Math.min(sa.dur,sb.dur) > 1.9) return i;
    }
    return -1;
  }

  function runCompare(){
    state.compare = true;
    compareBtn.setAttribute("aria-pressed","true");
    zone.classList.add("compare");
    paneB.hidden = false;
    state.traceSeq++;
    traceIdEl.textContent = "compare_#" + ("000"+state.traceSeq).slice(-4);
    var divergeAt = 3 + Math.floor(Math.random()*3); /* reason / call_api / verify */
    var a = genRun({passAll:true});
    var mode = Math.random();
    var b = mode < 0.55 ? genRun({failAt:divergeAt, retryAt:divergeAt})
          : mode < 0.8  ? genRun({retryAt:4, slowAt:divergeAt})
          :               genRun({failAt:divergeAt});
    /* guarantee A/B actually split at or before the injected step */
    var idx = findDivergence(a,b);
    if (idx === -1){ b = genRun({failAt:divergeAt}); idx = findDivergence(a,b); }
    state.runA = a; state.runB = b; state.divergeIdx = idx;
    document.getElementById("pane-a-title").innerHTML =
      'RUN A — <span class="'+(a.passed?"pass":"fail")+'">'+(a.passed?"PASSED":"FAILED")+"</span> · " +
      (a.totalMs/1000).toFixed(2) + "s · " + a.tokens + " tok";
    document.getElementById("pane-b-title").innerHTML =
      'RUN B — <span class="'+(b.passed?"pass":"fail")+'">'+(b.passed?"PASSED":"FAILED")+"</span> · " +
      (b.totalMs/1000).toFixed(2) + "s · " + b.tokens + " tok";
    setChip("A / B COMPARE", "running");
    document.getElementById("console-note").innerHTML =
      "A/B inspection — compare runs are<br />not added to the pass rate.";
    animate([
      {canvas:canvasA, run:a, diverge:idx},
      {canvas:canvasB, run:b, diverge:idx}
    ], function(){
      var stepName = idx >= 0 ? a.steps[idx].def.name : "—";
      var sb = idx >= 0 ? b.steps[idx] : null;
      var what = sb && sb.status==="fail" ? "run B fails here while run A sails through"
               : sb && sb.retry ? "run B retries here; run A doesn't"
               : "run B takes a much slower path here";
      noteEl.textContent = "◆ First divergence at step " + (idx+1) + " · " + stepName +
        " — " + what + ". Everything before this step behaved the same; start debugging here, not at the end.";
      noteEl.className = "divergence-note show";
      setChip(b.passed ? "BOTH PASSED — DIFFERENT PATHS" : "B FAILED · A PASSED", b.passed ? "pass" : "fail");
    });
  }

  function exitCompare(){
    if (!state.compare) return;
    state.compare = false;
    compareBtn.setAttribute("aria-pressed","false");
    zone.classList.remove("compare");
    paneB.hidden = true;
    document.getElementById("console-note").innerHTML =
      "Live simulation — every run is generated<br />and scored in your browser.";
  }

  document.getElementById("btn-run").addEventListener("click", runSingle);
  document.getElementById("btn-batch").addEventListener("click", runBatch);
  compareBtn.addEventListener("click", function(){
    if (state.compare){ exitCompare(); runSingle(); } else runCompare();
  });
  document.getElementById("btn-reset").addEventListener("click", function(){
    state.runs = 0; state.passes = 0; state.history = [];
    updateStats(null);
    document.getElementById("stat-tokens").textContent = "—";
    document.getElementById("stat-cost").textContent = "—";
    document.getElementById("ci-fill").style.left = "0";
    document.getElementById("ci-fill").style.width = "100%";
    document.getElementById("ci-mark").style.left = "50%";
    setChip("READY","");
  });
  function scrollToConsole(){
    document.getElementById("console").scrollIntoView({behavior: reduced ? "auto" : "smooth", block:"center"});
  }
  document.getElementById("cta-run").addEventListener("click", function(){ scrollToConsole(); runSingle(); });
  document.getElementById("cta-compare").addEventListener("click", function(){ scrollToConsole(); runCompare(); });
  
  document.getElementById("closing-run").addEventListener("click", function(){ scrollToConsole(); runSingle(); });
  document.getElementById("closing-batch").addEventListener("click", function(){ scrollToConsole(); runBatch(); });

  var resizeTimer = null;
  window.addEventListener("resize", function(){
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function(){
      if (state.animating) return;
      if (state.runA) drawRun(canvasA, state.runA, 1, state.compare ? state.divergeIdx : -1);
      if (state.compare && state.runB) drawRun(canvasB, state.runB, 1, state.divergeIdx);
    }, 120);
  });

  /* ---------- quality gate demo ---------- */
  var gateRuns = document.getElementById("gate-runs");
  var gateRate = document.getElementById("gate-rate");
  function updateGate(){
    var n = parseInt(gateRuns.value, 10);
    var rate = parseInt(gateRate.value, 10);
    var passes = Math.round(n * rate/100);
    document.getElementById("gate-runs-out").textContent = n;
    document.getElementById("gate-rate-out").textContent = rate + "%";
    var ci = wilson(passes, n), bar = 0.80;
    var box = document.getElementById("gate-verdict");
    var text = document.getElementById("gate-verdict-text");
    var why = document.getElementById("gate-verdict-why");
    var ciText = passes + "/" + n + " passed · 95% CI " + pct(ci[0]) + "–" + pct(ci[1]) + " · demo bar 80%. ";
    if (ci[0] >= bar){
      box.className = "gate-verdict pass"; text.textContent = "✓ PASSED";
      why.textContent = ciText + "Even the pessimistic end of the interval clears the bar. Ship it.";
    } else if (ci[1] < bar){
      box.className = "gate-verdict fail"; text.textContent = "✕ FAILED";
      why.textContent = ciText + "Even the optimistic end misses the bar. More runs won't save this — fix the agent.";
    } else {
      box.className = "gate-verdict wait"; text.textContent = "◐ NOT ENOUGH EVIDENCE";
      why.textContent = ciText + "The interval straddles the bar, so the honest answer is “run it more times” — not a coin-flip pass.";
    }
  }
  gateRuns.addEventListener("input", updateGate);
  gateRate.addEventListener("input", updateGate);
  updateGate();

  /* ---------- reveal on scroll ---------- */
  if ("IntersectionObserver" in window && !reduced){
    var io = new IntersectionObserver(function(entries){
      entries.forEach(function(e){ if (e.isIntersecting){ e.target.classList.add("in"); io.unobserve(e.target); } });
    }, {threshold: 0.12});
    document.querySelectorAll(".reveal").forEach(function(el){ io.observe(el); });
  } else {
    document.querySelectorAll(".reveal").forEach(function(el){ el.classList.add("in"); });
  }

  /* first run on load — the whole point, immediately */
  updateStats(null);
  setTimeout(runSingle, reduced ? 0 : 450);
})();
