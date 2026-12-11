const http = require('http');
const fs = require('fs');
const path = require('path');

const webRoot = path.resolve(__dirname, '../frontend/flutter/build/web');
const apiTarget = new URL(process.env.API_TARGET || 'http://127.0.0.1:3000');
const port = Number(process.env.PORT || 8081);

const mimeTypes = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.wasm': 'application/wasm',
};

const proxyApi = (request, response) => {
  const target = new URL(request.url || '/', apiTarget);
  const proxyRequest = http.request(
    {
      protocol: target.protocol,
      hostname: target.hostname,
      port: target.port,
      method: request.method,
      path: `${target.pathname}${target.search}`,
      headers: request.headers,
    },
    (proxyResponse) => {
      response.writeHead(proxyResponse.statusCode || 502, proxyResponse.headers);
      proxyResponse.pipe(response);
    },
  );

  proxyRequest.on('error', (error) => {
    response.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' });
    response.end(JSON.stringify({ error: 'Backend local no disponible', detail: error.message }));
  });
  request.pipe(proxyRequest);
};

const serveStatic = (request, response) => {
  const requestUrl = new URL(request.url || '/', 'http://localhost');
  let relativePath = decodeURIComponent(requestUrl.pathname);
  if (relativePath === '/') relativePath = '/index.html';

  const safePath = path.normalize(relativePath).replace(/^(\.\.(\/|\\|$))+/, '');
  let filePath = path.join(webRoot, safePath);

  if (!filePath.startsWith(webRoot)) {
    response.writeHead(403);
    response.end('Forbidden');
    return;
  }

  fs.stat(filePath, (statError, stats) => {
    if (statError || !stats.isFile()) {
      filePath = path.join(webRoot, 'index.html');
    }

    fs.readFile(filePath, (readError, content) => {
      if (readError) {
        response.writeHead(404);
        response.end('Not found');
        return;
      }
      const contentType = mimeTypes[path.extname(filePath).toLowerCase()] || 'application/octet-stream';
      const isAppAsset = filePath.endsWith('main.dart.js') ||
        filePath.endsWith('flutter_bootstrap.js') ||
        filePath.endsWith('flutter_service_worker.js');
      response.writeHead(200, {
        'Content-Type': contentType,
        'Cache-Control': filePath.endsWith('index.html') || isAppAsset
          ? 'no-cache'
          : 'public, max-age=3600',
      });
      response.end(content);
    });
  });
};

const server = http.createServer((request, response) => {
  if (request.url?.startsWith('/api/') || request.url?.startsWith('/health') || request.url?.startsWith('/ready')) {
    proxyApi(request, response);
    return;
  }
  serveStatic(request, response);
});

server.listen(port, '0.0.0.0', () => {
  console.log(`Biomark Web disponible en http://0.0.0.0:${port}`);
});
