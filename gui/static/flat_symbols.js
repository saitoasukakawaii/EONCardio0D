// Flat semantic line symbols; labels remain the authoritative native element type.
const ns="http://www.w3.org/2000/svg";
const paths={
    R:["M1 16H6L9 10L13 22L17 10L21 22L25 16H31"],
    RL:["M1 16H4L6 11L9 21L12 11L15 16","M15 16C15 9 21 9 21 16C21 9 27 9 27 16H31"],
    C:["M1 16H12M12 7V25M20 7V25M20 16H31"],
    RCR:["M1 8H4L6 5L9 11L12 5L15 8H17L20 5L23 11L26 5L29 8H31","M16 8V19M10 19H22M10 23H22M16 23V30"],
    Valve:["M1 16H8M8 8L21 16L8 24ZM22 8V24M22 16H31"],
    Pressure:["M1 16H6M26 16H31M12 16H20M16 12V20"],
    Chamber:["M1 16H5M27 16H31M7 11C7 5 14 4 16 10C18 4 25 5 25 11C25 19 16 25 16 25S7 19 7 11Z"],
    Vessel1D:["M1 11H31M1 21H31M8 16H23M19 12L23 16L19 20"],
    TaperedVessel1D:["M1 8L31 13M1 24L31 19M8 16H23M19 12L23 16L19 20"],
    Vein1D:["M1 10Q16 14 31 10M1 22Q16 18 31 22"],
    Network1D:["M1 16H11M11 16L20 7H31M11 16L20 25H31"],
    Junction:["M1 16H16M16 16L30 6M16 16L30 26"]
};
export function moduleGlyph(type){
    const s=document.createElementNS(ns,"svg");s.setAttribute("viewBox","0 0 32 32");s.setAttribute("aria-hidden","true");s.setAttribute("focusable","false");s.classList.add("module-glyph");
    const elem=(tag,a)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(a))e.setAttribute(k,v);s.append(e);return e;};
    for(const d of paths[type]??[])elem("path",{d,fill:"none",stroke:"currentColor","stroke-width":1.7,"stroke-linecap":"round","stroke-linejoin":"round"});
    if(type==="Pressure")elem("circle",{cx:16,cy:16,r:10,fill:"none",stroke:"currentColor","stroke-width":1.7});
    if(type==="Junction")elem("circle",{cx:16,cy:16,r:3,fill:"currentColor"});
    return s;
}
