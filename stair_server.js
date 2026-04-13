/**
 * Stair manuscript recognition server
 * Web UI → save images → parallel Claude CLI calls → JSON → CAD
 *
 * Usage: node stair_server.js
 * Open: http://localhost:3847/stair_editor.html
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const { execFile, spawn } = require('child_process');

const PORT = 3847;
const DIR = __dirname;
const CLAUDE_CLI = path.join(
  process.env.HOME || '/Users/' + require('os').userInfo().username,
  '.nvm/versions/node/v22.18.0/lib/node_modules/@anthropic-ai/claude-code/cli.js'
);
const MIME = {
  '.html':'text/html; charset=utf-8','.js':'application/javascript','.css':'text/css',
  '.json':'application/json','.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png',
};

const PROMPT = `這是樓梯工程手寫丈量手稿。每個區段有一條斜線，斜線旁標數值。

重要規則：
- angle(斜度)是30~42之間的兩位數
- steps(階梯數)是5~15之間的小數字
- length(總長)是1500~3200之間的三四位數，請仔細辨認每一位數字
- 底部寫0表示first_step=0, bottom=0
- 圓圈數字①②③④是區段編號

6個數值位置：
- 斜線左上角 = top 頂平台 (0~300mm)
- 斜線旁大數字 = length 總長 (1500~3200mm)
- 斜線左側兩位數 = angle 斜度 (30~42度)
- 斜線中間小數字 = steps 階梯數 (5~15)
- 斜線右下 = first_step 第一階 (0~250mm)
- 最底部 = bottom 底平台 (0~400mm)

只回傳JSON不要markdown:
[{"name":"名稱","top":數值,"length":數值,"steps":數值,"angle":數值,"first_step":數值,"bottom":數值}]
看不清填null。`;

const server = http.createServer((req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return; }

  // ── POST /upload — save multiple files, return paths ──
  if (req.method === 'POST' && req.url === '/upload') {
    const chunks = [];
    req.on('data', c => chunks.push(c));
    req.on('end', () => {
      try {
        const body = JSON.parse(Buffer.concat(chunks).toString());
        // body.files = [{name, data(base64)}]
        const paths = [];
        body.files.forEach((f, i) => {
          const tmp = path.join(DIR, `_tmp_${i}.jpg`);
          const imgData = f.data.replace(/^data:image\/\w+;base64,/, '');
          fs.writeFileSync(tmp, Buffer.from(imgData, 'base64'));

          // Optimize large images
          if (fs.statSync(tmp).size > 100000) {
            try {
              require('child_process').execFileSync('python3', ['-c', `
from PIL import Image
img = Image.open("${tmp}")
img.thumbnail((1400,1400), Image.LANCZOS)
img.save("${tmp}", "JPEG", quality=75)
`], {timeout: 10000});
            } catch(e) {}
          }
          const kb = (fs.statSync(tmp).size/1024).toFixed(0);
          console.log(`  [${i+1}] ${f.name} → ${tmp} (${kb}KB)`);
          paths.push({path: tmp, name: f.name, size: kb});
        });
        res.writeHead(200, {'Content-Type':'application/json'});
        res.end(JSON.stringify({success:true, files: paths}));
      } catch(err) {
        res.writeHead(200, {'Content-Type':'application/json'});
        res.end(JSON.stringify({success:false, error:err.message}));
      }
    });
    return;
  }

  // ── POST /recognize — SSE: process one image, stream progress ──
  if (req.method === 'POST' && req.url === '/recognize') {
    const chunks = [];
    req.on('data', c => chunks.push(c));
    req.on('end', async () => {
      try {
        const body = JSON.parse(Buffer.concat(chunks).toString());
        const imgPath = body.path;
        const kb = (fs.statSync(imgPath).size/1024).toFixed(0);

        console.log(`[${ts()}] Recognizing ${path.basename(imgPath)} (${kb}KB)...`);

        // SSE
        res.writeHead(200, {
          'Content-Type':'text/event-stream',
          'Cache-Control':'no-cache',
          'Connection':'keep-alive',
        });
        res.write(`data: ${JSON.stringify({status:'started',size:kb+'KB'})}\n\n`);
        const keepalive = setInterval(() => res.write(`data: {"status":"processing"}\n\n`), 8000);

        try {
          const result = await callClaude(imgPath);
          clearInterval(keepalive);
          console.log(`[${ts()}] Done: ${JSON.stringify(result).substring(0,120)}...`);
          res.write(`data: ${JSON.stringify({success:true, result})}\n\n`);
        } catch(err) {
          clearInterval(keepalive);
          console.error(`[${ts()}] Error:`, err.message);
          res.write(`data: ${JSON.stringify({success:false, error:err.message})}\n\n`);
        }
        res.end();
      } catch(err) {
        if (!res.headersSent) {
          res.writeHead(200,{'Content-Type':'application/json'});
          res.end(JSON.stringify({success:false, error:err.message}));
        }
      }
    });
    return;
  }

  // ── POST /export ──
  if (req.method === 'POST' && req.url === '/export') {
    let body = [];
    req.on('data', c => body.push(c));
    req.on('end', async () => {
      try {
        const data = JSON.parse(Buffer.concat(body).toString());
        const format = data.format || 'dxf';
        const tmpJson = path.join(DIR, '_tmp_export.json');
        const tmpDxf = path.join(DIR, '_tmp_export.dxf');
        const tmpDwg = path.join(DIR, '_tmp_export.dwg');
        fs.writeFileSync(tmpJson, JSON.stringify(data.sections));

        await new Promise((resolve, reject) => {
          execFile('python3', [path.join(DIR,'stair_export.py'), tmpJson, tmpDxf],
            {timeout:30000,cwd:DIR}, (err,out,serr) => {
              if(err) reject(new Error('Python: '+(serr||err.message).substring(0,200)));
              else resolve();
            });
        });

        let outFile=tmpDxf, outName='stair_export.dxf', outMime='application/dxf';
        if (format === 'dwg') {
          await new Promise((resolve, reject) => {
            execFile('docker',['run','--rm','-v',`${DIR}:/data`,'kuzoncby/libredwg','sh','-c','cd /data && dxf2dwg _tmp_export.dxf'],
              {timeout:30000,cwd:DIR}, (err) => {
                if(err) reject(new Error('DWG convert: '+err.message.substring(0,200)));
                else resolve();
              });
          });
          outFile=tmpDwg; outName='stair_export.dwg'; outMime='application/dwg';
        }
        const fileData = fs.readFileSync(outFile);
        res.writeHead(200,{'Content-Type':outMime,'Content-Disposition':`attachment; filename="${outName}"`,'Content-Length':fileData.length});
        res.end(fileData);
        [tmpJson,tmpDxf,tmpDwg].forEach(f=>{try{fs.unlinkSync(f)}catch(e){}});
      } catch(err) {
        res.writeHead(200,{'Content-Type':'application/json'});
        res.end(JSON.stringify({success:false, error:err.message}));
      }
    });
    return;
  }

  // ── Static files ──
  let fp = req.url === '/' ? '/stair_editor.html' : req.url;
  fp = path.join(DIR, decodeURIComponent(fp.split('?')[0]));
  try {
    if (!fs.statSync(fp).isFile()) throw 0;
    const ext = path.extname(fp).toLowerCase();
    res.writeHead(200,{'Content-Type':MIME[ext]||'application/octet-stream'});
    res.end(fs.readFileSync(fp));
  } catch(e) { res.writeHead(404); res.end('Not found'); }
});

function ts() { return new Date().toLocaleTimeString(); }

function callClaude(imagePath) {
  return new Promise((resolve, reject) => {
    const prompt = `Read the image file ${imagePath} then analyze it.\n\n${PROMPT}`;
    const env = {...process.env};
    delete env.CLAUDECODE;

    let stdout='', stderr='';
    const proc = spawn('node', [CLAUDE_CLI, '-p', '--output-format', 'text', '--max-turns', '2'], {
      cwd: DIR, env, stdio: ['pipe','pipe','pipe'],
    });
    proc.stdin.write(prompt);
    proc.stdin.end();
    proc.stdout.on('data', d => stdout += d);
    proc.stderr.on('data', d => stderr += d);

    const timer = setTimeout(() => { proc.kill('SIGTERM'); reject(new Error('Timeout 5min')); }, 300000);

    proc.on('close', code => {
      clearTimeout(timer);
      const output = stdout.trim();
      if (code !== 0 && !output) { reject(new Error('CLI exit '+code+': '+stderr.substring(0,200))); return; }
      const m = output.match(/\[\s*\{[\s\S]*\}\s*\]/);
      if (m) {
        try { resolve(JSON.parse(m[0])); }
        catch(e) { reject(new Error('JSON parse: '+m[0].substring(0,200))); }
      } else { reject(new Error('No JSON: '+output.substring(0,300))); }
    });
    proc.on('error', e => { clearTimeout(timer); reject(new Error('spawn: '+e.message)); });
  });
}

server.listen(PORT, () => {
  console.log(`\n  🏗️  樓梯手稿辨識伺服器 (支援多檔並行)`);
  console.log(`  📡  http://localhost:${PORT}/stair_editor.html\n`);
});
