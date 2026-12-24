const fs=require('fs');global.window={};eval(fs.readFileSync(process.argv[2],'utf8'));
const out=[];function w(x){if(typeof x==='string'){out.push(x);return}if(Array.isArray(x)){x.forEach(w);return}if(x&&typeof x==='object'){for(const k of Object.keys(x)){if(k==='id'||k==='go'&&false)continue; if(k==='go'){out.push(x.go[1]);continue} w(x[k])}}}
w(window.SG_HELP);fs.writeFileSync(process.argv[3],JSON.stringify(out,null,0));console.log(out.length,out.join('').length)
