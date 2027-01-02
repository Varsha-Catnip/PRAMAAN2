"""
PRAMAAN web app look and feel (design 3): CSS, JavaScript, icons and page templates in one file, so there are no folders to create.

THEME: only the senior's eight colours (SANMAR dashboard):
    page #1C1C1C   cards #202020   green #5FD34A   lime #A4FF1A   text #F1F1EE   muted #9B9B96
    card border #31522C   divider #2E4F29   text on green #1C1C1C        font: Barlow / Barlow Semi Condensed

DESIGN: the developer's chosen look. A rounded navigation bar, a short summary (amount waiting plus three counts), pill tabs and one
rounded card per payment that opens to its matched details. Static: no floating objects, cursor effects, ticker, rail or scroll animation.
Everything shown is escaped; no inline JavaScript.
"""

ICONS = {
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "minus": '<path d="M6 12h12"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    "chev": '<path d="M6 9l6 6 6-6"/>',
    "left": '<path d="M15 6l-6 6 6 6"/>',
    "right": '<path d="M9 6l6 6-6 6"/>',
}

CSS = r"""
:root{--bg:#1C1C1C;--card:#202020;--green:#5FD34A;--lime:#A4FF1A;--text:#F1F1EE;--muted:#9B9B96;--border:#31522C;--divider:#2E4F29;--on-green:#1C1C1C;
--head:'Barlow Semi Condensed','Barlow','Arial Narrow',sans-serif;--body:'Barlow','Segoe UI',Arial,sans-serif;--ease:cubic-bezier(.22,1,.36,1);--slow:cubic-bezier(.16,1,.3,1)}
*{box-sizing:border-box}
html{background:var(--bg);}
body{margin:0;min-height:100vh;background:radial-gradient(60vw 55vh at 0% 0%,rgba(95,211,74,.14),transparent 70%),radial-gradient(50vw 50vh at 100% 60%,rgba(46,79,41,.50),transparent 70%),var(--bg);background-attachment:fixed;color:var(--text);font-family:var(--body);font-size:16px;line-height:1.5;overflow-x:hidden;}
a{color:var(--lime);text-decoration:none}
.nav{position:fixed;top:16px;left:50%;transform:translateX(-50%);z-index:60;width:min(1180px,calc(100% - 28px));display:flex;align-items:center;gap:20px;padding:9px 12px 9px 20px;border-radius:999px;background:var(--card);border:1px solid var(--border);box-shadow:0 12px 50px rgba(28,28,28,.7);}
.logo{display:flex;align-items:center;gap:11px;color:var(--text)}
.logo b{font-family:var(--head);font-weight:800;font-size:22px;letter-spacing:.14em}
.hex{width:34px;height:34px;flex:none;display:grid;place-items:center;background:var(--green);color:var(--on-green);clip-path:polygon(50% 0,93% 25%,93% 75%,50% 100%,7% 75%,7% 25%)}
.hex svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round}
.links{display:flex;gap:2px;margin:0 auto}
.links a,.links span{font-family:var(--head);font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:13.5px;padding:8px 13px;border-radius:999px;color:var(--muted);white-space:nowrap}
.links a.on{background:var(--green);color:var(--on-green)}
.links a:not(.on):hover{color:var(--text)}
.links .soon{opacity:.55}.links .soon em{font-style:normal;font-size:10px;letter-spacing:.12em;border:1px solid var(--border);border-radius:999px;padding:1px 7px;margin-left:8px}
.me{display:flex;align-items:center;gap:10px}
.av{width:36px;height:36px;border-radius:50%;display:grid;place-items:center;background:var(--lime);color:var(--on-green);font-family:var(--head);font-weight:800}
.me b{font-weight:600}
.wrap{position:relative;z-index:1;max-width:1180px;margin:0 auto;padding:110px 20px 120px}
.btn{font-family:var(--head);font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:14px;cursor:pointer;border-radius:999px;padding:11px 24px;border:1px solid var(--green);background:var(--green);color:var(--on-green);display:inline-flex;align-items:center;gap:9px;}
.btn:hover{box-shadow:0 0 30px rgba(164,255,26,.45)}
.btn:disabled{opacity:.4;cursor:not-allowed;box-shadow:none}
.btn.ghost{background:transparent;color:var(--green)}
.btn.reject{background:transparent;color:var(--text);border:1px dashed var(--muted)}
.btn.reject:hover{border-color:var(--lime);color:var(--lime);box-shadow:none}
.btn.small{padding:8px 18px;font-size:13px}
.card{position:relative;background:rgba(32,32,32,.9);border:1px solid var(--border);border-radius:22px}
.eyebrow2{position:relative;display:flex;flex-direction:column;gap:3px;padding-left:48px;font-family:var(--head);font-weight:700;text-transform:uppercase;letter-spacing:.18em;font-size:13px;color:var(--muted)}
.tabbar{position:sticky;top:88px;z-index:30;margin-bottom:18px;display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.tabs2{position:relative;display:inline-flex;gap:2px;padding:5px;border-radius:999px;background:var(--card);border:1px solid var(--border);box-shadow:0 10px 40px rgba(28,28,28,.6)}
.tabs2 a{position:relative;z-index:1;font-family:var(--head);font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:14px;padding:9px 20px;border-radius:999px;color:var(--muted);}
.tabs2 a b{margin-left:8px;font-weight:800}
.tabs2 a.on{color:var(--on-green);background:var(--green)}.tabs2 a:not(.on):hover{color:var(--text)}
select{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:999px;padding:9px 16px;font-family:var(--body);font-size:15px}
.bulk{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 20px;margin-bottom:16px;border:1px dashed var(--border);border-radius:18px;background:rgba(32,32,32,.6)}
.bulk label{color:var(--muted);display:flex;align-items:center;gap:8px}
.grow{flex:1}
input[type=checkbox]{accent-color:var(--green);width:18px;height:18px}
.p2{position:relative;margin-bottom:12px;overflow:hidden}
.p2:hover{border-color:var(--green)}
.p2 .stripe{position:absolute;left:0;top:0;bottom:0;width:5px;background:var(--green)}
.p2.cl-partially_paid .stripe{background:var(--lime)}
.p2.cl-unmatched .stripe{background:repeating-linear-gradient(180deg,var(--muted) 0 6px,transparent 6px 11px)}
.p2-main{display:flex;align-items:center;gap:18px;flex-wrap:wrap;padding:18px 24px 18px 28px}
.sel{width:20px}
.who2{flex:1 1 230px;min-width:200px}
.cust{font-family:var(--head);font-weight:700;font-size:21px;line-height:1.15}
.invlink{margin-top:5px;display:inline-flex;align-items:center;gap:7px;padding:3px 12px 3px 8px;border-radius:999px;border:1px solid var(--border);background:rgba(95,211,74,.08);color:var(--text);font-weight:600;cursor:pointer;font-family:var(--body);font-size:14px;}
.invlink svg{width:16px;height:16px;fill:none;stroke:var(--green);stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.invlink:hover{border-color:var(--lime);color:var(--lime);box-shadow:0 0 22px rgba(164,255,26,.22)}
.invlink.none{cursor:default;border-style:dashed;color:var(--muted);background:transparent}.invlink.none:hover{transform:none;box-shadow:none;color:var(--muted);border-color:var(--border)}
.amt2{font-family:var(--head);font-weight:800;font-size:32px;line-height:1;min-width:190px;text-align:right}
.badge{display:inline-block;padding:5px 15px;border-radius:999px;font-family:var(--head);font-weight:800;text-transform:uppercase;letter-spacing:.08em;font-size:13px;white-space:nowrap}
.badge.fully_paid{background:var(--green);color:var(--on-green)}
.badge.partially_paid{background:transparent;color:var(--lime);border:1px solid var(--lime)}
.badge.unmatched{background:transparent;color:var(--text);border:1px dashed var(--lime)}
.dd{display:inline-flex;align-items:center;gap:8px;padding:8px 16px;border-radius:999px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:var(--head);font-weight:700;letter-spacing:.06em;text-transform:uppercase;font-size:13px;}
.dd:hover{border-color:var(--green);color:var(--green)}
.dd svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round;}
.p2.open .dd{background:rgba(95,211,74,.14);border-color:var(--green);color:var(--green)}
.p2.open .dd svg{transform:rotate(180deg)}
.state{margin-left:auto;text-align:right;color:var(--muted);font-size:14px;max-width:280px}.state b{color:var(--green)}.state.err b{color:var(--lime)}
.drawer{display:none}
.p2.open .drawer{display:block}
.drawer-in{}
.ttl{margin:4px 0 12px;font-family:var(--head);font-weight:700;color:var(--lime);letter-spacing:.04em;font-size:18px}
.mt{border:1px solid var(--divider);border-radius:16px;overflow:hidden}
.mr{display:grid;grid-template-columns:150px 1.1fr 1.2fr 1.3fr;gap:14px;padding:13px 18px;align-items:center;border-bottom:1px solid var(--divider);}
.mr:last-child{border-bottom:0}
.mr:not(.h):hover{background:rgba(95,211,74,.07)}
.mr.h{background:rgba(46,79,41,.45);font-family:var(--head);font-weight:700;letter-spacing:.14em;text-transform:uppercase;font-size:12px;color:var(--muted);padding:9px 18px}
.mr .f{font-family:var(--head);font-weight:700;letter-spacing:.04em;font-size:16px}
.mr .v span{display:block;overflow-wrap:anywhere}.mr .v span+span{color:var(--muted);font-size:14px;margin-top:2px}
.mr .r{display:flex;align-items:center;gap:10px;font-weight:600}
.ic{width:26px;height:26px;border-radius:50%;flex:none;display:grid;place-items:center}
.ic svg{width:15px;height:15px;fill:none;stroke:currentColor;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}
.ok .ic{background:var(--green);color:var(--on-green)}.ok .r{color:var(--green)}
.bad .ic{background:transparent;color:var(--lime);border:2px dashed var(--lime)}.bad .r{color:var(--lime)}
.na .ic{border:1px solid var(--divider);color:var(--muted)}.na .r,.na .v{color:var(--muted)}
.pills{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0 0}
.pill2{display:inline-flex;align-items:center;gap:8px;padding:5px 14px 5px 7px;border-radius:999px;border:1px solid var(--divider);font-size:14px}
.pill2 .ic{width:20px;height:20px}.pill2 .ic svg{width:12px;height:12px}
.pill2.ok{color:var(--green)}.pill2.bad{color:var(--lime);border-style:dashed;border-color:var(--lime)}.pill2.na{color:var(--muted)}
.desc{margin-top:14px;color:var(--muted);font-size:14px;overflow-wrap:anywhere}.desc b{font-family:var(--head);letter-spacing:.12em;text-transform:uppercase;font-size:12px;margin-right:8px}
.why{margin-top:14px;padding:14px 18px;border-left:3px solid var(--lime);background:rgba(164,255,26,.06);border-radius:0 14px 14px 0}
.why .lbl{font-family:var(--head);font-weight:700;letter-spacing:.14em;text-transform:uppercase;font-size:12px;color:var(--muted);margin-bottom:2px}
.why p{margin:0 0 8px}.why p:last-child{margin:0}
.pager{display:flex;gap:8px;justify-content:center;margin-top:22px}
.pager a{font-family:var(--head);font-weight:700;padding:8px 16px;border-radius:999px;border:1px solid var(--border);color:var(--muted)}
.pager a.on{background:var(--green);color:var(--on-green);border-color:var(--green)}
.overlay{position:fixed;inset:0;z-index:70;background:rgba(28,28,28,.86);display:none;align-items:center;justify-content:center;}
.overlay.on{display:flex}
.modal{width:min(520px,92vw);padding:30px;}
.modal h3{margin:0 0 8px;font-family:var(--head);text-transform:uppercase;letter-spacing:.08em;font-size:24px;color:var(--lime)}
.modal p{color:var(--text)}.modal .note{color:var(--muted);font-size:14px}
.modal .btns{display:flex;gap:10px;justify-content:flex-end;margin-top:20px}
.modal.pdf{width:min(1000px,95vw);padding:18px 20px}
.modal.pdf .bar2{display:flex;align-items:center;gap:12px;margin-bottom:12px}
.modal.pdf h3{margin:0;flex:1;font-size:21px}
.modal.pdf iframe{width:100%;height:min(76vh,860px);border:1px solid var(--border);border-radius:14px;background:var(--bg)}
.toast{position:fixed;right:24px;bottom:24px;z-index:85;padding:15px 20px;max-width:430px;background:var(--card);border:1px solid var(--green);border-radius:16px;box-shadow:0 0 30px rgba(164,255,26,.25);}
.login{position:relative;width:min(470px,94vw);padding:42px 38px;}
.login .lb{display:flex;align-items:center;gap:14px;justify-content:center}
.login .lb .hex{width:50px;height:50px}.login .lb .hex svg{width:24px;height:24px}
.login .lb b{font-family:var(--head);font-weight:800;font-size:46px;letter-spacing:.14em;color:var(--lime);text-shadow:0 0 22px rgba(164,255,26,.5);line-height:1}
.login .t{text-align:center;margin-top:16px;font-family:var(--head);font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:18px;line-height:1.25}
.login .s{text-align:center;color:var(--muted);font-family:var(--head);font-weight:600;letter-spacing:.16em;text-transform:uppercase;font-size:12px;margin:6px 0 26px}
.login label{display:block;margin:14px 0 6px;color:var(--muted);font-family:var(--head);font-weight:600;text-transform:uppercase;letter-spacing:.1em;font-size:12px}
.login input{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:14px;padding:13px 15px;font-family:var(--body);font-size:16px;width:100%;}
.login input:focus{outline:none;border-color:var(--lime);box-shadow:0 0 18px rgba(164,255,26,.28)}
.login input:-webkit-autofill,.login input:-webkit-autofill:hover,.login input:-webkit-autofill:focus{-webkit-text-fill-color:var(--text);-webkit-box-shadow:0 0 0 1000px var(--bg) inset;transition:background-color 5000s ease-in-out 0s;}
.login .btn{width:100%;justify-content:center;margin-top:26px;padding:14px}
.err{margin-top:16px;padding:11px 14px;border:1px dashed var(--lime);color:var(--lime);border-radius:12px;font-size:14px}
.grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:14px;margin-bottom:14px}
.chart{padding:22px 24px}
.chart h4{margin:0 0 16px;font-family:var(--head);font-weight:700;letter-spacing:.14em;text-transform:uppercase;font-size:13px;color:var(--muted)}
.donutwrap{display:flex;gap:26px;align-items:center;flex-wrap:wrap}
.donut{width:170px;height:170px;flex:none}
.donut circle{fill:none;stroke-width:5;transform:rotate(-90deg);transform-origin:50% 50%}
.donut .ring0{stroke:rgba(241,241,238,.10)}
.donut .f{stroke:var(--green)}.donut .p{stroke:var(--lime)}.donut .u{stroke:var(--muted)}
.donut text{fill:var(--text);stroke:none;font-family:var(--head);font-weight:800;font-size:8px;text-anchor:middle}
.donut text.s{font-size:2.6px;font-weight:600;fill:var(--muted);letter-spacing:.2px}
.legend{flex:1;min-width:190px;display:grid;gap:12px}
.legend div{display:grid;grid-template-columns:14px 1fr auto;gap:10px;align-items:baseline}
.legend i{width:10px;height:10px;border-radius:50%;background:var(--green);align-self:center}
.legend i.p{background:var(--lime)}.legend i.u{background:var(--muted)}
.legend b{font-family:var(--head);font-weight:800;font-size:18px}.legend small{display:block;color:var(--muted);font-size:13px}
.rows .ag{grid-template-columns:140px 1fr 190px;padding:9px 0;border:0}
.rows .ag .num{white-space:nowrap}
.rows .ag.hot .bar u{background:var(--lime)}.rows .ag.mute .bar u{background:var(--muted)}
.rows .ag.late2 .num{color:var(--muted)}
.kv{display:grid;grid-template-columns:1fr auto;gap:6px 14px;margin-top:14px;font-size:14px;color:var(--muted)}
.kv b{color:var(--text);text-align:right;font-family:var(--head);font-weight:800;font-size:16px}.kv b.hot{color:var(--lime)}
.split{display:flex;height:16px;border-radius:999px;overflow:hidden;background:rgba(241,241,238,.10);margin:6px 0 12px}
.split u{display:block;height:100%;background:var(--green)}
.cols2{display:flex;align-items:flex-end;gap:10px;height:190px}
.col2{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%;gap:6px}
.col2 u{display:block;width:100%;max-width:44px;background:var(--green);border-radius:6px 6px 0 0}
.col2 small{color:var(--muted);font-size:11.5px;white-space:nowrap}.col2 b{font-size:12px;white-space:nowrap}
.sumrow+.sumrow{margin-top:-30px}
.who3{display:flex;flex-direction:column;line-height:1.2;white-space:nowrap}.who3 small{color:var(--muted);font-size:11.5px;letter-spacing:.04em}.me .btn{white-space:nowrap}
.team{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:18px 0 4px}
.login .team label{margin:0;cursor:pointer;text-transform:none;letter-spacing:0;font-size:inherit;font-weight:400;color:var(--text)}
.team input{position:absolute;opacity:0;width:1px;height:1px}
.team span{display:block;padding:12px 14px;border:1px solid var(--border);border-radius:14px;height:100%}
.team b{display:block;font-family:var(--head);font-weight:700;letter-spacing:.04em;text-transform:uppercase;font-size:13px;color:var(--text)}
.login .team small{display:block;color:var(--muted);font-size:12.5px;margin-top:2px;text-transform:none;letter-spacing:0;font-weight:400}
.team input:checked+span{border-color:var(--green);background:rgba(95,211,74,.12)}
.team input:focus-visible+span{outline:2px solid var(--green);outline-offset:2px}
.crumbs{display:flex;gap:10px;align-items:center;color:var(--muted);font-size:14px;margin:0 0 10px}.crumbs b{color:var(--text);font-weight:500}.crumbs a{color:var(--muted)}
.ahead{display:flex;align-items:flex-end;gap:16px;flex-wrap:wrap;margin-bottom:16px}
.atitle{font-family:var(--head);font-weight:800;font-size:clamp(30px,3.6vw,44px);line-height:1}
.asub{margin:6px 0 0;color:var(--text)}
.aupd{margin-left:auto;display:flex;gap:12px;align-items:center;color:var(--text);font-size:14px}
.afilter{display:flex;gap:10px;flex-wrap:wrap;align-items:center;padding:14px 16px;margin-bottom:12px}
.afilter input,.afilter select{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:999px;padding:9px 14px;font:inherit;font-size:14px}
.afilter select{min-width:128px}.afilter input[type=date]{color-scheme:dark;border-radius:12px;width:138px;padding:9px 10px}
.asearch{flex:1 1 190px}.asearch input{width:100%}
.afilter input:focus,.afilter select:focus{outline:none;border-color:var(--green)}
.acount{display:flex;align-items:center;gap:12px;margin:12px 4px}
.afail{font-weight:600;color:var(--muted)}.afail.hot{color:var(--lime)}
.atable{padding:0;overflow:hidden}.scrollx{overflow-x:auto}
.atable table{width:100%;border-collapse:collapse;min-width:980px;font-size:14px}
.atable th{text-align:left;padding:12px 14px;color:var(--muted);font-family:var(--head);font-weight:700;letter-spacing:.1em;text-transform:uppercase;font-size:12px;border-bottom:1px solid var(--divider)}
.atable td{padding:11px 14px;border-bottom:1px solid var(--divider);vertical-align:top}
.atable tr:last-child td{border-bottom:0}.atable tbody tr:hover{background:rgba(241,241,238,.03)}
.atable td.nw{white-space:nowrap}.atable td.det{color:var(--muted);overflow-wrap:anywhere;max-width:420px}
.atable tr.bad td:first-child{box-shadow:inset 3px 0 0 var(--lime)}
.cat{display:inline-block;white-space:nowrap;padding:2px 11px;border:1px solid var(--green);border-radius:999px;font-size:12.5px}
.res{display:inline-block;padding:2px 11px;border-radius:999px;font-size:12.5px;font-weight:600;letter-spacing:.04em}
.res.ok{color:var(--green);border:1px solid var(--green)}.res.fail{color:var(--lime);border:1px dashed var(--lime)}
@media(max-width:1000px){.grid2{grid-template-columns:minmax(0,1fr)}.sumrow{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.sumrow .main{grid-column:1/-1}.nav .links{display:none}.mr{grid-template-columns:1fr 1fr}.mr.h{display:none}.amt2{text-align:left;min-width:0}.acts2,.state{margin-left:0}}
.eyebrow2{position:relative;display:flex;flex-direction:column;gap:3px;padding-left:48px;font-family:var(--head);font-weight:700;text-transform:uppercase;letter-spacing:.18em;font-size:13px;color:var(--muted)}
.eyebrow2::before{content:'';position:absolute;left:0;top:9px;width:34px;height:2px;background:var(--green)}
.eyebrow2 .e2{color:var(--green)}
.greet{margin:18px 0 16px;font-family:var(--head);font-weight:600;font-size:26px;color:var(--green);letter-spacing:.03em}
.sumrow{display:grid;grid-template-columns:minmax(0,1.5fr) repeat(3,minmax(0,1fr));gap:14px;margin-bottom:44px}
.sumcard{padding:20px 24px}
.sumcard small{display:block;font-family:var(--head);font-weight:700;letter-spacing:.16em;text-transform:uppercase;font-size:12px;color:var(--muted)}
.sumcard b{display:block;font-family:var(--head);font-weight:800;font-size:30px;line-height:1.15;margin:6px 0 2px;white-space:nowrap}
.sumcard.main b{font-size:40px;color:var(--lime)}
.sumcard span{color:var(--muted)}
.sumcard.main{border-color:var(--green)}
.cta{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}
.cta .btn{padding:9px 18px;font-size:13px}
.shead{display:flex;align-items:end;gap:16px;flex-wrap:wrap;margin:0 0 18px}
.shead h3{margin:0;font-family:var(--head);font-weight:800;font-size:clamp(28px,3.4vw,42px);line-height:1}
.shead p{margin:0 0 4px;color:var(--muted)}
.empty{padding:40px;text-align:center;color:var(--muted)}
.lg{position:relative;z-index:1;min-height:100vh;display:grid;place-items:center;padding:24px}
.acts2{display:flex;gap:10px;margin-left:auto}
.dpad{padding:4px 24px 24px 28px}
.ageing{margin-bottom:44px}
.ag{display:grid;grid-template-columns:150px 1fr 220px;gap:18px;align-items:center;padding:11px 20px;border-bottom:1px solid var(--divider)}
.ag:last-child{border-bottom:0}
.ag .lbl{font-family:var(--head);font-weight:700;letter-spacing:.06em;text-transform:uppercase;font-size:14px}
.ag .bar{height:10px;border-radius:999px;background:rgba(241,241,238,.10);overflow:hidden}
.ag .bar u{display:block;height:100%;border-radius:999px;background:var(--green)}
.ag.late2 .bar u{background:var(--lime)}
.ag .num{text-align:right;color:var(--muted)}.ag .num b{color:var(--text);font-family:var(--head);font-weight:800;font-size:18px;margin-left:8px}
.mr.ov{grid-template-columns:1.3fr 1fr .8fr 1fr}
.mail{margin:14px 0 0;padding:14px 18px;border:1px solid var(--divider);border-radius:14px;background:rgba(32,32,32,.8)}
.mail .subj{font-family:var(--head);font-weight:700;color:var(--lime);margin-bottom:8px}
.mail pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font-family:ui-monospace,Consolas,"Courier New",monospace;font-size:13px;color:var(--text)}
.mail small{display:block;margin-top:10px;color:var(--muted);font-size:12.5px}
.badge.late{background:transparent;color:var(--text);border:1px solid var(--green)}
.badge.late.hot{color:var(--lime);border:1px dashed var(--lime)}
.note2{margin:0 0 18px;padding:11px 16px;border:1px dashed var(--lime);border-radius:14px;color:var(--lime);font-size:14px}
.problem{color:var(--lime);font-size:13px;max-width:260px}
@media(max-width:1000px){.sumrow{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.sumrow .main{grid-column:1/-1}.mr.ov{grid-template-columns:1fr 1fr}.ag,.rows .ag{grid-template-columns:100px 1fr}.ag .num{grid-column:1/-1;text-align:left}}
@media(max-width:640px){.me b,.logo b{display:none}.wrap{padding-top:96px}.sumcard{padding:16px}.sumcard b,.sumcard.main b{font-size:26px}.cta .btn{white-space:normal}.tabs2{display:flex;flex-wrap:wrap;border-radius:22px}.p2-main{padding:16px}.amt2{font-size:26px;min-width:0}.mr{padding:12px}}
"""

JS = r"""
(function(){
'use strict';
var $=function(s,r){return (r||document).querySelector(s)},$$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s))};
var reduce=matchMedia('(prefers-reduced-motion: reduce)').matches,fine=!matchMedia('(pointer: coarse)').matches;
var csrf=($('meta[name=csrf]')||{}).content||'';
function inr(x,dec){var s=Number(x).toFixed(dec==null?2:dec).split('.'),w=s[0],h='';
  if(w.length>3){var t=w.slice(-3);w=w.slice(0,-3);var g=[];while(w.length>2){g.unshift(w.slice(-2));w=w.slice(0,-2)}if(w)g.unshift(w);h=g.join(',')+','+t}else h=w;
  return dec===0?h:h+'.'+s[1]}
/* greeting follows the viewer's own clock: morning, afternoon, evening, night */
function greetingFor(h){return h<5?'Good night':h<12?'Good morning':h<17?'Good afternoon':h<21?'Good evening':'Good night'}
function greet(){$$('[data-greet]').forEach(function(e){e.textContent=greetingFor(new Date().getHours())})}
greet();setInterval(greet,60000);
/* messages and dialogs */
function toast(msg){var t=document.createElement('div');t.className='toast';t.textContent=msg;document.body.appendChild(t);setTimeout(function(){t.remove()},6000)}
function ask(title,lines,okText){return new Promise(function(res){var o=$('#modal');$('#m-title').textContent=title;var b=$('#m-body');b.textContent='';
  lines.forEach(function(l){var p=document.createElement('p');p.textContent=l.t;if(l.note)p.className='note';b.appendChild(p)});
  $('#m-ok').textContent=okText;o.classList.add('on');
  function done(v){o.classList.remove('on');$('#m-ok').onclick=null;$('#m-cancel').onclick=null;res(v)}
  $('#m-ok').onclick=function(){done(true)};$('#m-cancel').onclick=function(){done(false)}})}
function api(url,body){return fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},credentials:'same-origin',body:JSON.stringify(body||{})}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||('Error '+r.status));return j})})}
function decide(action,ids,total){var runId=parseInt(document.body.dataset.run||'0',10);
  var reason='';if(action==='reject'||action==='close'){reason=(window.prompt('Reason for rejection (it will be mailed to the customer with the invoice):')||'').trim();if(!reason)return;}
  var n=ids?ids.length:parseInt(document.body.dataset.pending||'0',10);
  var verb=action==='reject'?'Reject':action==='close'?'Close the run and reject all remaining':'Approve';
  var lines=[{t:verb+(action==='close'?'':' '+n+' payment(s)')+(total?' totalling INR '+inr(total):'')+'?'}];
  if(action!=='reject'&&action!=='close')lines.push({t:'Each payment is recorded in Odoo against its invoice.',note:true});
  if(action==='reject'||action==='close')lines.push({t:'The UTR is released, so a corrected statement can be processed again.',note:true});
  ask(verb+'?',lines,verb).then(function(ok){if(!ok)return;
    $$('.btn').forEach(function(b){b.disabled=true});
    api('/api/decide',{run_id:runId,action:action,ids:ids||[],reason:reason}).then(function(j){
      toast(j.message);setTimeout(function(){location.reload()},1200)}).catch(function(e){toast(e.message);$$('.btn').forEach(function(b){b.disabled=false})})})}
/* payment rows */
function selected(){return $$('.sel input:checked').map(function(c){return parseInt(c.value,10)})}
function selRows(){return $$('.sel input:checked').map(function(c){return c.closest('.p2')})}
function selTotal(){return selRows().reduce(function(s,r){return s+parseFloat(r.dataset.amount||0)},0)}
function refresh(){var n=selected().length;$$('[data-bulk]').forEach(function(b){b.disabled=n===0});var l=$('#sel-count');if(l)l.textContent=n}
$$('.sel input').forEach(function(c){c.addEventListener('change',refresh)});
var all=$('#sel-all');if(all)all.addEventListener('change',function(){$$('.sel input').forEach(function(c){c.checked=all.checked});refresh()});
$$('[data-toggle]').forEach(function(b){b.addEventListener('click',function(){var p=b.closest('.p2'),o=p.classList.toggle('open');b.setAttribute('aria-expanded',o?'true':'false')})});
$$('[data-act]').forEach(function(b){b.addEventListener('click',function(){var a=b.dataset.act,t=b.closest('.p2');
  if(a==='approve-one'||a==='reject-one')decide(a==='approve-one'?'approve':'reject',[parseInt(t.dataset.id,10)],parseFloat(t.dataset.amount));
  else if(a==='approve-sel')decide('approve',selected(),selTotal());
  else if(a==='reject-sel')decide('reject',selected(),selTotal());
  else if(a==='approve-all')decide('approve_all',null,parseFloat(document.body.dataset.pendingAmount||0));
  else if(a==='close')decide('close',null,0);
  else if(a==='send-mail'){ask('Send follow-up mail?',[{t:'To '+t.dataset.name+' ('+t.dataset.to+')'},{t:'Subject: '+t.dataset.subject,note:true}],'Send mail').then(function(ok){if(!ok)return;b.disabled=true;
    api('/api/followup/send',{customer_key:t.dataset.key}).then(function(j){toast(j.message);setTimeout(function(){location.reload()},900)}).catch(function(e){toast(e.message);b.disabled=false})})}
  else if(a==='send-unmatched'){ask('Send mail to customer?',[{t:'To '+(b.dataset.to||'(no email on record)')},{t:'Subject: '+b.dataset.subject,note:true}],'Send mail').then(function(ok){if(!ok)return;b.disabled=true;
    api('/api/unmatched/send',{id:parseInt(t.dataset.id,10)}).then(function(j){toast(j.message)}).catch(function(e){toast(e.message);b.disabled=false})})}
  else if(a==='reopen'){var num='';if(b.dataset.cls==='UNMATCHED'){num=(window.prompt('Correct invoice number given by the customer:',b.dataset.inv||'')||'').trim();if(!num)return;}
    var note=(window.prompt('Clarification received from the customer:')||'').trim();if(!note)return;b.disabled=true;
    api('/api/reopen',{id:parseInt(t.dataset.id,10),invoice:num,note:note}).then(function(j){toast(j.message);setTimeout(function(){location.href='/review?run='+j.run+'&tab=pending'},900)}).catch(function(e){toast(e.message);b.disabled=false})}
  else if(a==='post-now'){ask('Post approved payments?',[{t:'Record the '+(b.dataset.n||'')+' approved payment(s) in Odoo?'}],'Post now').then(function(ok){if(!ok)return;b.disabled=true;
    api('/api/post-approved',{run_id:parseInt(document.body.dataset.run||'0',10)}).then(function(j){toast(j.message);setTimeout(function(){location.reload()},900)}).catch(function(e){toast(e.message);b.disabled=false})})}
})});
$$('[data-preview]').forEach(function(b){b.addEventListener('click',function(){var m=b.closest('.p2').querySelector('.umail');m.hidden=!m.hidden})});
refresh();
var rs=$('#run-select');if(rs)rs.addEventListener('change',function(){location.href='/review?run='+rs.value});
/* invoice PDF viewer, in the page */
var pm=$('#pdfm');
function closePdf(){if(!pm)return;pm.classList.remove('on');$('#pdf-frame').removeAttribute('src')}
$$('[data-pdf]').forEach(function(b){b.addEventListener('click',function(e){e.stopPropagation();var u=b.dataset.pdf;$('#pdf-title').textContent='Invoice '+(b.dataset.inv||'');$('#pdf-open').href=u;$('#pdf-frame').src=u+'#toolbar=1&view=FitH';pm.classList.add('on')})});
var pc=$('#pdf-close');if(pc)pc.addEventListener('click',closePdf);
if(pm)pm.addEventListener('click',function(e){if(e.target===pm)closePdf()});
addEventListener('keydown',function(e){if(e.key==='Escape'){closePdf();var m=$('#modal');if(m&&m.classList.contains('on'))$('#m-cancel').click()}});
})();
"""

BASE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{% block title %}PRAMAAN{% endblock %}</title>
<meta name="csrf" content="{{ csrf }}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600&family=Barlow+Semi+Condensed:wght@600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/static/pramaan.css">
</head>
<body data-run="{{ run.id if run else '' }}" data-pending="{{ c.pending if c else 0 }}" data-pending-amount="{{ pending_amount or 0 }}">
<header class="nav" id="nav">
 <a class="logo" href="/review"><span class="hex"><svg viewBox="0 0 24 24">{{ icon('shield') }}</svg></span><span class="who3"><b>PRAMAAN</b><small>{{ team }}</small></span></a>
 <nav class="links">{% if role=='admin' %}<a class="{{ 'on' if active!='activity' }}" href="/audit">Audit log</a><a class="{{ 'on' if active=='activity' }}" href="/activity">Activity</a>{% else %}<a class="{{ 'on' if (active|default('review'))=='review' }}" href="/review">Payment review</a><a class="{{ 'on' if active=='overdue' }}" href="/overdue">Overdue invoices</a><a class="{{ 'on' if active=='dashboard' }}" href="/dashboard">Dashboard</a>{% endif %}</nav>
 <div class="me"><span class="av">{{ initials }}</span><span class="who3"><b>{{ user }}</b></span>
  <form method="post" action="/logout"><input type="hidden" name="csrf_token" value="{{ csrf }}"><button class="btn ghost small">Sign out</button></form></div>
</header>
<main class="wrap">{% block content %}{% endblock %}</main>
<div class="overlay" id="modal"><div class="modal card"><h3 id="m-title"></h3><div id="m-body"></div>
 <div class="btns"><button class="btn reject" id="m-cancel" type="button">Cancel</button><button class="btn" id="m-ok" type="button">OK</button></div></div></div>
<div class="overlay" id="pdfm"><div class="modal pdf card"><div class="bar2"><h3 id="pdf-title">Invoice</h3><a class="btn ghost small" id="pdf-open" href="#" target="_blank" rel="noopener">Open in new tab</a><button class="btn small" id="pdf-close" type="button">Close</button></div><iframe id="pdf-frame" title="Invoice PDF"></iframe></div></div>
<script src="/static/pramaan.js"></script>
</body></html>"""

LOGIN = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PRAMAAN - Sign in</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600&family=Barlow+Semi+Condensed:wght@600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/static/pramaan.css"></head>
<body><div class="lg"><form class="login card" method="post" action="/login">
 <div class="lb"><span class="hex"><svg viewBox="0 0 24 24">{{ icon('shield') }}</svg></span><b>PRAMAAN</b></div>
 <div class="t">Customer Payment Tracking &amp; Bank Reconciliation</div><div class="s">Catnip Infotech &middot; Finance</div>
 <div class="team" role="radiogroup" aria-label="Sign in as">
  <label><input type="radio" name="team" value="finance" {{ 'checked' if (team|default('finance'))=='finance' }}><span><b>Finance Review</b></span></label>
  <label><input type="radio" name="team" value="admin" {{ 'checked' if (team|default('finance'))=='admin' }}><span><b>Support Team</b></span></label>
 </div>
 <label for="u">Username</label><input id="u" name="username" type="text" autocomplete="username" required autofocus>
 <label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password" required>
 {% if error %}<div class="err">{{ error }}</div>{% endif %}
 <button class="btn" type="submit">Sign in</button>
</form></div><script src="/static/pramaan.js"></script></body></html>"""

REVIEW = r"""{% extends "base.html" %}
{% block title %}PRAMAAN - Payment review{% endblock %}
{% block content %}
{% if not run %}
 <section><div class="eyebrow2"><span>Customer Payment Tracking &amp; Bank Reconciliation</span><span class="e2">Catnip Infotech &middot; Finance</span></div>
  <div class="greet"><span data-greet>{{ greeting }}</span>, {{ display_name }}</div>
  <div class="card empty">No bank statement has been processed yet. Statements arrive automatically from the bank-statement folder.</div></section>
{% else %}
 <section>
  <div class="eyebrow2"><span>Customer Payment Tracking &amp; Bank Reconciliation</span><span class="e2">Catnip Infotech &middot; Finance</span></div>
  <div class="greet"><span data-greet>{{ greeting }}</span>, {{ display_name }}</div>
  {% if not can_act %}<div class="note2">View only: the Finance Review team approves payments, posts them to Odoo and sends follow-up emails.</div>{% endif %}
  <div class="toolbar">
   {% if c.pending and run.status=='WAITING_APPROVAL' and can_act %}<button class="btn" data-act="approve-all">Approve all {{ c.pending }}</button>{% endif %}
   {% if unposted and can_act %}<button class="btn ghost" data-act="post-now" data-n="{{ unposted }}">Post {{ unposted }} approved to Odoo</button>{% endif %}
  </div>
 </section>

 <div class="shead"><h3>Payments</h3>
  <label class="runpick">Statement <select id="run-select">{% for r in runs %}<option value="{{ r.id }}" {{ 'selected' if r.id==run.id }}>{{ r.started_at.strftime('%d %b %Y, %H:%M') }} | {{ r.file_name }} | {{ {'WAITING_APPROVAL':'Waiting for review','DONE':'Completed','FAILED':'Failed','RUNNING':'Processing'}.get(r.status, r.status) }}</option>{% endfor %}</select></label></div>
 <div class="tabbar">
  <nav class="tabs2">{% for key,label,n in tabs %}<a class="{{ 'on' if tab==key }}" href="/review?run={{ run.id }}&tab={{ key }}">{{ label }}<b>{{ n }}</b></a>{% endfor %}</nav>
 </div>
 {% if tab=='pending' and c.pending and run.status=='WAITING_APPROVAL' and can_act %}
 <div class="bulk">
  <label><input type="checkbox" id="sel-all"> Select all on this page</label><span style="color:var(--muted)"><b id="sel-count">0</b> selected</span>
  <button class="btn small" data-bulk data-act="approve-sel" disabled>Approve selected</button>
  <button class="btn reject small" data-bulk data-act="reject-sel" disabled>Reject selected</button>
  <span class="grow"></span><button class="btn reject small" data-act="close">Close run</button>
 </div>
 {% endif %}
 {% if not rows %}<div class="card empty">Nothing in this view.</div>{% endif %}
 {% if rows %}<div class="hrow cr"><span></span><span>Invoice No.</span><span>Vendor Name</span><span>Payment Date</span><span>UTR</span><span>Amount (&#8377;)</span><span>Payment Status</span><span>Details</span><span>{{ 'Suggested Action' if tab=='unmatched' else 'Action' }}</span></div>{% endif %}
 {% for t in rows %}
 <article class="p2 card cl-{{ t.cls|lower }}" data-id="{{ t.id }}" data-amount="{{ t.credit }}">
  <span class="stripe"></span>
  <div class="p2-main cr">
   <span class="sel">{% if t.decision=='PENDING' and run.status=='WAITING_APPROVAL' and can_act %}<input type="checkbox" value="{{ t.id }}" aria-label="select payment">{% endif %}</span>
   <span>{% if t.pdf_url %}<button type="button" class="invlink" data-pdf="{{ t.pdf_url }}" data-inv="{{ t.invoice }}" title="Open the invoice PDF">{{ t.invoice }}</button>{% else %}<span class="invlink none">Not identified</span>{% endif %}</span>
   <div class="who2"><div class="cust">{{ t.name }}</div></div>
   <span>{{ t.txn_date.strftime('%d %b %Y') if t.txn_date else '-' }}</span>
   <span class="utr">{{ t.utr or '-' }}</span>
   <span class="amt2">{{ t.credit|inr }}</span>
   <span class="badge {{ t.cls|lower }}">{{ labels[t.cls] }}</span>
   <button type="button" class="dd" data-toggle aria-expanded="false">View<svg viewBox="0 0 24 24">{{ icon('chev') }}</svg></button>
   {% if t.cls=='UNMATCHED' %}<div class="acts2">{% if can_act %}<button class="btn small" data-act="send-unmatched" data-to="{{ t.mail.email }}" data-subject="{{ t.mail.subject }}">Send mail</button>{% endif %}<button type="button" class="btn reject small" data-preview>Preview</button>{% if can_act %}<button type="button" class="btn reject small" data-act="reopen" data-cls="{{ t.cls }}" data-inv="{{ t.invoice or '' }}">Move to approval</button>{% endif %}</div>
   {% elif t.decision=='PENDING' and run.status=='WAITING_APPROVAL' and can_act %}<div class="acts2"><button class="btn small" data-act="approve-one">Approve</button><button class="btn reject small" data-act="reject-one">Reject</button></div>
   {% elif t.decision=='PENDING' and run.status=='WAITING_APPROVAL' %}<div class="state">Waiting for Finance</div>
   {% elif t.decision=='APPROVED' %}<div class="state {{ 'err' if t.status_err }}"><b>Approved</b> by {{ t.decided_by }}<br>{{ t.status_text }}{% if can_act and not t.posted %}<br><button type="button" class="btn reject small" data-act="reopen" data-cls="{{ t.cls }}" data-inv="{{ t.invoice or '' }}">Move to approval</button>{% endif %}</div>
   {% elif t.decision=='REJECTED' %}<div class="state"><b>Rejected</b> by {{ t.decided_by }}{% if can_act %}<br><button type="button" class="btn reject small" data-act="reopen" data-cls="{{ t.cls }}" data-inv="{{ t.invoice or '' }}">Move to approval</button>{% endif %}</div>
   {% elif t.decision=='PENDING' %}<div class="state">Run is closed</div>{% endif %}
  </div>
  {% if t.cls=='UNMATCHED' %}<div class="mail umail" hidden><div class="subj">{{ t.mail.subject }}</div><small>To: {{ t.mail.email or 'No email address on record' }}</small><pre>{{ t.mail.body }}</pre><small>Attachments: {% if t.mail.invoices %}invoice PDF of {{ t.mail.invoices|join(", ") }}{% else %}none (no open invoice found for this payer){% endif %}</small></div>{% endif %}
  <div class="drawer"><div class="drawer-in"><div class="dpad">
   {% if t.reason_title %}<div class="ttl">{{ t.reason_title }}</div>{% endif %}
   <div class="mt">
    <div class="mr h"><span>Compared</span><span>Bank statement</span><span>Invoice (Odoo)</span><span>Result</span></div>
    {% for f in t.core %}<div class="mr {{ f.state }}"><span class="f">{{ f.label }}</span><span class="v">{% for l in f.bank %}<span>{{ l }}</span>{% endfor %}</span><span class="v">{% for l in f.invoice %}<span>{{ l }}</span>{% endfor %}</span>
     <span class="r"><span class="ic"><svg viewBox="0 0 24 24">{{ icon('check') if f.state=='ok' else (icon('x') if f.state=='bad' else icon('minus')) }}</svg></span>{{ f.note }}</span></div>{% endfor %}
   </div>
   <div class="pills">{% for p in t.pills %}<span class="pill2 {{ p.state }}"><span class="ic"><svg viewBox="0 0 24 24">{{ icon('check') if p.state=='ok' else (icon('x') if p.state=='bad' else icon('minus')) }}</svg></span>{{ p.text }}</span>{% endfor %}</div>
   <div class="desc"><b>Bank description</b>{{ t.description }}</div>
   {% if t.explanation %}<div class="why"><div class="lbl">Why it did not match</div><p>{{ t.explanation }}</p><div class="lbl">What to do</div><p>{{ t.advice }}</p></div>{% endif %}
  </div></div></div>
 </article>
 {% endfor %}
 {% if pages>1 %}<div class="pager">{% for p in range(1,pages+1) %}<a class="{{ 'on' if p==pg }}" href="/review?run={{ run.id }}&tab={{ tab }}&page={{ p }}">{{ p }}</a>{% endfor %}</div>{% endif %}
{% endif %}
{% endblock %}"""

OVERDUE = r"""{% extends "base.html" %}
{% block title %}PRAMAAN - Overdue invoices{% endblock %}
{% block content %}
<section>
 <div class="eyebrow2"><span>Customer Payment Tracking &amp; Bank Reconciliation</span><span class="e2">Catnip Infotech &middot; Finance</span></div>
 <div class="greet"><span data-greet>{{ greeting }}</span>, {{ display_name }}</div>
 {% if not can_act %}<div class="note2">View only: the Finance Review team approves payments, posts them to Odoo and sends follow-up emails.</div>{% endif %}
 {% if error %}<div class="card empty">{{ error }}</div>
 {% elif not rep.groups %}<div class="card empty">Nothing is overdue. Every open invoice is still within its due date.</div>
 {% else %}
 <div class="shead"><h3>Overdue invoices</h3><p>Aging = days from due date to {{ rep.today.strftime('%d %b %Y') }}</p><a class="btn ghost small" href="/overdue/report.xlsx">Download Excel report</a></div>
 <div class="aglegend">{% for b in rep.buckets if b.key!='current' %}<span class="key {{ b.key }}"><i></i>{{ b.label }} ({{ b.count }})</span>{% endfor %}</div>
 <nav class="tabs2 ovf">{% for key, label, st in [('partly','Partly Paid','Partly Paid'), ('unmatched','Unmatched','Unmatched'), ('all','All overdue',None)] %}<a class="{{ 'on' if show==key }}" href="/overdue?show={{ key }}">{{ label }}<b>{{ rep.rows|selectattr('status','equalto',st)|list|length if st else rep.rows|length }}</b></a>{% endfor %}</nav>
 <div class="note2">Unmatched = no bank payment found for the invoice. {% if rep.settled %}{{ rep.settled }} fully paid invoice(s) are not listed; approve them in <a href="/review">Payment review</a> to record them in Odoo.{% endif %}</div>
 <div class="card tblwrap"><table class="tbl">
  <thead><tr><th>Invoice No.</th><th>Vendor Name</th><th>Due Date</th><th class="r">Invoice Amount (&#8377;)</th><th class="r">Invoice Due Amount (&#8377;)</th><th>Aging</th><th>Payment Status</th></tr></thead>
  <tbody>{% for i in rep.rows if show=='all' or (show=='partly' and i.status=='Partly Paid') or (show=='unmatched' and i.status=='Unmatched') %}<tr><td>{{ i.number }}</td><td>{{ i.customer }}</td><td>{{ i.due.strftime('%d %b %Y') }}</td><td class="r">{{ i.total|inr }}</td><td class="r">{{ i.balance|inr }}</td><td><span class="age {{ i.bucket_key }}">{{ i.days }} days</span></td><td>{{ i.status }}</td></tr>{% endfor %}</tbody>
 </table></div>
 <div class="shead"><h3>Follow-ups</h3><p>One email per vendor, oldest first</p></div>
 {% if rules.dry %}<div class="note2">Mail mode is dry: the Send button only checks the email and records it, nothing leaves this computer. Set PRAMAAN_MAIL_MODE=live in .env to really send.</div>
 {% elif rules.redirect %}<div class="note2">Test mode: every email goes to {{ rules.redirect }}, not to the customer. Remove PRAMAAN_MAIL_REDIRECT from .env when you are ready to mail customers.</div>{% endif %}
 <div class="hrow cf"><span>Vendor Name</span><span>Email</span><span>Payment Status</span><span>Due Amount (&#8377;)</span><span>Aging</span><span>Last Follow-up</span><span>Email Preview</span><span>Action</span></div>
 {% for g in rep.groups %}
 {% set f = last.get(g.key) %}
 <article class="p2 card" data-key="{{ g.key }}" data-name="{{ g.name }}" data-to="{{ g.email }}" data-subject="{{ g.draft.subject }}">
  <span class="stripe"></span>
  <div class="p2-main cf">
   <div class="who2"><div class="cust">{{ g.name }}</div></div>
   <span class="utr">{{ g.email or 'No email address' }}</span>
   <span class="pst">{% for i in g.invoices %}<span>{{ i.number[-5:] }}: {{ i.status }}</span>{% endfor %}</span>
   <span class="amt2">{{ g.amount|inr }}</span>
   <span class="age {{ g.invoices[0].bucket_key }}">{{ g.oldest }} days</span>
   <span class="state {{ 'err' if f and f.status == 'FAILED' }}">{% if f %}<b>{{ {'SENT':'Sent','DRY':'Checked, not sent','FAILED':'Failed'}[f.status] }}</b> {{ f.created_at.strftime('%d %b, %H:%M') }}{% else %}Not sent{% endif %}</span>
   <button type="button" class="dd" data-toggle aria-expanded="false">Preview<svg viewBox="0 0 24 24">{{ icon('chev') }}</svg></button>
   {% if g.email_problem and rules.strict %}<div class="state problem">{{ g.email_problem }}</div>
   {% elif can_act %}<div class="acts2"><button class="btn small" data-act="send-mail">{{ 'Send again' if f and f.status != 'FAILED' else 'Send mail' }}</button></div>{% else %}<span></span>{% endif %}
  </div>
  <div class="drawer"><div class="drawer-in"><div class="dpad">
   <div class="mt">
    <div class="mr h ov"><span>Invoice</span><span>Due date</span><span>Aging</span><span>Balance (INR)</span></div>
    {% for i in g.invoices %}<div class="mr ov"><span class="f">{{ i.number }}</span><span>{{ i.due.strftime('%d %b %Y') if i.due else '-' }}</span><span>{{ i.days }} days</span><span>{{ i.balance|inr }}</span></div>{% endfor %}
   </div>
   <div class="mail"><div class="subj">{{ g.draft.subject }}</div><pre>{{ g.draft.body }}</pre><small>Plain-text version. The email is sent with a formatted table as well.<br>Attachments: invoice PDF of {% for i in g.invoices %}{{ i.number }}{{ ", " if not loop.last }}{% endfor %}</small></div>
  </div></div></div>
 </article>
 {% endfor %}
 {% endif %}
</section>
{% endblock %}"""

DASHBOARD = r"""{% extends "base.html" %}
{% block title %}PRAMAAN - Dashboard{% endblock %}
{% block content %}
{% set v = d.inv %}
<section>
 <div class="eyebrow2"><span>Customer Payment Tracking &amp; Bank Reconciliation</span><span class="e2">Catnip Infotech &middot; Finance</span></div>
 <div class="greet"><span data-greet>{{ greeting }}</span>, {{ display_name }}</div>
 {% if d.invoice_error %}<div class="note2">{{ d.invoice_error }} The invoice numbers are left blank; everything else comes from PRAMAAN's own records.</div>{% endif %}
 {% macro donut(title, items, unit) %}{% set total = items|sum(attribute='value') %}
 <div class="pc"><h4>{{ title }}</h4><div class="dn"><div class="ring" style="background:conic-gradient({% set ns = namespace(at=0) %}{% for g in items %}{% set to = ns.at + (100 * g.value / total if total else 0) %}{{ g.color }} {{ ns.at }}% {{ to }}%,{% set ns.at = to %}{% endfor %}#333 {{ ns.at }}% 100%)"><div><b>{{ total }}</b><small>{{ unit }}</small></div></div>
  <ul>{% for g in items %}<li><i style="background:{{ g.color }}"></i>{{ g.label }}<b>{{ g.value }}</b></li>{% endfor %}</ul></div></div>{% endmacro %}
 {% macro cols(title, items, ylab) %}{% set top = items|map(attribute='value')|max if items else 0 %}
 <div class="pc"><h4>{{ title }}</h4><small>{{ ylab }}</small><div class="cl">{% for g in items %}<div class="col"><b>{{ g.value }}</b><u style="height:{{ (130 * g.value / top)|round|int if top else 0 }}px;background:{{ g.color }};box-shadow:0 0 14px {{ g.color }}66"></u><small>{{ g.label }}</small></div>{% endfor %}</div></div>{% endmacro %}
 {% set k = d.board %}
 <div class="kpis">
  {% for label, value, tip in [('Invoices in Odoo', k.invoices, 'All customer invoices'), ('Invoices with a payment', k.with_payment, k.lines ~ ' bank payments in total.\nOne invoice can get several payments;\nunmatched payments belong to none.'), ('Overdue invoices', k.late, k.late_tip), ('Waiting for approval', d.approvals.pending, 'Approve them in Payment review')] %}
  <div class="pc kpi"><small>{{ label }}</small><b>{{ value }}</b></div>{% endfor %}
 </div>
 <div class="pg">{{ donut('Invoice status', k.status, 'invoices') }}
  <div class="pc"><h4>Review and follow-ups</h4><div class="kv">
   <span>Approved</span><b>{{ d.approvals.approved }}</b><span>Rejected</span><b>{{ d.approvals.rejected }}</b><span>Posted to Odoo</span><b>{{ d.approvals.posted }}</b>
   <span>Email sent to customer</span><b>{{ d.followups.sent }}</b><span>Email received from customer</span><b>{{ d.followups.received }}</b><span>Failed emails</span><b>{{ d.followups.failed }}</b></div></div>
 </div>
 <div class="pg">{{ cols('Overdue aging', k.aging, 'Number of invoices') }}{{ cols('Payments received per month', k.monthly, 'Number of payments') }}</div>
{% endblock %}"""

AUDIT = r"""{% extends "base.html" %}
{% block title %}PRAMAAN - Audit log{% endblock %}
{% block content %}
<section>
 <div class="ahead"><div><div class="atitle">Audit log</div><p class="asub">Who did what, when: logins, approvals, postings to Odoo, follow-up emails and user changes</p></div></div>
 <form class="afilter card" method="get" action="/audit">
  <label class="asearch"><input name="q" value="{{ f.q }}" placeholder="Search user, action, detail, IP" maxlength="100" autocomplete="off"></label>
  <select name="user" aria-label="User"><option value="">All users</option>{% for u in users %}<option {{ 'selected' if f.user==u }}>{{ u }}</option>{% endfor %}</select>
  <select name="team" aria-label="Team"><option value="">All teams</option>{% for k, t in teams.items() %}<option value="{{ k }}" {{ 'selected' if f.team==k }}>{{ t }}</option>{% endfor %}</select>
  <select name="category" aria-label="Category"><option value="">All categories</option>{% for c in categories %}<option value="{{ c }}" {{ 'selected' if f.category==c }}>{{ c }}</option>{% endfor %}</select>
  <select name="result" aria-label="Result"><option value="">All results</option><option value="failed" {{ 'selected' if f.result=='failed' }}>Failed only</option><option value="ok" {{ 'selected' if f.result=='ok' }}>OK only</option></select>
  <input type="date" name="date_from" value="{{ f.date_from }}" aria-label="From date"><input type="date" name="date_to" value="{{ f.date_to }}" aria-label="To date">
  <button class="btn small" type="submit">Apply</button><a class="btn ghost small" href="/audit">Clear</a>
 </form>
 <div class="acount"><span><b>{{ ev.total }}</b> event{{ 's' if ev.total != 1 }} &middot; <a class="afail {{ 'hot' if ev.failed }}" href="/audit?{{ failed_qs }}">{{ ev.failed }} failed</a></span><span class="grow"></span><a class="btn ghost small" href="/audit.csv{{ '?' ~ qs if qs }}">Download CSV</a></div>
 <div class="card atable"><div class="scrollx"><table>
  <thead><tr><th>When</th><th>User</th><th>Team</th><th>Category</th><th>Action</th><th>Detail</th><th>Result</th></tr></thead>
  <tbody>
  {% for e in ev.rows %}<tr class="{{ 'bad' if not e.ok }}"><td class="nw">{{ e.ts.strftime('%d %b %Y, %I:%M ') }}{{ e.ts.strftime('%p')|lower }}</td><td>{{ e.username or '-' }}</td><td>{{ teams.get(e.role, e.role) or '-' }}</td>
   <td><span class="cat">{{ e.category }}</span></td><td class="nw">{{ e.action }}</td><td class="det">{{ e.detail }}</td>
   <td><span class="res {{ 'ok' if e.ok else 'fail' }}">{{ 'OK' if e.ok else 'FAILED' }}</span></td></tr>
  {% else %}<tr><td colspan="7" class="empty">No events match these filters.</td></tr>{% endfor %}
  </tbody></table></div></div>
 {% if ev.pages > 1 %}<div class="pager">{% for p in near %}<a class="{{ 'on' if p==ev.page }}" href="/audit?{{ qs ~ '&' if qs }}page={{ p }}">{{ p }}</a>{% endfor %}</div>{% endif %}
</section>
{% endblock %}"""

FORBIDDEN = r"""{% extends "base.html" %}
{% block title %}PRAMAAN - Not allowed{% endblock %}
{% block content %}
<section><div class="card empty"><div class="atitle" style="font-size:26px">This page is for the Support team</div>
 <p>Your sign-in belongs to the {{ team }} team. The attempt has been written to the audit log.</p><div class="cta" style="justify-content:center"><a class="btn" href="/review">Back to Payment review</a></div></div></section>
{% endblock %}"""

TEMPLATES = {"base.html": BASE, "login.html": LOGIN, "review.html": REVIEW, "overdue.html": OVERDUE, "dashboard.html": DASHBOARD, "audit.html": AUDIT, "forbidden.html": FORBIDDEN}
CSS += """
.tblwrap{overflow-x:auto;padding:6px 14px}.tbl{width:100%;border-collapse:collapse;font-size:15px}
.tbl th,.tbl td{padding:11px 10px;text-align:left;border-bottom:1px solid var(--divider);white-space:nowrap}.tbl th{color:var(--muted)}.tbl .r{text-align:right}
.aglegend{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}
.agb{display:inline-block;padding:4px 11px;border-radius:999px;font-weight:600;color:#111;background:var(--a)}
.agb.d1_30{--a:#8BD346}.agb.d31_60{--a:#FFD23F}.agb.d61_90{--a:#FF9F1C}.agb.d90{--a:#E5383B;color:#fff}
.bc{margin:0;min-width:0;overflow-x:auto}.yl,.xl{color:var(--muted);font-size:13px}.xl{text-align:center;margin-top:6px}
.plot{display:flex;gap:10px;height:220px;border-left:1px solid var(--muted);border-bottom:1px solid var(--muted);padding:0 8px;margin-top:6px}
.bcol{flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;font-size:12px;text-align:center}.bcol u{display:block;width:70%;max-width:56px;background:var(--green)}
.xs{display:flex;gap:10px;padding:4px 8px 0}.xs small{flex:1;text-align:center}
"""

CSS += """
.toolbar{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px}
.hrow{display:grid;gap:12px;padding:8px 22px;color:var(--muted);font-weight:600;font-size:14px}
.p2-main.cr,.p2-main.cf,.hrow{display:grid;gap:12px;align-items:center}
.cr{grid-template-columns:22px 1.2fr 1.6fr .9fr 1.3fr .9fr .9fr .7fr 1.5fr}
.cf{grid-template-columns:1.6fr 1.8fr .6fr 1fr .8fr 1.1fr .9fr 1fr}
.cr>*,.cf>*{min-width:0;margin:0!important;text-align:left!important}.utr{overflow-wrap:anywhere;font-size:14px}
.cr .cust,.cf .cust,.cr .amt2,.cf .amt2{font-size:15px}
@media(max-width:1000px){.hrow{display:none}.p2-main.cr,.p2-main.cf{grid-template-columns:1fr 1fr}}
.d1_30{--a:#5ED34A}.d31_60{--a:#FFC93C}.d61_90{--a:#FF8A3D}.d90{--a:#F0453A}
.key i{display:inline-block;width:14px;height:14px;border-radius:3px;background:var(--a);margin-right:6px;vertical-align:-2px}.aglegend{gap:18px}
.age{display:inline-flex;align-items:center;gap:10px;color:var(--a);font-weight:600;white-space:nowrap}
.age s{display:inline-block;width:100px;height:9px;border-radius:9px;background:#333;text-decoration:none}.age u{display:block;height:100%;border-radius:9px;background:var(--a)}
.bcol u{background:var(--a,#5ED34A)}.bcol.p{--a:#FFC93C}.bcol.u{--a:#F0453A}
"""

CSS += """
.cr{grid-template-columns:20px 140px minmax(0,1.6fr) 90px minmax(0,1.2fr) 90px 104px 70px 172px;gap:8px!important}
.p2-main.cr,.hrow.cr{padding-left:16px;padding-right:12px}
.cr .btn.small{padding:7px 12px;font-size:12px}.cr .acts2{display:flex;gap:6px;flex-wrap:nowrap}
.cr .badge{padding-left:6px;padding-right:6px;font-size:11.5px;text-align:center!important;white-space:nowrap}
.cr .invlink{font-size:13px;white-space:nowrap}.cr .dd{padding-left:8px;padding-right:8px}
.cf .btn.small{padding:7px 12px;font-size:12px}.toolbar{margin-bottom:8px}
"""

CSS += ".tblwrap{margin-bottom:28px}"

CSS += """
.hrow,.tbl th,.atable th{color:#fff!important;font-weight:800;text-transform:uppercase;letter-spacing:.03em}
.hrow{font-size:13px}.tbl th{font-size:13px}.ovf{margin-bottom:12px}.pst span{display:block;font-size:13px;white-space:nowrap}
.cf{grid-template-columns:1.5fr 1.7fr 1.2fr .9fr .7fr 1fr .9fr 1fr}.umail{margin:0 18px 16px}.umail pre{white-space:pre-wrap}
"""

CSS += ".tbl th,.tbl td{padding-left:7px;padding-right:7px}.tbl{font-size:14px}.tbl th{font-size:12px;letter-spacing:0;white-space:normal}"

CSS += """
.kpis,.pg{display:grid;gap:16px;margin-top:16px}.kpis{grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}.pg{grid-template-columns:repeat(auto-fit,minmax(min(420px,100%),1fr))}
.pc{position:relative;padding:22px;border:1px solid #31522c;border-radius:18px;background:linear-gradient(160deg,#252b23,#1e1e1e 60%);transition:box-shadow .2s,border-color .2s}
.pc:hover{border-color:#5ED34A;box-shadow:0 0 24px #5ED34A33}.pc h4{margin:0 0 16px;font-size:14px;letter-spacing:.1em;text-transform:uppercase;color:#fff}.pc small{color:var(--muted)}
.kpi b{display:block;font-size:42px;color:#5ED34A;text-shadow:0 0 18px #5ED34A66}
.dn{display:flex;gap:28px;align-items:center;flex-wrap:wrap}.ring{width:170px;height:170px;border-radius:50%;display:grid;place-items:center;filter:drop-shadow(0 0 10px #5ED34A33)}
.ring>div{width:118px;height:118px;border-radius:50%;background:#202020;display:flex;flex-direction:column;align-items:center;justify-content:center}.ring b{font-size:32px}
.dn ul{list-style:none;margin:0;padding:0;flex:1;min-width:180px}.dn li{position:relative;display:flex;gap:10px;align-items:center;padding:8px 10px;border-radius:10px}.dn li b{margin-left:auto}.dn li i{width:12px;height:12px;border-radius:3px}
.cl{display:flex;gap:14px;align-items:flex-end;height:190px;border-bottom:1px solid #555}.col{position:relative;flex:1;display:flex;flex-direction:column;align-items:center}.col u{display:block;width:60%;max-width:46px;border-radius:8px 8px 0 0}
.hb{position:relative;display:grid;grid-template-columns:1.4fr 1.2fr auto;gap:12px;align-items:center;padding:9px 8px;border-radius:10px}.hb s{height:10px;border-radius:9px;background:#333}.hb u{display:block;height:100%;border-radius:9px;background:linear-gradient(90deg,#2f8f25,#5ED34A);box-shadow:0 0 12px #5ED34A88}
.dn li:hover,.hb:hover,.col:hover{background:#5ED34A14}
"""

TEMPLATES["activity.html"] = """{% extends "base.html" %}
{% block title %}PRAMAAN - Activity{% endblock %}
{% block content %}
<section><div class="atitle">Activity</div><p class="asub">Statements received, what Finance did with each payment and every mail sent</p>
 <form class="afilter card" method="get" action="/activity"><select name="run" aria-label="Statement" onchange="this.form.submit()"><option value="">All statements</option>{% for r in runs %}<option value="{{ r.id }}" {{ 'selected' if r.id==chosen }}>{{ r.started_at.strftime('%d %b %Y, %H:%M') }} | {{ r.file_name }}</option>{% endfor %}</select><button class="btn small">Show</button></form>
 {% for b in blocks %}
 <div class="card tblwrap"><h4>{{ b.run.file_name }} &middot; received {{ b.run.started_at.strftime('%d %b %Y, %H:%M') }}</h4>
  <p>{{ b.rows|length }} payments, INR {{ b.total|inr }} &middot; {{ b.full }} fully paid, {{ b.part }} partly paid, {{ b.unmatched }} unmatched &middot; {{ b.approved }} approved, {{ b.rejected }} rejected, {{ b.waiting }} waiting, {{ b.posted }} posted to Odoo</p>
  <table class="tbl"><thead><tr><th>Invoice</th><th>Narration</th><th class="r">Amount</th><th>Result</th><th>Finance action</th></tr></thead><tbody>
  {% for t in b.rows %}<tr><td>{{ t.invoice or '-' }}</td><td class="wrapc">{{ t.description }}<br><small>{{ t.utr }}</small></td><td class="r">{{ t.credit|inr }}</td><td>{{ labels[t.cls] }}</td>
   <td>{% if t.decision in ('APPROVED','REJECTED') %}{{ t.decision|capitalize }} by {{ t.decided_by }}<br><small>{{ t.decided_at.strftime('%d %b, %H:%M') if t.decided_at }}{{ ' | posted ' ~ (t.post_ref or '') if t.posted }}</small>{% elif t.decision=='PENDING' %}Waiting for review{% else %}-{% endif %}</td></tr>{% endfor %}
  </tbody></table></div>
 {% else %}<div class="card empty">No statement has been received yet.</div>{% endfor %}
 <div class="card tblwrap"><h4>Mails sent</h4><table class="tbl"><thead><tr><th>When / by</th><th>Customer</th><th>Subject and invoices</th><th>Status</th></tr></thead><tbody>
  {% for m in mails %}<tr><td>{{ m.created_at.strftime('%d %b, %H:%M') }}<br><small>{{ m.sent_by }}</small></td><td class="wrapc">{{ m.customer }}<br><small>{{ m.sent_to }}</small></td><td class="wrapc">{{ m.subject }}<br><small>{{ m.invoices }}</small></td><td>{{ {'SENT':'Sent','DRY':'Dry run, not sent','FAILED':'Failed'}.get(m.status, m.status) }}</td></tr>{% else %}<tr><td colspan="4">No mails yet.</td></tr>{% endfor %}
 </tbody></table></div>
 <div class="card tblwrap"><h4>Other actions</h4><table class="tbl"><thead><tr><th>When</th><th>User</th><th>Action</th><th>Detail</th></tr></thead><tbody>
  {% for e in events %}<tr><td>{{ e.ts.strftime('%d %b, %H:%M') }}</td><td>{{ e.username }}</td><td>{{ e.action }}</td><td class="wrapc">{{ e.detail }}</td></tr>{% endfor %}
 </tbody></table></div>
</section>
{% endblock %}"""

CSS += """
.runpick{display:flex;gap:8px;align-items:center;color:var(--muted)}.runpick select{max-width:min(560px,80vw);padding:9px 12px;border-radius:10px;background:#202020;color:#fff;border:1px solid #31522c}
.tbl td.wrapc{white-space:normal;max-width:360px;overflow-wrap:anywhere}.tblwrap{padding:14px}
"""

CSS += ".cr .acts2{flex-wrap:wrap}.cr .state .btn{margin-top:6px}"
