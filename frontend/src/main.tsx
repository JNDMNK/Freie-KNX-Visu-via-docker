import '@fontsource-variable/inter';
import './i18n';
import './styles.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { registerWorker } from './install';

const root = document.getElementById('root');
if (!root) throw new Error('#root is missing');
registerWorker();
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
