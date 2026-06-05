import express from 'express';
import http from 'node:http';
import https from 'node:https';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { demoMockRouter } from './routes/demoMock.js';
import { executeRouter } from './routes/execute.js';
import { feedbackRouter } from './routes/feedback.js';
import { authRouter } from './routes/auth.js';
import { memoryRouter } from './routes/memory.js';
import { planRouter } from './routes/plan.js';
import { amapRouter } from './routes/amap.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, '..');
const app = express();
const port = Number(process.env.PORT || 3000);
const frontendDist = path.join(repoRoot, 'frontend', 'dist');
const frontendDevUrl = process.env.NODE_ENV === 'production'
  ? ''
  : (process.env.FRONTEND_DEV_URL?.trim() || 'http://127.0.0.1:5173');
const frontendDevTarget = frontendDevUrl ? new URL(frontendDevUrl) : null;

function destroyQuietly(stream) {
  if (stream && !stream.destroyed) {
    stream.destroy();
  }
}

function proxyDevRequest(req, res, next) {
  if (!frontendDevTarget || req.path.startsWith('/api')) {
    next();
    return;
  }

  const transport = frontendDevTarget.protocol === 'https:' ? https : http;
  const proxyReq = transport.request({
    protocol: frontendDevTarget.protocol,
    hostname: frontendDevTarget.hostname,
    port: frontendDevTarget.port,
    method: req.method,
    path: req.originalUrl,
    headers: {
      ...req.headers,
      host: frontendDevTarget.host,
    },
  }, (proxyRes) => {
    res.status(proxyRes.statusCode || 502);
    Object.entries(proxyRes.headers).forEach(([key, value]) => {
      if (value !== undefined) {
        res.setHeader(key, value);
      }
    });
    proxyRes.pipe(res);
  });

  proxyReq.on('error', (error) => {
    if (res.headersSent || res.destroyed) {
      destroyQuietly(res);
      return;
    }
    next(error);
  });

  req.on('aborted', () => {
    destroyQuietly(proxyReq);
  });
  req.on('error', () => {
    destroyQuietly(proxyReq);
  });
  res.on('error', () => {
    destroyQuietly(proxyReq);
  });

  req.pipe(proxyReq);
}

function proxyDevUpgrade(req, socket, head) {
  socket.on('error', () => {
    destroyQuietly(socket);
  });

  if (!frontendDevTarget || req.url?.startsWith('/api')) {
    destroyQuietly(socket);
    return;
  }

  const transport = frontendDevTarget.protocol === 'https:' ? https : http;
  const proxyReq = transport.request({
    protocol: frontendDevTarget.protocol,
    hostname: frontendDevTarget.hostname,
    port: frontendDevTarget.port,
    method: req.method,
    path: req.url,
    headers: {
      ...req.headers,
      host: frontendDevTarget.host,
    },
  });

  proxyReq.on('upgrade', (proxyRes, proxySocket, proxyHead) => {
    const headerLines = Object.entries(proxyRes.headers)
      .map(([key, value]) => `${key}: ${value}`)
      .join('\r\n');
    socket.write(`HTTP/1.1 101 Switching Protocols\r\n${headerLines}\r\n\r\n`);
    if (proxyHead?.length) {
      socket.write(proxyHead);
    }
    if (head?.length) {
      proxySocket.write(head);
    }
    proxySocket.on('error', () => {
      destroyQuietly(socket);
    });
    socket.on('error', () => {
      destroyQuietly(proxySocket);
    });
    proxySocket.pipe(socket);
    socket.pipe(proxySocket);
  });

  proxyReq.on('error', () => {
    destroyQuietly(socket);
  });

  proxyReq.end();
}

app.use(express.json({ limit: '1mb' }));

app.use('/api', planRouter);
app.use('/api', executeRouter);
app.use('/api', feedbackRouter);
app.use('/api', demoMockRouter);
app.use('/api', authRouter);
app.use('/api', memoryRouter);
app.use('/api', amapRouter);

if (frontendDevUrl) {
  app.use(proxyDevRequest);
} else {
  app.use(express.static(frontendDist));
  app.get('*', (req, res, next) => {
    if (req.path.startsWith('/api')) {
      next();
      return;
    }
    res.sendFile(path.join(frontendDist, 'index.html'), (error) => {
      if (error) next();
    });
  });
}

app.use((error, req, res, next) => {
  const status = error.status || 500;
  const isPlanNotFound = status === 404;
  res.status(status).json({
    error: {
      code: isPlanNotFound ? 'PLAN_NOT_FOUND' : 'AGENT_API_ERROR',
      message: isPlanNotFound ? 'plan_id was not found' : (error.message || 'Agent API request failed'),
      detail: error.stderr || undefined,
    },
  });
});

const server = app.listen(port, () => {
  console.log(`Weekend Agent API listening on http://127.0.0.1:${port}`);
  if (frontendDevUrl) {
    console.log(`Frontend requests are proxied to ${frontendDevUrl}`);
  } else {
    console.log(`Frontend is served from ${frontendDist}`);
  }
});

if (frontendDevUrl) {
  server.on('upgrade', proxyDevUpgrade);
}
