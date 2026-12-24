const fs=require('fs');global.window={};eval(fs.readFileSync(process.argv[2],'utf8'));
const T=[0,1,2,3].map(i=>fs.readFileSync(__dirname+'/be/help/h'+i+'.txt','utf8').replace(/\n$/,'').split('\n')).flat();
let k=0;function nx(s){const t=T[k++];if(t===undefined)throw new Error('short');return t;}
function w(x){if(typeof x==='string')return nx(x);if(Array.isArray(x))return x.map(w);if(x&&typeof x==='object'){const o={};for(const key of Object.keys(x)){if(key==='id')o[key]=x[key];else if(key==='go')o.go=[x.go[0],nx(x.go[1])];else o[key]=w(x[key]);}return o;}return x;}
const out=w(window.SG_HELP); if(k!==T.length)throw new Error('count '+k+' '+T.length);
fs.writeFileSync(process.argv[3],'/* Кіраўніцтва карыстальніка SchoolGrade па-беларуску (структура як у help.js; згенеравана з перакладу) */\nwindow.SG_HELP_BE = '+JSON.stringify(out,null,1)+';\n');
console.log('ok',k);
