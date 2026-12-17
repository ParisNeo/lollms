const { parse } = require('@vue/compiler-sfc');
const fs = require('fs');
const f='src/components/dm/DmWindow.vue';
const src = fs.readFileSync(f,'utf8');
const { errors } = parse(src,{filename:f});
for (const e of errors) console.log(e.message, e.loc && e.loc.start);
const lines = src.split(/\r?\n/);
for (const e of errors) { if (e.loc) { const l=e.loc.start.line; for(let i=Math.max(0,l-3); i<Math.min(lines.length,l+2);i++) console.log((i+1)+': '+lines[i]); console.log('---'); } }
