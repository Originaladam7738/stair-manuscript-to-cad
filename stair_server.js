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
const CLAUDE_CLI = (() => {
  if (process.env.CLAUDE_CLI_PATH) return process.env.CLAUDE_CLI_PATH;
  // Global npm install (container)
  const g = '/usr/local/lib/node_modules/@anthropic-ai/claude-code/cli.js';
  if (fs.existsSync(g)) return g;
  // NVM local dev
  const nvm = path.join(
    process.env.HOME || '/root',
    '.nvm/versions/node/v22.18.0/lib/node_modules/@anthropic-ai/claude-code/cli.js'
  );
  if (fs.existsSync(nvm)) return nvm;
  return 'claude'; // fallback: hope it's in PATH
})();
const MIME = {
  '.html':'text/html; charset=utf-8','.js':'application/javascript','.css':'text/css',
  '.json':'application/json','.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png',
};

const PROMPT = `這是樓梯工程手寫丈量手稿。每個區段有一條斜線，斜線旁標數值。

重要規則：
- angle(斜度)是30~42之間的兩位數
- steps(階梯數)可以是1~15之間的數字（1也是合法的，表示只有一階）
- length(總長)如實辨識，不要修改原始數字。可能是三位數(如310,320)或四位數(如2130,2745)
- 底部寫0表示first_step=0, bottom=0
- 圓圈數字代表編號，name欄位用阿拉伯數字表示(如①→-1, ②→-2, ③→-3, ④→-4)

6個數值位置：
- 斜線左上角 = top 頂平台 (0~300mm)
- 斜線旁的數字 = length 總長 (原始數字如實回報，不要自行加0)
- 斜線左側兩位數 = angle 斜度 (30~42度)
- 斜線中間小數字 = steps 階梯數 (1~15)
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
        let imgIdx = 0;

        for (const f of body.files) {
          const rawData = f.data.replace(/^data:[^;]+;base64,/, '');
          const buf = Buffer.from(rawData, 'base64');
          const isPDF = f.name.toLowerCase().endsWith('.pdf') || f.data.startsWith('data:application/pdf');

          if (isPDF) {
            // Convert PDF pages to images via Python
            const tmpPdf = path.join(DIR, `_tmp_upload.pdf`);
            fs.writeFileSync(tmpPdf, buf);
            console.log(`  PDF: ${f.name} (${(buf.length/1024).toFixed(0)}KB)`);

            try {
              const result = require('child_process').execFileSync('python3', ['-c', `
import sys, json
try:
    from pdf2image import convert_from_path
    images = convert_from_path("${tmpPdf}", dpi=150)
    out = []
    for i, img in enumerate(images):
        p = "${path.join(DIR, '_tmp_')}" + str(${imgIdx} + i) + ".jpg"
        img.save(p, "JPEG", quality=75)
        out.append(p)
    print(json.dumps(out))
except ImportError:
    # Fallback: use PIL if pdf2image not available
    from PIL import Image
    img = Image.open("${tmpPdf}")
    pages = []
    try:
        while True:
            p = "${path.join(DIR, '_tmp_')}" + str(${imgIdx} + len(pages)) + ".jpg"
            img.save(p, "JPEG", quality=75)
            pages.append(p)
            img.seek(img.tell() + 1)
    except EOFError:
        pass
    if not pages:
        # Last resort: just save the PDF path and let Claude read it directly
        print(json.dumps(["${tmpPdf}"]))
    else:
        print(json.dumps(pages))
`], {timeout: 30000}).toString().trim();

              const pagePaths = JSON.parse(result);
              pagePaths.forEach((pp, pi) => {
                // Optimize
                try {
                  require('child_process').execFileSync('python3', ['-c', `
from PIL import Image
img = Image.open("${pp}")
img.thumbnail((1400,1400), Image.LANCZOS)
img.save("${pp}", "JPEG", quality=75)
`], {timeout: 10000});
                } catch(e) {}
                const kb = (fs.statSync(pp).size/1024).toFixed(0);
                const pageName = pagePaths.length > 1 ? `${f.name} p${pi+1}` : f.name;
                console.log(`  [${imgIdx+1}] ${pageName} → ${pp} (${kb}KB)`);
                paths.push({path: pp, name: pageName, size: kb});
                imgIdx++;
              });
            } catch(e) {
              // If PDF conversion fails, pass the PDF file directly to Claude
              console.log(`  PDF conversion failed: ${e.message}, passing PDF directly`);
              paths.push({path: tmpPdf, name: f.name, size: (buf.length/1024).toFixed(0)});
              imgIdx++;
            }
          } else {
            // Regular image
            const tmp = path.join(DIR, `_tmp_${imgIdx}.jpg`);
            fs.writeFileSync(tmp, buf);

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
            console.log(`  [${imgIdx+1}] ${f.name} → ${tmp} (${kb}KB)`);
            paths.push({path: tmp, name: f.name, size: kb});
            imgIdx++;
          }
        }

        res.writeHead(200, {'Content-Type':'application/json'});
        res.end(JSON.stringify({success:true, files: paths}));
      } catch(err) {
        res.writeHead(200, {'Content-Type':'application/json'});
        res.end(JSON.stringify({success:false, error:err.message}));
      }
    });
    return;
  }

  // ── POST /template — upload DWG/DXF, extract handrail template ──
  if (req.method === 'POST' && req.url === '/template') {
    const chunks = [];
    req.on('data', c => chunks.push(c));
    req.on('end', async () => {
      try {
        const body = JSON.parse(Buffer.concat(chunks).toString());
        const rawData = body.data.replace(/^data:[^;]+;base64,/, '');
        const buf = Buffer.from(rawData, 'base64');
        const ext = body.name.toLowerCase().endsWith('.dwg') ? '.dwg' : '.dxf';
        const tmpIn = path.join(DIR, `_tmp_template${ext}`);
        const tmpOut = path.join(DIR, '_tmp_template.json');
        fs.writeFileSync(tmpIn, buf);
        console.log(`[${ts()}] Extracting template from ${body.name} (${(buf.length/1024).toFixed(0)}KB)...`);

        await new Promise((resolve, reject) => {
          execFile('python3', [path.join(DIR, 'extract_template.py'), tmpIn, tmpOut], {
            timeout: 60000, cwd: DIR,
          }, (err, stdout, stderr) => {
            if (err) reject(new Error('Template extract: ' + (stderr || err.message).substring(0, 300)));
            else { console.log(`[${ts()}] Template: ${stdout.trim()}`); resolve(); }
          });
        });

        const template = JSON.parse(fs.readFileSync(tmpOut, 'utf-8'));
        [tmpIn, tmpOut, tmpIn.replace('.dwg','.dxf')].forEach(f => { try { fs.unlinkSync(f); } catch(e) {} });

        res.writeHead(200, {'Content-Type':'application/json'});
        res.end(JSON.stringify({success:true, template}));
      } catch(err) {
        console.error('Template error:', err.message);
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
        const tmpTmpl = path.join(DIR, '_tmp_tmpl.json');
        fs.writeFileSync(tmpJson, JSON.stringify(data.sections));

        // Save template if provided
        const tmplArg = data.template ? tmpTmpl : 'null';
        if (data.template) fs.writeFileSync(tmpTmpl, JSON.stringify(data.template));

        await new Promise((resolve, reject) => {
          execFile('python3', [path.join(DIR,'stair_export.py'), tmpJson, tmpDxf, tmplArg],
            {timeout:30000,cwd:DIR}, (err,out,serr) => {
              if(err) reject(new Error('Python: '+(serr||err.message).substring(0,200)));
              else { console.log('  Export:', (out||'').trim()); resolve(); }
            });
        });

        let outFile=tmpDxf, outName='stair_export.dxf', outMime='application/dxf';
        if (format === 'dwg') {
          await new Promise((resolve, reject) => {
            const hasDirect = fs.existsSync('/usr/local/bin/dxf2dwg') || fs.existsSync('/usr/bin/dxf2dwg');
            if (hasDirect) {
              execFile('dxf2dwg',[tmpDxf],{timeout:30000,cwd:DIR},(err)=>{
                if(err) reject(new Error('DWG convert: '+err.message.substring(0,200)));
                else resolve();
              });
            } else {
              execFile('docker',['run','--rm','-v',`${DIR}:/data`,'kuzoncby/libredwg','sh','-c','cd /data && dxf2dwg _tmp_export.dxf'],
                {timeout:30000,cwd:DIR},(err)=>{
                  if(err) reject(new Error('DWG convert: '+err.message.substring(0,200)));
                  else resolve();
                });
            }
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

  // ── POST /parse-dwg — parse DWG/DXF to JSON for viewer ──
  if (req.method === 'POST' && req.url === '/parse-dwg') {
    const chunks = [];
    req.on('data', c => chunks.push(c));
    req.on('end', async () => {
      try {
        const body = JSON.parse(Buffer.concat(chunks).toString());
        const rawData = body.data.replace(/^data:[^;]+;base64,/, '');
        const buf = Buffer.from(rawData, 'base64');
        const ext = body.name.toLowerCase().endsWith('.dwg') ? '.dwg' : '.dxf';
        const tmpIn = path.join(DIR, `_tmp_viewer${ext}`);
        const tmpOut = path.join(DIR, '_tmp_viewer.json');
        fs.writeFileSync(tmpIn, buf);
        console.log(`[${ts()}] Parsing ${body.name} (${(buf.length/1024).toFixed(0)}KB)...`);

        await new Promise((resolve, reject) => {
          execFile('python3', [path.join(DIR, 'parse_dxf.py'), tmpIn, tmpOut], {
            timeout: 60000, cwd: DIR,
          }, (err, stdout, stderr) => {
            if (err) reject(new Error('Parse DXF: ' + (stderr || err.message).substring(0, 300)));
            else { console.log(`[${ts()}] ${stdout.trim()}`); resolve(); }
          });
        });

        const result = fs.readFileSync(tmpOut, 'utf-8');
        [tmpIn, tmpOut].forEach(f => { try { fs.unlinkSync(f); } catch(e) {} });
        // Also clean up DWG→DXF conversion artifact
        if (ext === '.dwg') try { fs.unlinkSync(tmpIn.replace('.dwg','.dxf')); } catch(e) {}

        res.writeHead(200, {'Content-Type':'application/json'});
        res.end(result);
      } catch(err) {
        console.error('Parse DWG error:', err.message);
        res.writeHead(200, {'Content-Type':'application/json'});
        res.end(JSON.stringify({error: err.message}));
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
        try {
          let arr = JSON.parse(m[0]);
          // Post-process: sanitize names and validate
          arr = arr.map(s => {
            // Replace circled numbers with -N
            if (s.name) s.name = s.name
              .replace(/①/g,'-1').replace(/②/g,'-2').replace(/③/g,'-3').replace(/④/g,'-4')
              .replace(/⑤/g,'-5').replace(/⑥/g,'-6').replace(/⑦/g,'-7').replace(/⑧/g,'-8');
            // Validate: if steps=1 and length>1000, it's probably a 3-digit number misread as 4-digit
            if (s.steps === 1 && s.length > 1000) {
              // e.g. 3100→310, 3200→320, 3150→315
              const fixed = Math.round(s.length / 10);
              console.log(`  ⚠ Fix length: ${s.name} steps=1, ${s.length}→${fixed}`);
              s.length = fixed;
            }
            return s;
          });
          resolve(arr);
        }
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
