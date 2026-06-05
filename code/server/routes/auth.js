import express from 'express';
import { callAgent } from '../services/pythonAgentClient.js';

export const authRouter = express.Router();

authRouter.get('/auth/accounts', async (req, res, next) => {
  try {
    const result = await callAgent('auth-accounts', {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});

authRouter.post('/auth/login', async (req, res, next) => {
  try {
    const result = await callAgent('auth-login', req.body || {});
    res.json(result);
  } catch (error) {
    if (error.stderr?.includes('PermissionError')) {
      res.status(401).json({ error: { code: 'AUTH_INVALID_CREDENTIALS', message: '账号或密码错误' } });
      return;
    }
    next(error);
  }
});

authRouter.post('/auth/register', async (req, res, next) => {
  try {
    const result = await callAgent('auth-register', req.body || {});
    res.status(201).json(result);
  } catch (error) {
    if (error.stderr?.includes('账号已存在')) {
      res.status(409).json({ error: { code: 'AUTH_ACCOUNT_EXISTS', message: '账号已存在' } });
      return;
    }
    if (error.stderr?.includes('账号需使用') || error.stderr?.includes('密码至少需要')) {
      res.status(400).json({ error: { code: 'AUTH_INVALID_REGISTER_PAYLOAD', message: error.message || '注册信息不合法' } });
      return;
    }
    next(error);
  }
});

authRouter.post('/auth/logout', async (req, res, next) => {
  try {
    const result = await callAgent('auth-logout', req.body || {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});
