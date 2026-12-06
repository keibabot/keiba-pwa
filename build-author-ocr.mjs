import fs from 'node:fs';
fs.mkdirSync('vendor/ocr',{recursive:true});
for(const name of ['tesseract.min.js','worker.min.js'])fs.copyFileSync('node_modules/tesseract.js/dist/'+name,'vendor/ocr/'+name);
for(const name of fs.readdirSync('node_modules/tesseract.js-core'))if(/lstm\.(?:wasm\.js|wasm|js)$/.test(name))fs.copyFileSync('node_modules/tesseract.js-core/'+name,'vendor/ocr/'+name);
