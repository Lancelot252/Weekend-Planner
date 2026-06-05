import express from 'express';
import { callAgent } from '../services/pythonAgentClient.js';

export const feedbackRouter = express.Router();

feedbackRouter.post('/feedback', async (req, res, next) => {
  try {
    const result = await callAgent('feedback', req.body || {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});
