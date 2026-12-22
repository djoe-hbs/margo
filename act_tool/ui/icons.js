// Margo – drawn, animated icons (no emoji). ICON("name") gives the markup; the movement is in icons.css.
const ICON = (() => {
  const grad = (id, a, b, c) => `<linearGradient id="ig-${id}" x1="0" y1="0" x2=".35" y2="1"><stop stop-color="${a}"/><stop offset=".55" stop-color="${b}"/><stop offset="1" stop-color="${c}"/></linearGradient>`;
  const defs = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>${[
    ["paper", "#ffffff", "#eaf0fc", "#bccbe8"], ["blue", "#8dbbff", "#3d77f2", "#1a43b4"], ["gold", "#ffe9a0", "#ffb52e", "#d9720c"], ["green", "#8ff0c0", "#1fb378", "#0a6a47"],
    ["red", "#ffb0a6", "#ee4d52", "#a81e38"], ["plum", "#e7b8ff", "#a855dc", "#6a2399"], ["wood", "#f3c793", "#c98645", "#85501f"], ["skin", "#ffe6c4", "#ffc78a", "#e2954f"], ["steel", "#f4f8ff", "#a9b9d4", "#66789a"],
  ].map((g) => grad(...g)).join("")}</defs></svg>`;
  document.body.insertAdjacentHTML("afterbegin", defs);
  const F = (c) => `fill="url(#ig-${c})"`, L = (c, w = 2) => `fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"`;
  const shine = (d) => `<path d="${d}" fill="none" stroke="#fff" stroke-width="1.4" stroke-linecap="round" opacity=".75"/>`;
  const sheet = `<path d="M8 3h11l7 7v17a2.500 2.500 0 0 1-2.500 2.500h-15.500A2.500 2.500 0 0 1 5.500 27V5.500A2.500 2.500 0 0 1 8 3z" ${F("paper")}/><path d="M19 3v5a2 2 0 0 0 2 2h5z" fill="#9db3dc"/>`;
  const star = (x, y, r) => `M${x} ${y - r}Q${x + r * 0.16} ${y - r * 0.16} ${x + r} ${y}Q${x + r * 0.16} ${y + r * 0.16} ${x} ${y + r}Q${x - r * 0.16} ${y + r * 0.16} ${x - r} ${y}Q${x - r * 0.16} ${y - r * 0.16} ${x} ${y - r}z`;
  const I = {
    doc: `<g class="a-float">${sheet}<path class="a-write" d="M10 15h12M10 19h12M10 23h7" ${L("#3d77f2", 1.9)}/></g>`,
    nodoc: `<g class="a-float">${sheet}<path d="M12.500 17a3.500 3.500 0 1 1 4.800 3.200c-1 .5-1.300 1-1.300 2" ${L("#3d77f2")}/><circle cx="16" cy="25.300" r="1.300" fill="#3d77f2"/></g>`,
    book: `<path d="M16 8C12.500 5.300 8 5 3.500 6v19c4.500-1 9-.6 12.500 2z" ${F("blue")}/><path d="M16 8c3.500-2.700 8-3 12.500-2v19c-4.500-1-9-.6-12.500 2z" ${F("blue")}/><path d="M16 9.500c3-2 6.500-2.300 10.500-1.700v15.400c-4-.6-7.500-.2-10.500 1.500z" ${F("paper")}/><path d="M16 9.500c-3-2-6.500-2.300-10.500-1.700v15.400c4-.6 7.500-.2 10.500 1.500z" ${F("paper")}/><path class="a-page" d="M16 9.500c3-2 6.500-2.300 10.500-1.700v15.400c-4-.6-7.500-.2-10.500 1.500z" ${F("paper")} stroke="#bccbe8" stroke-width=".6"/>`,
    warn: `<g class="a-shake"><path d="M13.400 4.700a3 3 0 0 1 5.200 0l10.300 18a3 3 0 0 1-2.600 4.500H5.700a3 3 0 0 1-2.600-4.500z" ${F("gold")}/>${shine("M13.800 7.500 7 19.300")}<path d="M16 11v7" ${L("#6b3200", 3)}/><circle cx="16" cy="22.700" r="1.800" fill="#6b3200"/></g>`,
    pencil: `<path class="a-trace" d="M5 28c4-2.500 6 1.500 10 0s6-1 12-.5" ${L("currentColor", 1.6)} opacity=".6"/><g class="a-scribble"><path d="m21.500 4.500 6 6L13 25l-7.500 1.500L7 19z" ${F("gold")}/><path d="m21.500 4.500 1.200-1.200a2.500 2.500 0 0 1 3.500 0L28.700 5.800a2.500 2.500 0 0 1 0 3.500l-1.200 1.200z" ${F("red")}/><path d="m7 19 6 6-7.500 1.500z" ${F("skin")}/><path d="m6 23.700-.5 2.800 2.800-.5z" fill="#33251a"/>${shine("m20.500 8.300-10 10")}</g>`,
    undo: `<g class="a-back"><path d="M12.500 5 5 12l7.500 7v-4.300h5a4.700 4.700 0 0 1 0 9.300H11a2.300 2.300 0 0 0 0 4.500h6.700a9.200 9.200 0 0 0 0-18.400h-5.200z" ${F("blue")}/>${shine("M11 9 8 12")}</g>`,
    stop: `<g class="a-shake"><path d="M11 3h10l8 8v10l-8 8H11l-8-8V11z" ${F("red")}/>${shine("M11.600 5.200 5.500 11.300")}<path d="M10.500 16h11" ${L("#fff", 3.4)}/></g>`,
    search: `<g class="a-look"><path d="m20 20 7.500 7.500" ${L("#85501f", 5)}/><path d="m20.500 20 6.500 6.500" ${L("#f3c793", 1.600)}/><circle cx="13" cy="13" r="9.500" ${F("steel")}/><circle cx="13" cy="13" r="7" fill="#cfe4ff"/><path d="M8.500 11.500a5 5 0 0 1 4-3.300" ${L("#fff", 2)}/></g>`,
    spark: `<path class="a-twinkle" d="${star(13.5, 16, 11.500)}" ${F("gold")}/><path class="a-twinkle b" d="${star(25, 7, 5)}" ${F("blue")}/><path class="a-twinkle c" d="${star(25.500, 25, 4)}" ${F("plum")}/>`,
    gem: `<path class="a-twinkle" d="${star(16, 16, 14)}" ${F("plum")}/>`,
    chat: `<g class="a-talk"><path d="M8 5h16a5 5 0 0 1 5 5v8a5 5 0 0 1-5 5h-9l-6.500 5.500V23H8a5 5 0 0 1-5-5v-8a5 5 0 0 1 5-5z" ${F("plum")}/>${shine("M6 11.500A3.500 3.500 0 0 1 9 8")}<g fill="#fff"><circle class="a-dot" cx="10.500" cy="14.500" r="1.900"/><circle class="a-dot b" cx="16" cy="14.500" r="1.900"/><circle class="a-dot c" cx="21.500" cy="14.500" r="1.900"/></g></g>`,
    press: `<path d="M4 24.500h24v2a2.500 2.500 0 0 1-2.500 2.500h-19A2.500 2.500 0 0 1 4 26.500z" ${F("red")}/><circle class="a-ring" cx="16" cy="22" r="6" ${L("#ee4d52", 1.700)}/><path class="a-press" d="M14 4.500a2.400 2.400 0 0 1 4.800 0V11l5 1.200a3 3 0 0 1 2.200 3.200c-.3 3-1.600 5.600-3.500 7.100h-7.500L9.700 16c-1.300-1.900 1-3.900 2.700-2.400l1.600 1.400z" ${F("skin")}/>`,
    broom: `<g class="a-sweep"><path d="M23.500 3 15 15" ${L("#c98645", 3)}/><path d="m10.500 12.500 8 5.700c.3 4-2 8.500-5.500 11L3.500 22.500c3.500-2 5.500-5.500 7-10z" ${F("gold")}/><path d="m11 14.500 7 5" ${L("#ee4d52", 2)}/><path d="M8 24.500l3-4M11.500 27l3-4" ${L("#b45c08", 1.200)}/></g>`,
    copy: `<g class="a-float"><rect x="5.500" y="5" width="21" height="24.500" rx="3" ${F("wood")}/><rect x="8" y="8" width="16" height="19" rx="1.500" ${F("paper")}/><rect x="11" y="2.500" width="10" height="6.500" rx="2" ${F("steel")}/><path class="a-write" d="m11.500 18 3.200 3.300 6-7" ${L("#1fb378", 2.600)}/></g>`,
    check: `<g class="a-pop"><circle cx="16" cy="16" r="12.500" ${F("green")}/>${shine("M7.300 13a9.500 9.500 0 0 1 6-6")}<path class="a-write" d="m10 16.700 4.300 4.300 8-9.300" ${L("#fff", 3.200)}/></g>`,
    chart: `<rect x="3" y="3.500" width="26" height="25" rx="4" ${F("paper")}/><g class="a-bars"><rect x="7" y="16" width="4.500" height="9" rx="1.200" ${F("blue")}/><rect x="13.750" y="11" width="4.500" height="14" rx="1.200" ${F("green")}/><rect x="20.500" y="7.500" width="4.500" height="17.500" rx="1.200" ${F("gold")}/></g>`,
    key: `<g class="a-key"><path d="M18.500 13.500 28 23v4.500h-4.500V25H21v-2.500h-2.500L15.500 19z" ${F("gold")}/><circle cx="11.500" cy="11.500" r="8.500" ${F("gold")}/><circle cx="9.300" cy="9.300" r="2.500" fill="#7a3f05"/>${shine("M5.500 13.500a6 6 0 0 1 .3-4.500")}</g>`,
    bulb: `<g class="a-glow"><path d="M16 2.500a9.500 9.500 0 0 0-5.500 17.200c1 .8 1.500 1.700 1.500 2.800h8c0-1.100.5-2 1.500-2.800A9.500 9.500 0 0 0 16 2.500z" ${F("gold")}/>${shine("M10 11a6 6 0 0 1 4-4.700")}</g><path d="M12.300 24h7.400v2.300a3 3 0 0 1-3 3h-1.400a3 3 0 0 1-3-3z" ${F("steel")}/>`,
    x: `<path d="m8 8 16 16M24 8 8 24" ${L("currentColor", 3.200)}/>`,
    info: `<circle cx="16" cy="16" r="12.500" ${F("blue")}/><path d="M16 15v7.500" ${L("#fff", 3)}/><circle cx="16" cy="10" r="1.900" fill="#fff"/>`,
  };
  const make = (name, cls = "") => `<svg class="ico i-${name} ${cls}" viewBox="0 0 32 32" aria-hidden="true">${I[name] || I.bulb}</svg>`;
  document.querySelectorAll("[data-ico]").forEach((e) => { e.insertAdjacentHTML("afterbegin", make(e.dataset.ico)); });
  return make;
})();

// The picture for empty lists: a page and a pen. mood: "" resting, "work" writing, "done" ticked.
function PAGE_ART(mood = "") {
  return `<svg class="page-art ${mood}" viewBox="0 0 120 100" aria-hidden="true">
    <rect class="pa-back" x="37" y="13" width="54" height="72" rx="7"/><rect class="pa-sheet" x="30" y="9" width="54" height="72" rx="7"/>
    <path class="pa-line" pathLength="100" d="M40 26h34"/><path class="pa-line b" pathLength="100" d="M40 38h34"/><path class="pa-line c" pathLength="100" d="M40 50h22"/>
    <path class="pa-mark" pathLength="100" d="M40 63h20"/><path class="pa-tick" pathLength="100" d="m47 61 7 7 14-16"/>
    <g class="pa-pen"><path class="pa-nib" d="m62 63 3.500-9.500 6 6z"/><path class="pa-body" d="m65.500 53.500 24-24a4.240 4.240 0 0 1 6 6l-24 24z"/></g></svg>`;
}
document.querySelectorAll(".page-slot").forEach((e) => (e.innerHTML = PAGE_ART()));
