import express from 'express';
import { callAgent } from '../services/pythonAgentClient.js';

export const amapRouter = express.Router();

amapRouter.post('/amap', async (req, res, next) => {
  try {
    const result = await callAgent('amap', req.body || {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});
