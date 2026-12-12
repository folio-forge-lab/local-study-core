# -*- coding: utf-8 -*-
"""Note Studio 单页应用：三步式拖拽笔记工作台（零外部 CDN）。"""
from __future__ import annotations

PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>Note Studio · local-study-core</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Cdefs%3E%3ClinearGradient id='g' x1='0' y1='0' x2='1' y2='1'%3E%3Cstop stop-color='%232563eb'/%3E%3Cstop offset='1' stop-color='%237c3aed'/%3E%3C/linearGradient%3E%3C/defs%3E%3Crect width='64' height='64' rx='16' fill='url(%23g)'/%3E%3Crect x='17' y='14' width='30' height='36' rx='5' fill='%23fff'/%3E%3Cpath d='M23 24h18M23 31h18M23 38h11' stroke='%232563eb' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E">
<style>
:root{
  --bg:#f5f7fb;--card:#fff;--ink:#1d1d1f;--text:#27272a;--muted:#64748b;
  --faint:#94a3b8;--line:#e6e8ef;--line-2:#d0d5e2;--soft:#f2f4f8;--soft-2:#e5e9f2;
  --blue:#2563eb;--blue-hover:#1d4ed8;--blue-soft:rgba(37,99,235,.09);
  --blue-ring:rgba(37,99,235,.16);
  --violet:#6d28d9;--violet-soft:rgba(124,58,237,.10);
  --green:#166534;--green-bg:#f0fdf4;--green-line:#bbf7d0;
  --amber:#a16207;--amber-bg:#fffbeb;--amber-line:#f3dc9b;
  --red:#c83a32;--red-bg:#fef2f2;--red-line:#fecaca;
  --gray:#475569;--gray-bg:#f1f5f9;--gray-line:#e2e8f0;
  --radius:16px;--radius-sm:11px;--radius-pill:999px;
  --shadow-1:0 0 0 .5px rgba(15,23,42,.03),0 1px 2px rgba(15,23,42,.05);
  --shadow:0 0 0 .5px rgba(15,23,42,.03),0 2px 10px -2px rgba(15,23,42,.07);
  --shadow-lg:0 10px 30px rgba(15,23,42,.10),0 30px 60px -20px rgba(15,23,42,.18);
  --glass:rgba(245,247,251,.86);
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:radial-gradient(1200px 500px at 10% -10%,rgba(37,99,235,.10),transparent 60%),
  radial-gradient(1000px 420px at 100% 0%,rgba(124,58,237,.08),transparent 55%),var(--bg);
  color:var(--text);font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",system-ui,sans-serif;
  -webkit-font-smoothing:antialiased;min-height:100vh}
h1,h2,h3,h4{margin:0;color:var(--ink)}
p{margin:0}
a{color:var(--blue);text-decoration:none}
a:hover{text-decoration:underline}
.spacer{flex:1}
.topbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:12px;
  padding:10px 20px;background:var(--glass);border-bottom:1px solid var(--line);
  backdrop-filter:saturate(180%) blur(18px);-webkit-backdrop-filter:saturate(180%) blur(18px)}
.brand{display:flex;align-items:center;gap:10px;min-width:0}
.logo{width:36px;height:36px;border-radius:11px;background:linear-gradient(135deg,#2563eb,#7c3aed);
  color:#fff;display:flex;align-items:center;justify-content:center;font-weight:800;
  box-shadow:0 5px 16px rgba(37,99,235,.28);flex:none;font-size:13px}
.brand b{font-size:16px;letter-spacing:-.01em;white-space:nowrap}
.brand small{display:block;font-size:11px;color:var(--muted);line-height:1.2;white-space:nowrap}
.top-actions{display:flex;align-items:center;gap:8px;margin-left:auto}
.svc{display:inline-flex;align-items:center;gap:6px;background:var(--soft);border:1px solid var(--line);
  border-radius:var(--radius-pill);padding:4px 10px;font-size:12px;color:var(--muted);white-space:nowrap}
.svc i{width:7px;height:7px;border-radius:50%;background:var(--green);display:inline-block}
.svc.offline i{background:var(--red)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:1px solid var(--line);
  background:#fff;color:var(--text);border-radius:var(--radius-sm);padding:8px 13px;min-height:36px;
  font-size:13px;font-weight:500;cursor:pointer;white-space:nowrap;transition:all .15s ease}
.btn:hover{background:var(--soft);border-color:var(--line-2)}
.btn:active{transform:scale(.985)}
.btn.primary{background:linear-gradient(135deg,#2563eb,#4f46e5);border-color:transparent;color:#fff;
  box-shadow:0 3px 10px rgba(37,99,235,.25)}
.btn.primary:hover{filter:brightness(1.04)}
.btn.ghost{background:var(--soft);border-color:transparent}
.btn.small{min-height:30px;padding:5px 10px;font-size:12px}
.btn:disabled{opacity:.5;cursor:not-allowed;transform:none}
main{max-width:1180px;margin:0 auto;padding:20px 20px 80px}
.hero{display:flex;align-items:flex-end;gap:18px;flex-wrap:wrap;padding:24px 26px;
  background:linear-gradient(135deg,rgba(37,99,235,.10),rgba(124,58,237,.07)),var(--card);
  border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);margin-bottom:18px}
.hero h1{font-size:26px;letter-spacing:-.03em;line-height:1.25}
.hero .sub{color:var(--muted);font-size:13px;margin-top:5px;max-width:680px}
.hero .badges{display:flex;gap:6px;flex-wrap:wrap;margin-top:12px}
.badge{display:inline-flex;align-items:center;gap:4px;border-radius:var(--radius-pill);
  padding:3px 10px;font-size:11.5px;font-weight:600;border:1px solid var(--gray-line);
  background:var(--gray-bg);color:var(--gray);white-space:nowrap}
.badge.blue{background:var(--blue-soft);border-color:rgba(37,99,235,.22);color:var(--blue)}
.badge.violet{background:var(--violet-soft);border-color:rgba(124,58,237,.22);color:var(--violet)}
.badge.green{background:var(--green-bg);border-color:var(--green-line);color:var(--green)}
.badge.amber{background:var(--amber-bg);border-color:var(--amber-line);color:var(--amber)}
.badge.red{background:var(--red-bg);border-color:var(--red-line);color:var(--red)}
.badge.slate{background:var(--gray-bg);border-color:var(--gray-line);color:var(--gray)}
.steps{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}
.step-chip{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);
  background:#fff;border-radius:var(--radius-pill);padding:5px 12px;font-size:12px;color:var(--muted)}
.step-chip b{width:20px;height:20px;border-radius:50%;background:var(--soft);color:var(--text);
  display:inline-flex;align-items:center;justify-content:center;font-size:10.5px}
.step-chip.active{color:var(--blue);border-color:rgba(37,99,235,.25);background:var(--blue-soft)}
.step-chip.active b{background:var(--blue);color:#fff}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  box-shadow:var(--shadow-1);margin-bottom:16px;overflow:hidden}
.card-hd{display:flex;align-items:flex-start;gap:12px;padding:18px 20px 12px;flex-wrap:wrap}
.step-no{width:38px;height:38px;border-radius:12px;background:linear-gradient(135deg,#2563eb,#7c3aed);
  color:#fff;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:13px;
  box-shadow:0 4px 12px rgba(37,99,235,.22);flex:none}
.card-hd h2{font-size:17px;letter-spacing:-.015em}
.card-hd .sub{color:var(--muted);font-size:12.5px;margin-top:2px}
.card-hd .actions{margin-left:auto;display:flex;gap:6px;flex-wrap:wrap}
.card-body{padding:0 20px 20px}
.dropzone{border:2px dashed var(--line-2);border-radius:16px;background:
  linear-gradient(180deg,rgba(37,99,235,.03),transparent);padding:30px 18px;text-align:center;
  cursor:pointer;transition:all .18s ease;position:relative}
.dropzone:hover{border-color:rgba(37,99,235,.45);background:var(--blue-soft)}
.dropzone.drag{border-color:var(--blue);background:var(--blue-soft);box-shadow:0 0 0 4px var(--blue-ring)}
.dropzone .dz-icon{width:56px;height:56px;border-radius:16px;background:#fff;border:1px solid var(--line);
  display:flex;align-items:center;justify-content:center;margin:0 auto 10px;box-shadow:var(--shadow-1)}
.dropzone h3{font-size:15px}
.dropzone p{color:var(--muted);font-size:12.5px;margin-top:5px}
.dropzone .exts{display:flex;gap:5px;flex-wrap:wrap;justify-content:center;margin-top:10px}
.dropzone .exts span{font-size:11px;color:var(--muted);background:#fff;border:1px solid var(--line);
  border-radius:6px;padding:2px 7px}
.groups{display:grid;gap:10px;margin-top:14px}
.group{border:1px solid var(--line);border-radius:13px;background:#fff;padding:12px 14px;
  transition:all .15s ease;cursor:pointer}
.group:hover{border-color:rgba(37,99,235,.35)}
.group.selected{border-color:var(--blue);box-shadow:0 0 0 3px var(--blue-ring)}
.group-hd{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.group-hd .date{font-variant-numeric:tabular-nums;font-size:12px;color:var(--muted)}
.group-hd .title-input{flex:1;min-width:200px}
.group-hd .actions{margin-left:auto}
.group .files{display:flex;gap:6px;flex-wrap:wrap;margin-top:9px}
.file-chip{display:inline-flex;align-items:center;gap:5px;background:var(--soft);border:1px solid transparent;
  border-radius:8px;padding:4px 8px;font-size:11.5px;color:var(--text);max-width:100%}
.file-chip span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:240px}
.file-chip.small{font-size:11px}
.group .warn{color:var(--amber);font-size:12px;margin-top:6px}
input,select,textarea{font:13.5px/1.4 inherit;color:var(--ink);background:#fff;border:1px solid var(--line);
  border-radius:var(--radius-sm);padding:0 11px;height:38px;outline:none;transition:border-color .15s,box-shadow .15s}
input:focus,select:focus,textarea:focus{border-color:var(--blue);box-shadow:0 0 0 3px var(--blue-ring)}
select{appearance:none;-webkit-appearance:none;padding-right:28px;cursor:pointer;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='%2364748b' stroke-width='2' stroke-linecap='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E");
  background-repeat:no-repeat;background-position:right 9px center}
.field{display:flex;flex-direction:column;gap:5px;min-width:0}
.field label{font-size:12px;font-weight:600;color:var(--muted)}
.field .hint{font-size:11px;color:var(--faint)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.options{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.templates{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.tpl{border:1px solid var(--line);border-radius:14px;background:#fff;padding:14px;cursor:pointer;
  transition:all .15s ease;position:relative;text-align:left}
.tpl:hover{border-color:rgba(37,99,235,.35);transform:translateY(-1px);box-shadow:var(--shadow)}
.tpl.selected{border-color:var(--blue);box-shadow:0 0 0 3px var(--blue-ring),var(--shadow)}
.tpl .diagram{height:78px;border-radius:10px;background:var(--soft);display:flex;align-items:center;
  justify-content:center;margin-bottom:10px;overflow:hidden}
.tpl h3{font-size:13.5px;line-height:1.35}
.tpl .tagline{font-size:11.5px;color:var(--muted);margin-top:3px;min-height:32px}
.tpl ul{margin:8px 0 0;padding-left:16px;color:var(--muted);font-size:11.5px}
.tpl li{margin:2px 0}
.tpl .pick{position:absolute;top:10px;right:10px;width:20px;height:20px;border-radius:50%;
  border:2px solid var(--line-2);background:#fff;display:flex;align-items:center;justify-content:center;
  color:#fff;font-size:11px;font-weight:700}
.tpl.selected .pick{background:var(--blue);border-color:var(--blue)}
.tpl .accent-blue{color:var(--blue)}.tpl .accent-amber{color:var(--amber)}
.tpl .accent-teal{color:#0f766e}.tpl .accent-violet{color:var(--violet)}
.gen-bar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:6px}
.gen-bar .primary{min-height:44px;padding:0 22px;font-size:14px;border-radius:12px}
.settings{border:1px dashed var(--line-2);border-radius:12px;padding:12px 14px;background:#fcfdff;margin-top:14px}
.settings summary{cursor:pointer;font-size:12.5px;color:var(--muted);font-weight:600}
.settings .grid3{margin-top:10px}
.progress-card[hidden]{display:none}
.progress-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}
.progress-head .job-title{font-weight:700}
.bar{height:8px;border-radius:999px;background:var(--soft-2);overflow:hidden;flex:1;min-width:120px}
.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,#2563eb,#7c3aed);
  border-radius:999px;transition:width .3s ease}
.phases{display:grid;gap:8px}
.phase{display:flex;align-items:flex-start;gap:10px;border:1px solid var(--line);border-radius:11px;
  padding:11px 13px;background:#fff;min-height:54px}
.phase .dot{width:24px;height:24px;border-radius:50%;border:2px solid var(--line-2);background:#fff;
  display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;color:var(--muted);flex:none}
.phase.running .dot{border-color:var(--blue);color:var(--blue);animation:pulse 1.2s infinite}
.phase.done .dot{background:var(--green-bg);border-color:var(--green-line);color:var(--green)}
.phase.warn .dot{background:var(--amber-bg);border-color:var(--amber-line);color:var(--amber)}
.phase.failed .dot{background:var(--red-bg);border-color:var(--red-line);color:var(--red)}
.phase.skipped .dot{background:var(--soft);border-color:var(--line);color:var(--faint)}
.phase .p-label{font-weight:650;font-size:13px}
.phase .p-hint{font-size:11.5px;color:var(--muted)}
.phase .p-detail{margin-left:auto;font-size:11.5px;color:var(--muted);text-align:right;max-width:42%}
@keyframes pulse{0%,100%{box-shadow:0 0 0 0 rgba(37,99,235,.25)}50%{box-shadow:0 0 0 6px rgba(37,99,235,0)}}
.result[hidden]{display:none}
.result-grid{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(280px,.65fr);gap:14px}
.pdf-box{background:var(--soft);border:1px solid var(--line);border-radius:12px;overflow:hidden;min-height:420px}
.pdf-box iframe{width:100%;height:540px;border:0;display:block;background:#fff}
.result-side .kv{display:grid;gap:7px;margin-bottom:12px}
.result-side .kv div{background:var(--soft);border-radius:8px;padding:7px 10px;font-size:12px}
.result-side .kv b{display:block;font-size:10.5px;color:var(--muted);font-weight:600}
.result-side .actions{display:flex;flex-direction:column;gap:8px}
.result-side .actions .btn{width:100%;justify-content:flex-start;min-height:40px}
.logbox{margin-top:10px}
.logbox summary{cursor:pointer;font-size:12px;color:var(--muted)}
.logbox pre{white-space:pre-wrap;word-break:break-word;background:#0f172a;color:#e2e8f0;
  border-radius:10px;padding:11px;font:11.5px/1.55 ui-monospace,Consolas,monospace;
  max-height:260px;overflow:auto;margin:8px 0 0}
.modal-mask{position:fixed;inset:0;background:rgba(15,23,42,.45);display:none;align-items:center;
  justify-content:center;padding:18px;z-index:50}
.modal-mask.open{display:flex}
.modal{background:#fff;border-radius:16px;max-width:560px;width:100%;max-height:88vh;
  display:flex;flex-direction:column;box-shadow:var(--shadow-lg)}
.modal header{display:flex;align-items:center;gap:8px;padding:14px 16px;border-bottom:1px solid var(--line)}
.modal header b{font-size:15px}
.modal .modal-body{padding:16px;overflow:auto}
.modal .modal-foot{display:flex;gap:8px;justify-content:flex-end;padding:12px 16px;
  border-top:1px solid var(--line);flex-wrap:wrap}
.push-result{border:1px solid var(--green-line);background:var(--green-bg);border-radius:10px;
  padding:10px 12px;font-size:12.5px;color:var(--green);margin-top:10px}
.toast{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);background:#111827;color:#fff;
  border-radius:9px;padding:8px 15px;font-size:12.5px;opacity:0;pointer-events:none;
  transition:opacity .2s;z-index:60;max-width:90vw;text-align:center}
.toast.show{opacity:.96}
.muted{color:var(--muted)}
.small{font-size:12px}
.empty{color:var(--muted);font-size:12.5px;padding:10px 0}
@media(max-width:1000px){
  .templates{grid-template-columns:repeat(2,1fr)}
  .options{grid-template-columns:repeat(2,1fr)}
  .result-grid{grid-template-columns:1fr}
  .pdf-box iframe{height:480px}
}
@media(max-width:720px){
  .topbar{padding:8px 12px}
  .brand small{display:none}
  .svc{display:none}
  main{padding:12px 12px 64px}
  .hero{padding:18px 16px;border-radius:16px}
  .hero h1{font-size:21px}
  .card-hd{padding:14px 14px 10px}
  .card-body{padding:0 14px 14px}
  .templates,.options,.grid2,.grid3{grid-template-columns:1fr}
  .tpl .tagline{min-height:0}
  .dropzone{padding:22px 12px}
  .phase .p-detail{max-width:100%;text-align:left;margin-left:34px;width:100%}
  .phase{flex-wrap:wrap}
  .gen-bar .primary{width:100%}
  .modal{max-height:92vh}
  .pdf-box iframe{height:60vh}
}
</style>
</head>
<body>
<header class="topbar">
  <div class="brand">
    <div class="logo">NS</div>
    <div><b>Note Studio</b><small>local-study-core · 离线笔记精编</small></div>
  </div>
  <div class="top-actions">
    <span class="svc" id="svc"><i></i>本地</span>
    <a class="btn ghost small" id="workbench-link" href="http://localhost:8765/" target="_blank" rel="noreferrer">学习工作台</a>
    <button class="btn ghost small" id="help-btn">三步说明</button>
  </div>
</header>

<main>
  <section class="hero">
    <div style="min-width:0;flex:1">
      <h1>把一讲素材拖进来，三步生成可复习的讲义</h1>
      <p class="sub">音视频、课件 PDF/PPTX 与板书照片自动聚合成一个任务包；
        本地离线处理，不上传任何素材。生成完成后可直接推送到学习工作台。</p>
      <div class="badges">
        <span class="badge blue">离线媒体处理</span>
        <span class="badge violet">本机 CLI Agent</span>
        <span class="badge green">PDF 双出口</span>
        <span class="badge">默认 localhost:8768</span>
      </div>
      <div class="steps">
        <span class="step-chip active" data-jump="step1"><b>1</b>拖拽投喂</span>
        <span class="step-chip" data-jump="step2"><b>2</b>选择模板</span>
        <span class="step-chip" data-jump="step3"><b>3</b>生成交付</span>
      </div>
    </div>
  </section>

  <section class="card" id="step1">
    <div class="card-hd">
      <div class="step-no">01</div>
      <div>
        <h2>拖拽投喂区</h2>
        <p class="sub">单个或多个文件直接拖入；按文件名日期 / 修改时间自动聚合为一个课程任务包。</p>
      </div>
      <div class="actions">
        <button class="btn ghost small" id="clear-files">全部清空</button>
      </div>
    </div>
    <div class="card-body">
      <div class="dropzone" id="dropzone" role="button" tabindex="0">
        <div class="dz-icon">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#2563eb"
            stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 16V4m0 0 4 4m-4-4L8 8"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>
          </svg>
        </div>
        <h3>拖入文件，或点击选择</h3>
        <p>视频 / 音频为必选；课件与板书照片可同时投喂</p>
        <div class="exts">
          <span>.mp4</span><span>.mkv</span><span>.mp3</span><span>.m4a</span>
          <span>.pdf</span><span>.pptx</span><span>.jpg</span><span>.png</span>
        </div>
        <input type="file" id="file-input" multiple hidden
          accept=".mp4,.mkv,.mov,.avi,.webm,.flv,.wmv,.m4v,.mpeg,.mpg,.ts,.m4a,.mp3,.wav,.aac,.flac,.ogg,.opus,.wma,.pdf,.pptx,.ppt,.png,.jpg,.jpeg,.webp,.bmp,.gif,.tif,.tiff">
      </div>
      <div id="groups" class="groups"></div>
      <div class="empty" id="groups-empty">还没有文件。拖入一讲素材后会在这里生成任务包。</div>
    </div>
  </section>

  <section class="card" id="step2">
    <div class="card-hd">
      <div class="step-no">02</div>
      <div>
        <h2>选择笔记模板</h2>
        <p class="sub">模板会改写 Agent 的写作结构，但保留公式、来源分层与自测题等硬约束。</p>
      </div>
    </div>
    <div class="card-body">
      <div class="templates" id="templates"></div>
    </div>
  </section>

  <section class="card" id="step3">
    <div class="card-hd">
      <div class="step-no">03</div>
      <div>
        <h2>生成与交付</h2>
        <p class="sub">确认标题与目标空间；生成过程会实时显示四个阶段。</p>
      </div>
    </div>
    <div class="card-body">
      <div class="grid2">
        <div class="field">
          <label for="meta-title">笔记标题</label>
          <input id="meta-title" placeholder="例如：第 3 讲 极限与连续">
        </div>
        <div class="field">
          <label for="meta-date">讲课日期</label>
          <input id="meta-date" type="date">
        </div>
        <div class="field">
          <label for="meta-domain">学科插件</label>
          <select id="meta-domain">
            <option value="general">通用（无学科插件）</option>
            <option value="math">数学</option>
            <option value="physics">物理</option>
            <option value="cs">计算机</option>
            <option value="humanities">人文</option>
          </select>
        </div>
        <div class="field">
          <label for="meta-course-slug">默认空间标识（可选）</label>
          <input id="meta-course-slug" placeholder="例如 study-notes">
          <span class="hint">推送时可在弹窗里选择已有空间或新建空间；这里只是默认值</span>
        </div>
        <div class="field">
          <label for="meta-course-name">默认空间名称（可选）</label>
          <input id="meta-course-name" placeholder="例如：线性代数 / 旅行计划">
        </div>
        <div class="field">
          <label for="meta-section">节次（可选）</label>
          <input id="meta-section" placeholder="例如：第 3-4 节">
        </div>
      </div>

      <details class="settings">
        <summary>工作台连接设置（可选）</summary>
        <div class="grid3">
          <div class="field">
            <label for="set-gateway">HTTP 网关（8766）</label>
            <input id="set-gateway" placeholder="http://localhost:8766">
          </div>
          <div class="field">
            <label for="set-web">工作台界面（8765）</label>
            <input id="set-web" placeholder="http://localhost:8765">
          </div>
          <div class="field">
            <label for="set-token">Bearer Token（如启用）</label>
            <input id="set-token" type="password" autocomplete="off" placeholder="留空保持不变">
          </div>
        </div>
      </details>

      <div class="gen-bar" style="margin-top:14px">
        <button class="btn primary" id="start-btn">开始生成笔记</button>
        <span class="muted small" id="start-hint">请先在步骤 1 选择一个任务包并确认模板。</span>
      </div>
    </div>
  </section>

  <section class="card progress-card" id="progress-card" hidden>
    <div class="card-hd">
      <div class="step-no">···</div>
      <div style="flex:1;min-width:0">
        <h2>生成进度</h2>
        <p class="sub" id="progress-sub">任务已创建，等待开始…</p>
      </div>
      <div class="actions">
        <span class="badge blue" id="job-status">排队中</span>
      </div>
    </div>
    <div class="card-body">
      <div class="progress-head">
        <div class="bar"><i id="progress-bar"></i></div>
        <span class="muted small" id="progress-percent">0%</span>
      </div>
      <div class="phases" id="phases"></div>
      <details class="logbox" id="logbox" hidden>
        <summary>查看运行日志（最后 6000 字符）</summary>
        <pre id="log-text"></pre>
      </details>
    </div>
  </section>

  <section class="card result" id="result" hidden>
    <div class="card-hd">
      <div class="step-no">✓</div>
      <div>
        <h2>生成完成</h2>
        <p class="sub" id="result-sub">PDF 已在本地生成。</p>
      </div>
    </div>
    <div class="card-body">
      <div class="result-grid">
        <div class="pdf-box"><iframe id="pdf-frame" title="PDF 预览"></iframe></div>
        <div class="result-side">
          <div class="kv" id="result-kv"></div>
          <div class="actions">
            <button class="btn" id="open-folder">打开所在文件夹</button>
            <button class="btn primary" id="push-btn">一键推送到学习工作台</button>
            <button class="btn ghost" id="again-btn">再生成一讲</button>
          </div>
          <p class="muted small" style="margin-top:10px">
            推送会把 PDF、Markdown 与知识砖写入所选空间的
            <code>imports/</code>，并在「空间与资料」的「导入笔记」中展示。
          </p>
        </div>
      </div>
    </div>
  </section>
</main>

<div class="modal-mask" id="push-mask">
  <div class="modal">
    <header><b>推送到学习工作台</b><span class="spacer"></span>
      <button class="btn ghost small" id="push-close">关闭</button></header>
    <div class="modal-body">
      <div class="field">
        <label for="push-space">目标空间</label>
        <div style="display:flex;gap:8px;align-items:center">
          <select id="push-space" style="flex:1"></select>
          <button class="btn ghost small" id="push-space-refresh" type="button">刷新</button>
        </div>
        <span class="hint" id="push-space-hint">从工作台读取已有空间（生活 / 项目 / 学习）；也可新建。</span>
      </div>
      <div id="push-new-space" hidden>
        <div class="grid2">
          <div class="field"><label for="push-new-name">新空间名称</label>
            <input id="push-new-name" placeholder="例如：线性代数 / 旅行计划"></div>
          <div class="field"><label for="push-new-slug">空间标识（可选）</label>
            <input id="push-new-slug" placeholder="留空自动生成"></div>
          <div class="field"><label for="push-new-category">分类</label>
            <select id="push-new-category">
              <option value="study">学习</option>
              <option value="life">生活</option>
              <option value="project">项目</option>
              <option value="work">工作</option>
              <option value="">通用</option>
            </select></div>
          <div class="field"><label for="push-new-domain">领域 / 标签（可选）</label>
            <input id="push-new-domain" placeholder="数学 / 生活 / 项目…"></div>
        </div>
      </div>
      <div id="push-manual" hidden>
        <div class="grid2">
          <div class="field"><label for="push-slug">空间标识</label>
            <input id="push-slug" placeholder="study-notes"></div>
          <div class="field"><label for="push-name">空间名称</label>
            <input id="push-name" placeholder="例如：学习笔记"></div>
        </div>
        <span class="hint">手动模式：推送时若空间不存在会自动创建（分类为通用）。</span>
      </div>
      <div class="grid3" style="margin-top:10px">
        <div class="field"><label for="push-gateway">HTTP 网关（8766）</label>
          <input id="push-gateway" placeholder="http://localhost:8766"></div>
        <div class="field"><label for="push-web">工作台界面（8765）</label>
          <input id="push-web" placeholder="http://localhost:8765"></div>
        <div class="field"><label for="push-token">Bearer Token（如启用）</label>
          <input id="push-token" type="password" autocomplete="off" placeholder="留空使用已保存值"></div>
      </div>
      <label class="muted small" style="display:flex;gap:6px;align-items:center;margin-top:12px">
        <input type="checkbox" id="push-remember" checked style="width:15px;height:15px;padding:0">
        记住本次网关 / 界面地址、空间选择与 Token
      </label>
      <div id="push-result"></div>
    </div>
    <div class="modal-foot">
      <button class="btn ghost" id="push-cancel">取消</button>
      <button class="btn primary" id="push-submit">开始推送</button>
    </div>
  </div>
</div>

<div class="modal-mask" id="help-mask">
  <div class="modal">
    <header><b>三步使用说明</b><span class="spacer"></span>
      <button class="btn ghost small" id="help-close">关闭</button></header>
    <div class="modal-body">
      <p><b>1. 拖拽投喂</b>：一讲一个任务包，音视频必选；同一天的 PDF/PPTX 与板书照片会自动归入同一包。</p>
      <p style="margin-top:8px"><b>2. 选择模板</b>：标准精讲 / 考前速成 / 习题复盘 / 快速大纲，随时可切换。</p>
      <p style="margin-top:8px"><b>3. 生成交付</b>：四阶段进度完成后可内嵌预览 PDF，并选择「打开文件夹」或「推送工作台」。</p>
      <p class="muted small" style="margin-top:12px">所有处理都在本机完成；媒体不会上传。若缺少 FFmpeg / Whisper / XeLaTeX，
        任务会给出阶段日志与降级说明。</p>
    </div>
    <div class="modal-foot"><button class="btn primary" id="help-ok">知道了</button></div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g,
  c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const state = {
  config: null,
  files: [],
  groups: [],
  selectedGroupId: "",
  templateId: "standard",
  running: false,
  job: null,
  pollTimer: null,
  resultShown: false,
  settings: {},
};
const KIND_BADGE = {video:["blue","视频"],audio:["violet","音频"],
  doc:["amber","课件"],image:["green","板书"],other:["slate","文件"]};
const PHASE_ICON = {pending:"·",running:"…",done:"✓",warn:"!",failed:"×",skipped:"–"};
const STATUS_LABEL = {queued:"排队中",running:"生成中",done:"已完成",
  warn:"完成（编译降级）",failed:"失败"};

function toast(text){const t=$("#toast");t.textContent=text;t.classList.add("show");
  clearTimeout(t._timer);t._timer=setTimeout(()=>t.classList.remove("show"),2400);}
function fmtSize(bytes){const n=Number(bytes||0);if(!n)return "";
  const KB=1024, MB=KB*1024, GB=MB*1024;
  if(n<KB)return n+" B";if(n<MB)return (n/KB).toFixed(1)+" KB";
  if(n<GB)return (n/MB).toFixed(1)+" MB";
  return (n/GB).toFixed(2)+" GB";}
function badge(cls,text){return `<span class="badge ${cls}">${esc(text)}</span>`;}
async function api(path, options){
  const res = await fetch(path, options || {});
  let data; try{ data = await res.json(); }catch(e){ throw new Error("响应不是 JSON"); }
  if(!res.ok || data.ok === false){
    const err = data.error; throw new Error(
      typeof err === "string" ? err : (err && err.message) || "请求失败");
  }
  return data;
}
function postJson(path, payload){
  return api(path,{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify(payload || {})});
}

/* ---------- 模板示意图 ---------- */
function diagram(kind){
  const line = (x1,y1,x2,y2,color,w=3)=>`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"
    stroke="${color}" stroke-width="${w}" stroke-linecap="round"/>`;
  if(kind === "cheatsheet"){
    return `<svg width="150" height="70" viewBox="0 0 150 70">
      <rect x="8" y="7" width="62" height="56" rx="6" fill="#fff" stroke="#f3dc9b"/>
      <rect x="80" y="7" width="62" height="56" rx="6" fill="#fff" stroke="#f3dc9b"/>
      ${[16,25,34,43].map(y=>line(16,y,60,y,"#d9b45b",2.4)).join("")}
      ${[16,25,34,43].map(y=>line(88,y,132,y,"#d9b45b",2.4)).join("")}
      <rect x="16" y="51" width="46" height="6" rx="3" fill="#fde68a"/>
      <rect x="88" y="51" width="32" height="6" rx="3" fill="#fde68a"/></svg>`;
  }
  if(kind === "practice"){
    return `<svg width="150" height="70" viewBox="0 0 150 70">
      <rect x="9" y="7" width="132" height="56" rx="7" fill="#fff" stroke="#99f6e4"/>
      ${[0,1,2].map(i=>`<circle cx="22" cy="${19+i*16}" r="7" fill="#ccfbf1"/>
        <text x="22" y="${22+i*16}" text-anchor="middle" font-size="8" fill="#0f766e">${i+1}</text>
        ${line(34,19+i*16,132,19+i*16,"#5eead4",3)}`).join("")}</svg>`;
  }
  if(kind === "outline"){
    return `<svg width="150" height="70" viewBox="0 0 150 70">
      <rect x="10" y="9" width="58" height="12" rx="4" fill="#ede9fe"/>
      <rect x="24" y="29" width="52" height="10" rx="4" fill="#ede9fe"/>
      <rect x="24" y="45" width="52" height="10" rx="4" fill="#ede9fe"/>
      <rect x="88" y="29" width="52" height="10" rx="4" fill="#ede9fe"/>
      ${line(39,21,39,29,"#c4b5fd",2.4)}${line(39,39,39,45,"#c4b5fd",2.4)}
      ${line(76,34,88,34,"#c4b5fd",2.4)}</svg>`;
  }
  return `<svg width="150" height="70" viewBox="0 0 150 70">
    <rect x="12" y="6" width="78" height="58" rx="7" fill="#fff" stroke="#bfdbfe"/>
    ${[18,28,38,48].map(y=>line(22,y,74,y,"#93c5fd",3)).join("")}
    <rect x="98" y="14" width="40" height="18" rx="5" fill="#eff6ff"/>
    <rect x="98" y="38" width="40" height="18" rx="5" fill="#eff6ff"/>
    ${line(104,23,130,23,"#60a5fa",2.6)}${line(104,47,126,47,"#60a5fa",2.6)}</svg>`;
}
function renderTemplates(){
  const box = $("#templates");
  const templates = (state.config && state.config.templates) || [];
  box.innerHTML = templates.map(t=>`
    <button type="button" class="tpl ${t.id===state.templateId?"selected":""}" data-template="${esc(t.id)}">
      <span class="pick">✓</span>
      <div class="diagram">${diagram(t.diagram)}</div>
      <h3 class="accent-${esc(t.accent)}">${esc(t.name)}</h3>
      <div class="tagline">${esc(t.tagline)}</div>
      <ul>${(t.bullets||[]).map(x=>`<li>${esc(x)}</li>`).join("")}</ul>
    </button>`).join("");
  box.querySelectorAll("[data-template]").forEach(btn=>{
    btn.onclick = ()=>{ state.templateId = btn.dataset.template; renderTemplates(); };
  });
}

/* ---------- 文件与聚合 ---------- */
function addFiles(fileList){
  const incoming = Array.from(fileList || []);
  const known = new Set(state.files.map(f=>`${f.name}|${f.size}|${f.lastModified}`));
  let added = 0;
  for(const file of incoming){
    const key = `${file.name}|${file.size}|${file.lastModified}`;
    if(known.has(key)) continue;
    known.add(key); state.files.push(file); added++;
  }
  if(!added){ toast("文件已在任务包中。"); return; }
  refreshPlan();
}
async function refreshPlan(){
  try{
    const meta = state.files.map(f=>({name:f.name,size:f.size,last_modified:f.lastModified}));
    const data = await postJson("/api/plan",{files:meta});
    state.groups = data.groups;
    if(!state.groups.some(g=>g.group_id===state.selectedGroupId)){
      const first = state.groups.find(g=>g.ready) || state.groups[0];
      state.selectedGroupId = first ? first.group_id : "";
    }
    renderGroups();
    syncMetaFromGroup();
  }catch(err){ toast(err.message); }
}
function selectedGroup(){
  return state.groups.find(g=>g.group_id===state.selectedGroupId) || null;
}
function filesForGroup(group){
  if(!group) return [];
  const keys = new Set((group.files||[]).map(f=>`${f.name}|${f.size}`));
  return state.files.filter(f=>keys.has(`${f.name}|${f.size}`));
}
function renderGroups(){
  const box = $("#groups");
  $("#groups-empty").hidden = state.groups.length > 0;
  box.innerHTML = state.groups.map(g=>{
    const counts = g.counts || {};
    return `<div class="group ${g.group_id===state.selectedGroupId?"selected":""}" data-group="${esc(g.group_id)}">
      <div class="group-hd">
        <span class="date">${esc(g.date)}</span>
        <input class="title-input" data-gtitle="${esc(g.group_id)}" value="${esc(g.title)}"
          aria-label="任务包标题">
        <div class="actions">
          <button class="btn small ghost" data-remove-group="${esc(g.group_id)}">移除</button>
        </div>
      </div>
      <div class="files">
        ${(g.files||[]).map(f=>{
          const kb = KIND_BADGE[f.kind] || KIND_BADGE.other;
          return `<span class="file-chip">${badge(kb[0],kb[1])}
            <span title="${esc(f.name)}">${esc(f.name)}</span>
            <span class="muted small">${fmtSize(f.size)}</span></span>`;
        }).join("")}
      </div>
      <div class="meta small muted" style="margin-top:6px">
        视频 ${counts.video||0} · 音频 ${counts.audio||0} · 课件 ${counts.doc||0} · 板书 ${counts.image||0}
        ${g.ready?"":" · 缺少音视频"}
      </div>
      ${(g.warnings||[]).length?`<div class="warn">${g.warnings.map(esc).join("；")}</div>`:""}
    </div>`;
  }).join("");

  box.querySelectorAll(".group").forEach(card=>{
    card.addEventListener("click", ev=>{
      if(ev.target.closest("input,button")) return;
      state.selectedGroupId = card.dataset.group;
      renderGroups(); syncMetaFromGroup();
    });
  });
  box.querySelectorAll("[data-gtitle]").forEach(input=>{
    input.addEventListener("input", ()=>{
      const group = state.groups.find(g=>g.group_id===input.dataset.gtitle);
      if(group) group.title = input.value;
      syncMetaFromGroup();
    });
  });
  box.querySelectorAll("[data-remove-group]").forEach(btn=>{
    btn.onclick = ()=>{
      const group = state.groups.find(g=>g.group_id===btn.dataset.removeGroup);
      const keys = new Set((group?.files||[]).map(f=>`${f.name}|${f.size}`));
      state.files = state.files.filter(f=>!keys.has(`${f.name}|${f.size}`));
      refreshPlan();
    };
  });
}
function syncMetaFromGroup(){
  const group = selectedGroup();
  if(!group) return;
  if(!state.running){
    $("#meta-title").value = group.title || "";
    $("#meta-date").value = group.date || "";
    const slug = slugify(group.title || "", group.date || "");
    if(!$("#meta-course-slug").dataset.touched) $("#meta-course-slug").value = slug;
    $("#start-hint").textContent = group.ready
      ? `将生成：${group.title || group.date}（${group.files.length} 个文件）`
      : "该任务包缺少音视频文件，请补充后再生成。";
  }
}
function slugify(title, date){
  const words = String(title||"").toLowerCase().match(/[a-z0-9]+/g) || [];
  let slug = words.join("-").slice(0,40).replace(/^-+|-+$/g,"");
  if(slug.replace(/[^a-z0-9]/g,"").length < 2){
    slug = "note-" + String(date||"").replace(/[^0-9]/g,"");
  }
  return slug || "note";
}

/* ---------- 拖拽事件 ---------- */
const dropzone = $("#dropzone");
dropzone.addEventListener("click", ()=>$("#file-input").click());
dropzone.addEventListener("keydown", ev=>{
  if(ev.key === "Enter" || ev.key === " "){ ev.preventDefault(); $("#file-input").click(); }
});
$("#file-input").addEventListener("change", ev=>{
  addFiles(ev.target.files); ev.target.value = "";
});
["dragenter","dragover"].forEach(name=>dropzone.addEventListener(name, ev=>{
  ev.preventDefault(); dropzone.classList.add("drag");
}));
["dragleave","drop"].forEach(name=>dropzone.addEventListener(name, ev=>{
  ev.preventDefault(); dropzone.classList.remove("drag");
}));
dropzone.addEventListener("drop", ev=>{
  if(ev.dataTransfer && ev.dataTransfer.files) addFiles(ev.dataTransfer.files);
});
window.addEventListener("dragover", ev=>ev.preventDefault());
window.addEventListener("drop", ev=>{
  if(!ev.target.closest("#dropzone")) ev.preventDefault();
});
$("#clear-files").onclick = ()=>{
  if(state.running) return;
  state.files = []; state.groups = []; state.selectedGroupId = "";
  renderGroups(); syncMetaFromGroup();
};

/* ---------- 生成流程 ---------- */
$("#start-btn").onclick = async ()=>{
  if(state.running) return;
  const group = selectedGroup();
  if(!group){ toast("请先拖入文件并选择一个任务包。"); return; }
  if(!group.ready){ toast("该任务包缺少音视频文件。"); return; }
  const title = ($("#meta-title").value || group.title || group.date).trim();
  const date = $("#meta-date").value || group.date;
  const domain = $("#meta-domain").value || "general";
  const section = $("#meta-section").value.trim();
  const files = filesForGroup(group);
  if(!files.length){ toast("任务包没有可上传的文件。"); return; }

  state.running = true;
  state.resultShown = false;
  $("#start-btn").disabled = true;
  $("#start-btn").textContent = "正在创建任务…";
  $("#result").hidden = true;
  $("#progress-card").hidden = false;
  $("#progress-sub").textContent = "正在上传素材…";
  $("#job-status").textContent = "上传中";
  $("#phases").innerHTML = "";
  $("#logbox").hidden = true;
  $("#progress-bar").style.width = "0%";
  $("#progress-percent").textContent = "0%";
  $("#progress-card").scrollIntoView({behavior:"smooth", block:"start"});

  const sessionId = (group.group_id + "-" + Date.now().toString(36).slice(-4))
    .replace(/[^A-Za-z0-9._-]/g,"-").slice(0,80);
  try{
    let uploaded = 0;
    for(const file of files){
      $("#progress-sub").textContent = `正在上传 ${uploaded+1}/${files.length}：${file.name}`;
      const url = `/api/upload?session_id=${encodeURIComponent(sessionId)}&name=${encodeURIComponent(file.name)}`;
      const res = await fetch(url,{method:"POST",body:file,
        headers:{"Content-Type":"application/octet-stream"}});
      const data = await res.json().catch(()=>({}));
      if(!res.ok || data.ok === false){
        const err = data.error;
        throw new Error(typeof err==="string"?err:(err&&err.message)||`上传失败：${file.name}`);
      }
      uploaded++;
    }
    $("#progress-sub").textContent = "素材上传完成，正在启动生成任务…";
    const data = await postJson("/api/jobs",{
      session_id: sessionId, template: state.templateId,
      title, date, domain, section });
    state.job = data.job;
    renderJob(data.job);
    pollJob();
  }catch(err){
    resetRunState();
    toast(err.message);
    $("#job-status").textContent = "失败";
    $("#progress-sub").textContent = err.message;
  }
};
function resetRunState(){
  state.running = false;
  $("#start-btn").disabled = false;
  $("#start-btn").textContent = "开始生成笔记";
}
function phaseRow(phase){
  const icon = PHASE_ICON[phase.status] || "·";
  return `<div class="phase ${esc(phase.status)}">
    <span class="dot">${icon}</span>
    <div><div class="p-label">${esc(phase.label)}</div>
      <div class="p-hint">${esc(phase.hint||"")}</div></div>
    <div class="p-detail">${esc(phase.detail||"")}</div>
  </div>`;
}
function renderJob(job){
  state.job = job;
  const phases = job.phases || [];
  const finished = ["done","skipped","warn","failed"];
  const complete = phases.filter(p=>finished.includes(p.status)).length;
  const running = phases.some(p=>p.status==="running") ? 0.5 : 0;
  const percent = Math.min(100, Math.round((complete + running) / 4 * 100));
  $("#progress-bar").style.width = percent + "%";
  $("#progress-percent").textContent = percent + "%";
  $("#progress-sub").textContent = `${job.template_name || job.template} · ${job.title}`;
  $("#job-status").textContent = STATUS_LABEL[job.status] || job.status;
  $("#job-status").className = "badge " + (
    job.status==="done"?"green":job.status==="failed"?"red":
    job.status==="warn"?"amber":"blue");
  $("#phases").innerHTML = phases.map(phaseRow).join("");
  if(job.log_tail){
    $("#logbox").hidden = false;
    $("#log-text").textContent = job.log_tail;
  }
  if(job.error && job.status==="failed"){
    $("#progress-sub").textContent = job.error;
  }
  if(job.status === "done" || job.status === "warn"){
    showResult(job);
  }
  if(job.status === "failed"){
    resetRunState();
    $("#start-btn").textContent = "重新生成";
  }
}
function showResult(job){
  if(state.resultShown) return;
  state.resultShown = true;
  const box = $("#result");
  box.hidden = false;
  $("#result-sub").textContent = job.status === "warn"
    ? "文本产物已生成，但 PDF 编译未通过；可查看日志或补装 XeLaTeX 后重试。"
    : "PDF 已在本地生成，可预览、打开文件夹或推送到学习工作台。";
  $("#pdf-frame").src = `/api/jobs/${encodeURIComponent(job.job_id)}/pdf`;
  const compile = (job.report && job.report.compile) || {};
  $("#result-kv").innerHTML = `
    <div><b>任务</b>${esc(job.job_id)}</div>
    <div><b>模板</b>${esc(job.template_name || job.template)}</div>
    <div><b>日期</b>${esc(job.date || "未填写")}</div>
    <div><b>编译</b>${esc(compile.status || "unknown")}</div>`;
  $("#push-slug").value = $("#meta-course-slug").value || slugify(job.title, job.date);
  $("#push-name").value = $("#meta-course-name").value || job.title || "";
  $("#push-gateway").value = state.settings.workbench_url || "http://localhost:8766";
  $("#push-web").value = state.settings.workbench_web || "http://localhost:8765";
  $("#push-token").value = "";
  box.scrollIntoView({behavior:"smooth", block:"start"});
  resetRunState();
  $("#start-btn").textContent = "再生成一讲";
}
async function pollJob(){
  if(!state.job) return;
  try{
    const data = await api(`/api/jobs/${encodeURIComponent(state.job.job_id)}`);
    renderJob(data.job);
    if(["done","warn","failed"].includes(data.job.status)) return;
    state.pollTimer = setTimeout(pollJob, 1200);
  }catch(err){
    toast(err.message);
    resetRunState();
  }
}

/* ---------- 产物操作与推送 ---------- */
$("#open-folder").onclick = async ()=>{
  if(!state.job) return;
  try{
    const data = await postJson(`/api/jobs/${encodeURIComponent(state.job.job_id)}/open-folder`,{});
    toast("已打开：" + data.folder);
  }catch(err){ toast(err.message); }
};
$("#again-btn").onclick = ()=>{
  $("#progress-card").hidden = true;
  $("#result").hidden = true;
  state.resultShown = false;
  state.job = null;
  resetRunState();
  $("#start-btn").textContent = "开始生成笔记";
  window.scrollTo({top:0, behavior:"smooth"});
};
let PUSH_SPACES = [];
function spaceCategoryText(category, label){
  return label || ({life:"生活", project:"项目", work:"工作", study:"学习"}[category] || "通用");
}
function syncPushSpaceMode(){
  const mode = $("#push-space").value;
  $("#push-new-space").hidden = mode !== "__new";
  $("#push-manual").hidden = mode !== "__manual";
}
function renderSpaceOptions(preferred){
  const select = $("#push-space");
  const options = PUSH_SPACES.map(space=>
    `<option value="${esc(space.slug)}">${esc(space.name)} · ${esc(spaceCategoryText(space.category, space.category_label))}</option>`
  ).join("");
  select.innerHTML = options +
    `<option value="__new">＋ 新建空间…</option>` +
    `<option value="__manual">手动填写空间标识…</option>`;
  if(preferred && PUSH_SPACES.some(space=>space.slug === preferred)){
    select.value = preferred;
  }else if(PUSH_SPACES.length){
    select.value = PUSH_SPACES[0].slug;
  }else{
    select.value = "__new";
  }
  syncPushSpaceMode();
}
async function loadPushSpaces(){
  if(!state.job) return;
  const select = $("#push-space");
  const hint = $("#push-space-hint");
  select.disabled = true;
  select.innerHTML = `<option value="__loading">正在读取工作台空间…</option>`;
  try{
    const web = $("#push-web").value.trim();
    const data = await api(`/api/workbench/spaces?web=${encodeURIComponent(web)}`);
    PUSH_SPACES = data.spaces || [];
    renderSpaceOptions(state.settings.last_course_slug || "");
    hint.textContent = PUSH_SPACES.length
      ? `已读取 ${PUSH_SPACES.length} 个空间（含生活 / 项目 / 学习分类）；可选择或新建。`
      : "工作台还没有空间；可直接新建一个。";
  }catch(err){
    PUSH_SPACES = [];
    select.innerHTML = `<option value="__new">＋ 新建空间…</option>` +
      `<option value="__manual">手动填写空间标识…</option>`;
    select.value = "__manual";
    syncPushSpaceMode();
    hint.textContent = "读取空间失败：" + err.message +
      "；可手动填写空间标识后直接推送。";
  }finally{
    select.disabled = false;
  }
}
function openPush(){
  if(!state.job) return;
  $("#push-result").innerHTML = "";
  const job = state.job;
  $("#push-gateway").value = state.settings.workbench_url || "http://localhost:8766";
  $("#push-web").value = state.settings.workbench_web || "http://localhost:8765";
  $("#push-token").value = "";
  $("#push-slug").value = $("#meta-course-slug").value || slugify(job.title, job.date);
  $("#push-name").value = $("#meta-course-name").value || job.title || "";
  $("#push-new-name").value = $("#meta-course-name").value || job.title || "";
  $("#push-new-slug").value = $("#meta-course-slug").value || "";
  $("#push-new-domain").value = $("#meta-domain").value || "";
  $("#push-mask").classList.add("open");
  loadPushSpaces();
}
$("#push-space").onchange = syncPushSpaceMode;
$("#push-space-refresh").onclick = ()=>loadPushSpaces();
$("#push-btn").onclick = openPush;
$("#push-close").onclick = $("#push-cancel").onclick = ()=>{
  $("#push-mask").classList.remove("open");
};
$("#push-mask").addEventListener("click", ev=>{
  if(ev.target === $("#push-mask")) $("#push-mask").classList.remove("open");
});
$("#push-submit").onclick = async ()=>{
  if(!state.job) return;
  const btn = $("#push-submit");
  btn.disabled = true; btn.textContent = "推送中…";
  try{
    const mode = $("#push-space").value;
    const web = $("#push-web").value.trim();
    const token = $("#push-token").value;
    let slug = "", name = "", createdSpace = null;
    if(mode === "__new"){
      name = $("#push-new-name").value.trim();
      if(!name) throw new Error("请填写新空间名称。");
      const created = await postJson("/api/workbench/space", {
        name,
        slug: $("#push-new-slug").value.trim(),
        category: $("#push-new-category").value,
        domain: $("#push-new-domain").value.trim(),
        web, token,
      });
      createdSpace = created.space || {};
      slug = String(createdSpace.slug || "").trim();
      name = String(createdSpace.name || name).trim();
    }else if(mode === "__manual"){
      slug = $("#push-slug").value.trim();
      name = $("#push-name").value.trim();
    }else{
      const space = PUSH_SPACES.find(item=>item.slug === mode);
      if(!space) throw new Error("请选择一个目标空间。");
      slug = space.slug;
      name = space.name;
    }
    if(!slug) throw new Error("缺少空间标识。");
    const data = await postJson(
      `/api/jobs/${encodeURIComponent(state.job.job_id)}/push`, {
        course_slug: slug,
        course_name: name,
        workbench_url: $("#push-gateway").value.trim(),
        workbench_web: web,
        workbench_token: token,
        remember: $("#push-remember").checked,
      });
    const imported = data.import || {};
    const files = (imported.files || []).length;
    const createdLine = createdSpace
      ? `已新建空间 <b>${esc(createdSpace.name || name)}</b> · ` : "";
    $("#push-result").innerHTML = `<div class="push-result">
      ${createdLine}已推送：import_id <b>${esc(imported.import_id || "")}</b> ·
      空间 <b>${esc(imported.course_slug || slug)}</b> · ${files} 个文件
      ${data.workbench_web?` · <a href="${esc(data.workbench_web)}/#spaces"
        target="_blank" rel="noreferrer">前往空间查看</a>`:""}
    </div>`;
    if(createdSpace && !PUSH_SPACES.some(item=>item.slug === slug)){
      PUSH_SPACES.push({
        slug,
        name: createdSpace.name || name,
        category: createdSpace.category || "",
        category_label: createdSpace.category_label || "通用",
      });
    }
    state.settings.workbench_url = $("#push-gateway").value.trim();
    state.settings.workbench_web = web;
    state.settings.last_course_slug = slug;
    state.settings.last_course_name = name;
    if(token) state.settings.has_workbench_token = true;
    toast("推送成功");
  }catch(err){
    $("#push-result").innerHTML = `<div class="push-result" style="border-color:var(--red-line);
      background:var(--red-bg);color:var(--red)">${esc(err.message)}</div>`;
  }finally{
    btn.disabled = false; btn.textContent = "开始推送";
  }
};

/* ---------- 设置 / 说明 / 初始化 ---------- */
["#meta-course-slug"].forEach(sel=>{
  const el = $(sel);
  el.addEventListener("input", ()=>{ el.dataset.touched = "1"; });
});
$("#help-btn").onclick = ()=>$("#help-mask").classList.add("open");
$("#help-close").onclick = $("#help-ok").onclick = ()=>{
  $("#help-mask").classList.remove("open");
};
$$(".step-chip").forEach(chip=>{
  chip.onclick = ()=>{
    const target = $("#" + chip.dataset.jump);
    if(target) target.scrollIntoView({behavior:"smooth", block:"start"});
  };
});
async function loadConfig(){
  try{
    const data = await api("/api/config");
    state.config = data;
    state.settings = data.settings || {};
    state.templateId = (data.templates[0] && data.templates[0].id) || "standard";
    renderTemplates();
    $("#set-gateway").value = state.settings.workbench_url || "";
    $("#set-web").value = state.settings.workbench_web || "";
    $("#workbench-link").href = (state.settings.workbench_web || "http://localhost:8765/") + "/";
    if(state.settings.last_course_slug){
      $("#meta-course-slug").value = state.settings.last_course_slug;
      $("#meta-course-slug").dataset.touched = "1";
    }
    if(state.settings.last_course_name){
      $("#meta-course-name").value = state.settings.last_course_name;
    }
    $("#meta-date").value = new Date().toISOString().slice(0,10);
  }catch(err){ toast(err.message); }
}
async function checkService(){
  try{ await api("/api/health"); $("#svc").classList.remove("offline"); }
  catch(err){ $("#svc").classList.add("offline"); }
}
window.addEventListener("DOMContentLoaded", ()=>{
  checkService(); loadConfig();
  renderGroups(); syncMetaFromGroup();
});
</script>
</body>
</html>
"""
