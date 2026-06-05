import express from 'express';
import { callAgent } from '../services/pythonAgentClient.js';

export const demoMockRouter = express.Router();

demoMockRouter.get('/demo-mock/summary', async (req, res, next) => {
  try {
    const result = await callAgent('demo-mock-summary', {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});

demoMockRouter.get('/demo-mock/city-sources', async (req, res, next) => {
  try {
    const result = await callAgent('demo-mock-city-sources', {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});

demoMockRouter.get('/demo-mock/weather', async (req, res, next) => {
  try {
    const result = await callAgent('demo-mock-weather', req.query || {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});
